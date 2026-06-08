import pytest

from notaflow.core.models import Estado, Job
from notaflow.core.state import (
    TRANSICOES_VALIDAS,
    EstadoDesatualizado,
    TransicaoInvalida,
    transicionar,
)

TS = "2026-01-01T00:00:00+00:00"


def _inserir(conn, estado=Estado.RECEBIDO):
    job = Job(id="job-1", idempotency_key="k1", source="upload", file_path="x.pdf",
              state=estado.value, created_at=TS, updated_at=TS)
    conn.execute(
        "INSERT INTO jobs (id, idempotency_key, source, file_path, state, attempts, max_attempts, "
        "payload_json, target, error, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (job.id, job.idempotency_key, job.source, job.file_path, job.state, 0, 3, None,
         job.target, None, TS, TS),
    )
    conn.commit()
    return job


def test_toda_transicao_valida_aplica(conn):
    for origem, destinos in TRANSICOES_VALIDAS.items():
        for destino in destinos:
            conn.execute("DELETE FROM job_events")
            conn.execute("DELETE FROM jobs")
            job = _inserir(conn, origem)
            transicionar(conn, job, destino)
            assert job.state == destino.value


def test_transicao_ilegal_levanta(conn):
    job = _inserir(conn, Estado.RECEBIDO)
    with pytest.raises(TransicaoInvalida):
        transicionar(conn, job, Estado.CONCLUIDO)


def test_transicao_grava_evento(conn):
    job = _inserir(conn, Estado.RECEBIDO)
    transicionar(conn, job, Estado.OCR_EM_ANDAMENTO, "indo pra OCR")
    ev = conn.execute(
        "SELECT from_state, to_state, message FROM job_events WHERE job_id=? ORDER BY id DESC LIMIT 1",
        (job.id,),
    ).fetchone()
    assert (ev["from_state"], ev["to_state"], ev["message"]) == ("RECEBIDO", "OCR_EM_ANDAMENTO", "indo pra OCR")


def test_estado_mudou_por_baixo_levanta(conn):
    job = _inserir(conn, Estado.RECEBIDO)
    conn.execute("UPDATE jobs SET state='OCR_EM_ANDAMENTO' WHERE id=?", (job.id,))
    conn.commit()
    with pytest.raises(EstadoDesatualizado):
        transicionar(conn, job, Estado.OCR_EM_ANDAMENTO)
