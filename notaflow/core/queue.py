"""Fila de jobs sobre o SQLite. Single worker por enquanto.

Handler `(conn, job)`: faz o trabalho do estado atual e chama `transicionar` no sucesso.
Em falha transitoria levanta ErroResiliente ANTES de transicionar, pra retomada repetir o passo certo."""

from __future__ import annotations

import hashlib
import sqlite3
import time
import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from .db import agora, agora_iso, parse_iso
from .logging_setup import get_logger
from .models import ESTADOS_REPOUSO, Estado, Job, Source, Target
from .retry import ErroResiliente
from .state import EstadoDesatualizado, TransicaoInvalida, transicionar

log = get_logger("queue")

# Espera entre retentativas no nivel da fila: BACKOFF_BASE ** attempts segundos.
BACKOFF_BASE = 2.0

Handler = Callable[[sqlite3.Connection, Job], None]


def sha256_arquivo(file_path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def enfileirar(conn: sqlite3.Connection, file_path, source=Source.UPLOAD, target=Target.EXCEL) -> Job:
    source = source.value if isinstance(source, Source) else source
    target = target.value if isinstance(target, Target) else target
    chave = sha256_arquivo(file_path)

    existente = conn.execute("SELECT * FROM jobs WHERE idempotency_key = ?", (chave,)).fetchone()
    if existente is not None:
        job = Job.from_row(existente)
        log.info("duplicata ignorada (idempotencia): %s == job %s", Path(file_path).name, job.id_curto)
        return job

    quando = agora_iso()
    job = Job(
        id=str(uuid.uuid4()),
        idempotency_key=chave,
        source=source,
        file_path=str(file_path),
        target=target,
        created_at=quando,
        updated_at=quando,
    )
    conn.execute(
        "INSERT INTO jobs (id, idempotency_key, source, file_path, state, attempts, max_attempts, "
        "payload_json, target, error, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (job.id, job.idempotency_key, job.source, job.file_path, job.state, job.attempts,
         job.max_attempts, job.payload_json, job.target, job.error, job.created_at, job.updated_at),
    )
    conn.execute(
        "INSERT INTO job_events (job_id, from_state, to_state, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (job.id, None, Estado.RECEBIDO.value, f"enfileirado ({source})", quando),
    )
    conn.commit()
    log.info("job %s enfileirado (%s) <- %s", job.id_curto, source, Path(file_path).name)
    return job


def _backoff_segundos(job: Job) -> float:
    # teto de 5 min; capa o expoente tambem (2**attempts gigante levantaria OverflowError)
    return min(BACKOFF_BASE ** min(max(job.attempts, 1), 30), 300.0)


def _backoff_vencido(job: Job, momento: datetime) -> bool:
    return (momento - parse_iso(job.updated_at)).total_seconds() >= _backoff_segundos(job)


def _estado_retomada(conn: sqlite3.Connection, job: Job) -> Estado:
    row = conn.execute(
        "SELECT from_state FROM job_events WHERE job_id = ? AND to_state = ? ORDER BY id DESC LIMIT 1",
        (job.id, Estado.RETENTANDO.value),
    ).fetchone()
    if row and row["from_state"]:
        return Estado(row["from_state"])
    return Estado.RECEBIDO


def proximo_job(conn: sqlite3.Connection, momento: datetime | None = None) -> Job | None:
    """Job mais antigo pronto pra rodar. RETENTANDO so entra apos vencer o backoff e ja volta
    pro estado que falhou (claim atomico). VALIDADO retoma job aprovado no painel ou interrompido por crash."""
    momento = momento or agora()
    rows = conn.execute(
        "SELECT * FROM jobs WHERE state IN (?, ?, ?) ORDER BY created_at ASC",
        (Estado.RECEBIDO.value, Estado.RETENTANDO.value, Estado.VALIDADO.value),
    ).fetchall()
    for row in rows:
        job = Job.from_row(row)
        if job.state == Estado.RETENTANDO.value:
            if not _backoff_vencido(job, momento):
                continue
            alvo = _estado_retomada(conn, job)
            try:
                transicionar(conn, job, alvo, f"retomada apos backoff (tentativa {job.attempts})")
            except EstadoDesatualizado:
                continue
        return job
    return None


def _falha_transitoria(conn: sqlite3.Connection, job: Job, erro: Exception) -> None:
    # attempts++ na MESMA transacao da transicao (commit unico em transicionar): senao o contador
    # dessincroniza do estado num claim perdido / crash.
    conn.execute("UPDATE jobs SET attempts = attempts + 1 WHERE id = ?", (job.id,))
    job.attempts += 1
    if job.attempts >= job.max_attempts:
        transicionar(conn, job, Estado.FALHOU, f"estouro de tentativas ({job.attempts}/{job.max_attempts}): {erro}")
    else:
        transicionar(conn, job, Estado.RETENTANDO, f"{type(erro).__name__}: {erro}")


def processar_job(conn: sqlite3.Connection, job: Job, handlers: dict[Estado, Handler]) -> Job:
    while Estado(job.state) not in ESTADOS_REPOUSO:
        handler = handlers.get(Estado(job.state))
        if handler is None:
            log.debug("sem handler para %s; job %s parado", job.state, job.id_curto)
            return job
        try:
            handler(conn, job)
        except EstadoDesatualizado:
            log.info("claim perdido no job %s", job.id_curto)
            return job
        except ErroResiliente as e:
            try:
                _falha_transitoria(conn, job, e)
            except EstadoDesatualizado:
                log.info("claim perdido ao registrar falha do job %s", job.id_curto)
            return job
        except Exception as e:  # falha permanente: vira FALHOU rastreavel (error junto, na mesma transacao)
            conn.execute("UPDATE jobs SET error = ? WHERE id = ?", (str(e), job.id))
            job.error = str(e)
            try:
                transicionar(conn, job, Estado.FALHOU, f"erro inesperado: {type(e).__name__}: {e}")
            except (EstadoDesatualizado, TransicaoInvalida):
                conn.rollback()  # desfaz o UPDATE error pendente; nao da pra marcar FALHOU
                log.info("nao deu pra marcar FALHOU no job %s (claim/estado)", job.id_curto)
            return job
    return job


def worker_loop(
    conn: sqlite3.Connection,
    handlers: dict[Estado, Handler],
    intervalo: float = 2.0,
    parar: Callable[[], bool] | None = None,
    max_ociosas: int | None = None,
) -> None:
    """Pega o proximo job pronto, avanca ate repouso, repete. `parar()` encerra o loop;
    `max_ociosas` encerra apos N ciclos sem job (usado em testes)."""
    ociosas = 0
    log.info("worker iniciado (intervalo=%.1fs)", intervalo)
    while parar is None or not parar():
        job = proximo_job(conn)
        if job is None:
            ociosas += 1
            if max_ociosas is not None and ociosas >= max_ociosas:
                return
            time.sleep(intervalo)
            continue
        ociosas = 0
        processar_job(conn, job, handlers)
