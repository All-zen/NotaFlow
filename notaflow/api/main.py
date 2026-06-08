"""API FastAPI sobre a fila SQLite. criar_app() recebe o db_path para os testes usarem banco temporario."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import __version__
from ..core.arquivos import extensao_por_assinatura
from ..core.db import caminho_db, conectar, init_db
from ..core.logging_setup import get_logger
from ..core.models import Estado, Job, Source, Target
from ..core.queue import enfileirar
from ..core.state import EstadoDesatualizado, transicionar

log = get_logger("api")

REPROCESSAVEIS = {Estado.FALHOU.value, Estado.REVISAO_HUMANA.value}

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # fatura nao chega perto; teto evita derrubar a API por RAM
_CHUNK = 1024 * 1024
_MARGEM_MULTIPART = 64 * 1024  # folga p/ boundaries/headers no check de Content-Length na borda


def _ler_com_teto(arquivo, teto: int) -> bytearray:
    """Le em blocos parando assim que passa do teto, em vez de read() o arquivo inteiro na RAM."""
    dados = bytearray()
    while True:
        bloco = arquivo.read(_CHUNK)
        if not bloco:
            return dados
        dados += bloco
        if len(dados) > teto:
            raise HTTPException(413, f"arquivo acima de {teto // (1024 * 1024)} MB")


class EventoOut(BaseModel):
    from_state: str | None
    to_state: str
    message: str | None
    created_at: str


class JobOut(BaseModel):
    id: str
    source: str
    file_path: str
    state: str
    attempts: int
    max_attempts: int
    target: str
    payload: dict
    error: str | None
    created_at: str
    updated_at: str


class JobComTimeline(JobOut):
    eventos: list[EventoOut]


def _job_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        source=job.source,
        file_path=job.file_path,
        state=job.state,
        attempts=job.attempts,
        max_attempts=job.max_attempts,
        target=job.target,
        payload=job.payload,
        error=job.error,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def _eventos(conn, job_id: str) -> list[EventoOut]:
    rows = conn.execute(
        "SELECT from_state, to_state, message, created_at FROM job_events WHERE job_id = ? ORDER BY id",
        (job_id,),
    ).fetchall()
    return [EventoOut(**dict(r)) for r in rows]


def criar_app(
    db_path: str | None = None, upload_dir: str = "uploads", max_upload_bytes: int = MAX_UPLOAD_BYTES
) -> FastAPI:
    caminho = caminho_db(db_path)
    pasta_upload = Path(upload_dir)
    conn_init = conectar(caminho)
    init_db(conn_init)
    conn_init.close()

    app = FastAPI(title="NotaFlow API", version=__version__)

    @app.middleware("http")
    async def _limitar_corpo(request, call_next):
        # corta upload gigante na BORDA, antes do multipart bufferizar o corpo (em disco).
        # controle definitivo e o proxy (Render/nginx client_max_body_size); aqui e defesa no app.
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > max_upload_bytes + _MARGEM_MULTIPART:
            return JSONResponse(status_code=413, content={"detail": "corpo da requisicao acima do limite"})
        return await call_next(request)

    def get_conn():
        conn = conectar(caminho, check_same_thread=False)
        try:
            yield conn
        finally:
            conn.close()

    def _buscar(conn, job_id: str) -> Job:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise HTTPException(404, f"job {job_id} nao encontrado")
        return Job.from_row(row)

    @app.post("/jobs", status_code=201)
    def criar_job(
        background: BackgroundTasks,
        conn=Depends(get_conn),
        arquivo: UploadFile | None = File(None),
        source: Source = Form(Source.UPLOAD),
        target: Target = Form(Target.EXCEL),
    ):
        if arquivo is not None:
            dados = _ler_com_teto(arquivo.file, max_upload_bytes)
            ext = extensao_por_assinatura(dados)
            if ext is None:
                raise HTTPException(400, "envie um PDF, PNG ou JPG")
            chave = hashlib.sha256(dados).hexdigest()

            # idempotencia ANTES de gravar: duplicata nao toca o disco
            existente = conn.execute("SELECT * FROM jobs WHERE idempotency_key = ?", (chave,)).fetchone()
            if existente is not None:
                conteudo = _job_out(Job.from_row(existente)).model_dump()
                conteudo["duplicata"] = True
                return JSONResponse(status_code=409, content=conteudo)

            # nome = chave + extensao validada; o filename do cliente nunca entra no path
            pasta_upload.mkdir(parents=True, exist_ok=True)
            destino = pasta_upload / f"{chave}{ext}"
            destino.write_bytes(dados)

            job = enfileirar(conn, destino, source=Source.UPLOAD, target=target)
            return _job_out(job)

        if source == Source.PORTAL:
            background.add_task(_coletar_portal, caminho)
            return JSONResponse(status_code=202, content={"status": "coleta do portal agendada"})

        raise HTTPException(400, "envie um arquivo (multipart) ou source=portal")

    @app.get("/jobs", response_model=list[JobOut])
    def listar(conn=Depends(get_conn), state: str | None = Query(None)):
        if state:
            rows = conn.execute(
                "SELECT * FROM jobs WHERE state = ? ORDER BY created_at DESC", (state,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC").fetchall()
        return [_job_out(Job.from_row(r)) for r in rows]

    @app.get("/jobs/{job_id}", response_model=JobComTimeline)
    def detalhe(job_id: str, conn=Depends(get_conn)):
        job = _buscar(conn, job_id)
        return JobComTimeline(**_job_out(job).model_dump(), eventos=_eventos(conn, job_id))

    @app.post("/jobs/{job_id}/retry", response_model=JobOut)
    def reprocessar(job_id: str, conn=Depends(get_conn)):
        job = _buscar(conn, job_id)
        if job.state not in REPROCESSAVEIS:
            raise HTTPException(409, f"estado {job.state} nao e reprocessavel")
        conn.execute("UPDATE jobs SET attempts = 0, error = NULL WHERE id = ?", (job.id,))
        transicionar(conn, job, Estado.RECEBIDO, "reprocessar via API")
        return _job_out(_buscar(conn, job_id))

    @app.post("/jobs/{job_id}/aprovar", response_model=JobOut)
    def aprovar(job_id: str, conn=Depends(get_conn)):
        job = _buscar(conn, job_id)
        if job.state != Estado.REVISAO_HUMANA.value:
            raise HTTPException(409, f"so aprova job em REVISAO_HUMANA, nao {job.state}")
        try:
            transicionar(conn, job, Estado.VALIDADO, "aprovado no painel")
        except EstadoDesatualizado as e:
            raise HTTPException(409, str(e)) from e
        return _job_out(_buscar(conn, job_id))

    @app.get("/health")
    def health(conn=Depends(get_conn)):
        rows = conn.execute("SELECT state, COUNT(*) AS n FROM jobs GROUP BY state").fetchall()
        por_estado = {r["state"]: r["n"] for r in rows}
        # data/hora do job pendente mais antigo: se cresce sem parar, sinaliza worker parado
        pendente = conn.execute(
            "SELECT MIN(created_at) AS m FROM jobs WHERE state NOT IN (?, ?, ?)",
            (Estado.CONCLUIDO.value, Estado.FALHOU.value, Estado.REVISAO_HUMANA.value),
        ).fetchone()["m"]
        return {
            "ok": True,
            "total": sum(por_estado.values()),
            "por_estado": por_estado,
            "pendente_mais_antigo": pendente,
            "llm_ligado": os.environ.get("NOTAFLOW_LLM") == "1",
        }

    return app


def _coletar_portal(db_path: str) -> None:
    # import tardio: Selenium so importa quando o portal e acionado
    from ..bots.web_collector import coletar

    try:
        coletar(db_path=db_path)
    except Exception as e:  # a coleta nunca derruba a API; fica registrado no log
        log.warning("coleta do portal falhou: %s: %s", type(e).__name__, e)
