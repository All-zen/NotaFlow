from datetime import timedelta

import pytest

from notaflow.core.db import agora
from notaflow.core.models import Estado
from notaflow.core.queue import (
    enfileirar,
    processar_job,
    proximo_job,
    worker_loop,
)
from notaflow.core.retry import OcrIlegivel
from notaflow.core.state import EstadoDesatualizado, transicionar


def _destravar_backoff(conn):
    antigo = (agora() - timedelta(hours=1)).isoformat()
    conn.execute("UPDATE jobs SET updated_at=? WHERE state=?", (antigo, Estado.RETENTANDO.value))
    conn.commit()


def _avancar(estado_destino):
    return lambda conn, job: transicionar(conn, job, estado_destino)


def _falha_ocr(conn, job):
    raise OcrIlegivel("borrado")


PIPELINE_OK = {
    Estado.RECEBIDO: _avancar(Estado.OCR_EM_ANDAMENTO),
    Estado.OCR_EM_ANDAMENTO: _avancar(Estado.EXTRAIDO),
    Estado.EXTRAIDO: _avancar(Estado.VALIDADO),
    Estado.VALIDADO: _avancar(Estado.LANCANDO),
    Estado.LANCANDO: _avancar(Estado.CONCLUIDO),
}


def test_idempotencia_mesmo_arquivo_um_job(conn, fatura):
    f = fatura()
    j1 = enfileirar(conn, f)
    j2 = enfileirar(conn, f)
    assert j1.id == j2.id
    assert conn.execute("SELECT COUNT(*) n FROM jobs").fetchone()["n"] == 1


def test_arquivos_diferentes_jobs_diferentes(conn, fatura):
    a = enfileirar(conn, fatura("a.pdf", b"aaa"))
    b = enfileirar(conn, fatura("b.pdf", b"bbb"))
    assert a.id != b.id


def test_proximo_job_pega_recebido(conn, fatura):
    job = enfileirar(conn, fatura())
    assert proximo_job(conn).id == job.id


def test_proximo_job_retoma_validado_aprovado(conn, fatura):
    job = enfileirar(conn, fatura())
    for destino in (Estado.OCR_EM_ANDAMENTO, Estado.EXTRAIDO, Estado.REVISAO_HUMANA):
        transicionar(conn, job, destino)
    transicionar(conn, job, Estado.VALIDADO, "aprovado no painel")
    pego = proximo_job(conn)
    assert pego is not None and pego.state == Estado.VALIDADO.value


def test_claim_atomico_segundo_perde(conn, fatura):
    enfileirar(conn, fatura())
    a = proximo_job(conn)
    b = proximo_job(conn)
    assert a.id == b.id
    transicionar(conn, a, Estado.OCR_EM_ANDAMENTO)
    with pytest.raises(EstadoDesatualizado):
        transicionar(conn, b, Estado.OCR_EM_ANDAMENTO)


def test_retentando_respeita_backoff_e_retoma_no_estado_certo(conn, fatura):
    job = enfileirar(conn, fatura())
    transicionar(conn, job, Estado.OCR_EM_ANDAMENTO)
    conn.execute("UPDATE jobs SET attempts=1 WHERE id=?", (job.id,))
    conn.commit()
    job.attempts = 1
    transicionar(conn, job, Estado.RETENTANDO, "falha")

    assert proximo_job(conn) is None  # backoff de 2s ainda nao venceu

    _destravar_backoff(conn)
    retomado = proximo_job(conn)
    assert retomado is not None
    assert retomado.state == Estado.OCR_EM_ANDAMENTO.value  # volta ao estado que falhou


def test_processar_avanca_ate_concluido(conn, fatura):
    job = enfileirar(conn, fatura())
    processar_job(conn, job, PIPELINE_OK)
    assert job.state == Estado.CONCLUIDO.value


def test_falha_repetida_estoura_em_falhou(conn, fatura):
    job = enfileirar(conn, fatura())
    handlers = {
        Estado.RECEBIDO: _avancar(Estado.OCR_EM_ANDAMENTO),
        Estado.OCR_EM_ANDAMENTO: _falha_ocr,
    }
    for _ in range(10):
        atual = proximo_job(conn)
        if atual is None:
            break
        processar_job(conn, atual, handlers)
        _destravar_backoff(conn)

    final = conn.execute("SELECT state, attempts FROM jobs WHERE id=?", (job.id,)).fetchone()
    assert final["state"] == Estado.FALHOU.value
    assert final["attempts"] == 3


def test_worker_loop_processa_todos_e_para(conn, fatura):
    for i in range(3):
        enfileirar(conn, fatura(f"f{i}.pdf", f"conteudo-{i}".encode()))
    worker_loop(conn, PIPELINE_OK, intervalo=0, max_ociosas=1)
    concluidos = conn.execute(
        "SELECT COUNT(*) n FROM jobs WHERE state=?", (Estado.CONCLUIDO.value,)
    ).fetchone()["n"]
    assert concluidos == 3


def test_claim_perdido_no_caminho_de_falha_nao_derruba_e_e_atomico(conn, fatura):
    job = enfileirar(conn, fatura())

    def perde_claim_e_falha(c, j):
        # outro worker move o job por baixo; depois este passo falha
        c.execute("UPDATE jobs SET state=? WHERE id=?", (Estado.REVISAO_HUMANA.value, j.id))
        c.commit()
        raise OcrIlegivel("borrado")

    handlers = {
        Estado.RECEBIDO: _avancar(Estado.OCR_EM_ANDAMENTO),
        Estado.OCR_EM_ANDAMENTO: perde_claim_e_falha,
    }
    processar_job(conn, job, handlers)  # nao pode levantar

    row = conn.execute("SELECT state, attempts FROM jobs WHERE id=?", (job.id,)).fetchone()
    assert row["state"] == Estado.REVISAO_HUMANA.value  # a mudanca concorrente sobrevive
    assert row["attempts"] == 0  # attempts++ voltou junto no rollback da transicao que perdeu o claim
