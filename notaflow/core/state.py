"""Maquina de estados do job. A transicao e o ponto unico de gravacao de `jobs.state`
e `job_events` - nada muda o estado por fora daqui."""

from __future__ import annotations

import sqlite3

from .db import agora_iso
from .logging_setup import get_logger
from .models import Estado, Job

log = get_logger("state")


class TransicaoInvalida(Exception):
    pass


class EstadoDesatualizado(Exception):
    """O job nao esta mais no estado esperado: outro worker ja avancou (claim perdido)."""


TRANSICOES_VALIDAS: dict[Estado, set[Estado]] = {
    Estado.RECEBIDO: {Estado.OCR_EM_ANDAMENTO, Estado.RETENTANDO, Estado.FALHOU},
    Estado.OCR_EM_ANDAMENTO: {Estado.EXTRAIDO, Estado.RETENTANDO, Estado.FALHOU},
    Estado.EXTRAIDO: {Estado.VALIDADO, Estado.REVISAO_HUMANA, Estado.RETENTANDO, Estado.FALHOU},
    Estado.VALIDADO: {Estado.LANCANDO, Estado.RETENTANDO, Estado.FALHOU},
    Estado.LANCANDO: {Estado.CONCLUIDO, Estado.RETENTANDO, Estado.FALHOU},
    Estado.CONCLUIDO: set(),
    Estado.REVISAO_HUMANA: {Estado.VALIDADO, Estado.RECEBIDO, Estado.FALHOU},
    Estado.RETENTANDO: {
        Estado.RECEBIDO,
        Estado.OCR_EM_ANDAMENTO,
        Estado.EXTRAIDO,
        Estado.VALIDADO,
        Estado.LANCANDO,
        Estado.FALHOU,
    },
    Estado.FALHOU: {Estado.RECEBIDO},
}


def _como_estado(valor) -> Estado:
    return valor if isinstance(valor, Estado) else Estado(valor)


def transicao_permitida(de, para) -> bool:
    return _como_estado(para) in TRANSICOES_VALIDAS.get(_como_estado(de), set())


def transicionar(
    conn: sqlite3.Connection, job: Job, novo_estado, mensagem: str | None = None
) -> Job:
    """UPDATE condicional ao estado atual: se outro worker ja mudou o job, levanta
    EstadoDesatualizado (claim atomico)."""
    atual = _como_estado(job.state)
    novo = _como_estado(novo_estado)

    if novo not in TRANSICOES_VALIDAS.get(atual, set()):
        raise TransicaoInvalida(f"{atual.value} -> {novo.value}")

    quando = agora_iso()
    alteradas = conn.execute(
        "UPDATE jobs SET state = ?, updated_at = ? WHERE id = ? AND state = ?",
        (novo.value, quando, job.id, atual.value),
    ).rowcount
    if alteradas == 0:
        conn.rollback()
        raise EstadoDesatualizado(f"job {job.id_curto} ja saiu de {atual.value}")

    conn.execute(
        "INSERT INTO job_events (job_id, from_state, to_state, message, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (job.id, atual.value, novo.value, mensagem, quando),
    )
    conn.commit()

    job.state = novo.value
    job.updated_at = quando
    sufixo = f" :: {mensagem}" if mensagem else ""
    log.info("[%s] %s -> %s%s", job.id_curto, atual.value, novo.value, sufixo)
    return job
