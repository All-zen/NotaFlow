"""Um handler por estado. Deps entram por parametro pra testar com dubles.

RECEBIDO -> OCR_EM_ANDAMENTO -> EXTRAIDO -> VALIDADO|REVISAO_HUMANA -> LANCANDO -> CONCLUIDO.
Falha transitoria sobe como ErroResiliente e a fila cuida do retry."""

from __future__ import annotations

import json
import re
from collections.abc import Callable

from .ai.classifier import classificar as _classificar
from .ai.classifier import flags_bloqueantes
from .core.logging_setup import get_logger
from .core.models import CamposFatura, Estado
from .core.queue import Handler
from .core.retry import OcrIlegivel
from .core.state import transicionar
from .ocr.extract import extrair_texto as _extrair_texto
from .ocr.parser import LIMIAR_CONFIANCA
from .ocr.parser import extrair_campos as _extrair_campos

log = get_logger("pipeline")

MIN_CHARS_OCR = 10  # abaixo disso o OCR nao leu nada util (scan em branco, pagina so imagem)


def _cnpj_digitos(cnpj: str | None) -> str:
    return re.sub(r"\D", "", cnpj or "")


def _salvar_payload(conn, job, campos: CamposFatura, texto: str) -> None:
    dados = json.dumps({**campos.to_payload(), "texto": texto[:2000]}, ensure_ascii=False)
    conn.execute("UPDATE jobs SET payload_json = ? WHERE id = ?", (dados, job.id))
    conn.commit()
    job.payload_json = dados


def montar_handlers(
    extrair_texto: Callable = _extrair_texto,
    extrair_campos: Callable = _extrair_campos,
    classificar: Callable = _classificar,
    lancador_para: Callable | None = None,
    limiar: float = LIMIAR_CONFIANCA,
    cadastro_cnpjs: set[str] | None = None,
) -> dict[Estado, Handler]:
    if lancador_para is None:
        from . import bots

        lancador_para = bots.lancador_para
    if cadastro_cnpjs is not None:
        # normaliza pra digitos: aceita o cadastro em qualquer formato (com ou sem mascara)
        cadastro_cnpjs = {_cnpj_digitos(c) for c in cadastro_cnpjs}

    def recebido(conn, job):
        transicionar(conn, job, Estado.OCR_EM_ANDAMENTO)

    def ocr(conn, job):
        texto = extrair_texto(job.file_path).texto
        if len(texto.strip()) < MIN_CHARS_OCR:
            # ErroResiliente: tenta de novo (render parcial e transitorio); se persistir, vira FALHOU
            # com motivo claro, em vez de cair em "confianca baixa 0.00" sem explicar nada.
            raise OcrIlegivel("OCR nao extraiu texto legivel (documento em branco ou ilegivel)")
        campos = extrair_campos(texto)
        _salvar_payload(conn, job, campos, texto)
        transicionar(conn, job, Estado.EXTRAIDO, f"ocr ok, conf {campos.confianca_media:.2f}")

    def extraido(conn, job):
        payload = job.payload
        campos = CamposFatura.from_payload(payload)
        texto = payload.get("texto", "")
        flags = flags_bloqueantes(campos)
        if flags:
            transicionar(conn, job, Estado.REVISAO_HUMANA, f"reprovado por regras: {', '.join(flags)}")
        elif campos.confianca_media >= limiar:
            # confianca de parsing != autenticidade: se ha cadastro de fornecedores, CNPJ fora dele
            # nao lanca sozinho mesmo bem-extraido (fecha a brecha da fatura forjada bem-formada).
            if cadastro_cnpjs and _cnpj_digitos(campos.cnpj) not in cadastro_cnpjs:
                transicionar(conn, job, Estado.REVISAO_HUMANA, "fornecedor fora do cadastro (CNPJ nao autorizado)")
            else:
                transicionar(conn, job, Estado.VALIDADO, f"alta confianca ({campos.confianca_media:.2f})")
        else:
            # Confianca baixa SEMPRE vai pra humano. A IA local so pode OBJETAR (enriquece o motivo),
            # nunca aprovar sozinha: o texto OCR e entrada nao-confiavel (prompt injection indireta),
            # entao a IA nunca e a unica assinatura de um lancamento automatico.
            decisao = classificar(campos, texto)
            detalhe = ""
            if decisao.fonte in ("llm", "degradacao"):
                # motivo vem do LLM (influenciavel por injecao): junta quebras (inclui U+2028/2029),
                # tira controle e trunca antes de logar/exibir
                limpo = "".join(c for c in " ".join(decisao.motivo.splitlines()) if c.isprintable())[:200]
                detalhe = f"; IA: {limpo}"
            transicionar(conn, job, Estado.REVISAO_HUMANA, f"confianca baixa ({campos.confianca_media:.2f}){detalhe}")

    def validado(conn, job):
        transicionar(conn, job, Estado.LANCANDO)

    def lancando(conn, job):
        campos = CamposFatura.from_payload(job.payload)
        referencia = lancador_para(job.target).lancar(campos, idempotencia=job.idempotency_key)
        transicionar(conn, job, Estado.CONCLUIDO, f"lancado em {job.target}: {referencia}")

    return {
        Estado.RECEBIDO: recebido,
        Estado.OCR_EM_ANDAMENTO: ocr,
        Estado.EXTRAIDO: extraido,
        Estado.VALIDADO: validado,
        Estado.LANCANDO: lancando,
    }
