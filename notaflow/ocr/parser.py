"""Extracao estruturada do texto OCR. Cada campo sai com uma confianca (0-1); baixa confianca vai pra revisao."""

from __future__ import annotations

import re
from datetime import date

from ..core.models import CamposFatura

LIMIAR_CONFIANCA = 0.75

# Bordas (?<!\d)/(?!\d) para nao casar 14 digitos no meio de um numero maior (chave de acesso
# da NF-e tem 44 digitos; codigo de barras de boleto tem 47).
_RE_CNPJ = re.compile(r"(?<!\d)\d{2}\.?\d{3}\.?\d{3}/?\d{4}-?\d{2}(?!\d)")
_RE_DATA_BR = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](\d{4})\b")
_RE_DATA_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
# Valor BR: so com virgula nos centavos (ponto decimal confundia com NCM/quantidade), borda dos dois lados.
_RE_VALOR = re.compile(r"(?<![\d.,])(?:R\$\s*)?((?:\d{1,3}(?:\.\d{3})+|\d+),\d{2})(?![\d.,])")
_RE_CONTEXTO_DATA = re.compile(r"emiss|\bdata\b", re.IGNORECASE)
# \btotal\b casa "Total"/"TOTAL" mas nao "Subtotal" (o 't' nao tem borda apos o 'b').
_RE_TOTAL = re.compile(r"\btotal\b", re.IGNORECASE)


def _so_digitos(s: str) -> str:
    return re.sub(r"\D", "", s)


def cnpj_valido(cnpj: str) -> bool:
    nums = _so_digitos(cnpj)
    if len(nums) != 14 or len(set(nums)) == 1:
        return False

    def dv(parcial: str, pesos: list[int]) -> str:
        resto = sum(int(d) * p for d, p in zip(parcial, pesos, strict=True)) % 11
        return "0" if resto < 2 else str(11 - resto)

    d1 = dv(nums[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    d2 = dv(nums[:12] + d1, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return nums[12:] == d1 + d2


def _formatar_cnpj(cnpj: str) -> str:
    n = _so_digitos(cnpj)
    return f"{n[:2]}.{n[2:5]}.{n[5:8]}/{n[8:12]}-{n[12:]}"


def _valor_para_float(bruto: str) -> float | None:
    s = re.sub(r"[^\d,.]", "", bruto)
    if "," in s:  # virgula e o decimal (padrao BR); pontos sao milhar
        s = s.replace(".", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def _valores_da_linha(linha: str) -> list[float]:
    return [v for bruto in _RE_VALOR.findall(linha) if (v := _valor_para_float(bruto)) is not None]


def _data_iso(d: int, m: int, a: int) -> str | None:
    try:
        return date(a, m, d).isoformat()
    except ValueError:
        return None


def _datas_da_linha(linha: str) -> list[str]:
    achados = []
    for dd, mm, aaaa in _RE_DATA_BR.findall(linha):
        if iso := _data_iso(int(dd), int(mm), int(aaaa)):
            achados.append(iso)
    for aaaa, mm, dd in _RE_DATA_ISO.findall(linha):
        if iso := _data_iso(int(dd), int(mm), int(aaaa)):
            achados.append(iso)
    return achados


def _extrair_cnpj(linhas: list[str]) -> tuple[str | None, float, int | None]:
    primeiro, primeiro_idx = None, None
    for i, linha in enumerate(linhas):
        for m in _RE_CNPJ.findall(linha):
            if primeiro is None:
                primeiro, primeiro_idx = m, i
            if cnpj_valido(m):
                return _formatar_cnpj(m), 0.95, i
    if primeiro is not None:
        return primeiro, 0.4, primeiro_idx  # tem cara de CNPJ mas o digito verificador nao bate
    return None, 0.0, None


def _extrair_fornecedor(linhas: list[str], idx_cnpj: int | None) -> tuple[str | None, float]:
    fim = idx_cnpj if idx_cnpj is not None else len(linhas)
    for linha in linhas[:fim]:
        if len(linha.split()) > 3:
            return linha.strip(), 0.6
    return None, 0.0


def _extrair_data(linhas: list[str]) -> tuple[str | None, float]:
    com_contexto, quaisquer = [], []
    for linha in linhas:
        datas = _datas_da_linha(linha)
        if not datas:
            continue
        if _RE_CONTEXTO_DATA.search(linha):
            com_contexto.extend(datas)
        quaisquer.extend(datas)
    if com_contexto:
        return com_contexto[0], 0.9
    if quaisquer:
        return quaisquer[0], 0.6
    return None, 0.0


def _extrair_total(linhas: list[str]) -> tuple[float | None, float]:
    # total geral = ultima linha com "total" (vem depois de subtotal/desconto). max() de janela pegava subtotal/ICMS.
    na_linha = [max(vs) for linha in linhas if _RE_TOTAL.search(linha) and (vs := _valores_da_linha(linha))]
    if na_linha:
        return na_linha[-1], 0.85
    # rotulo "total" sem valor na propria linha (layout rotulo / valor abaixo): pega a proxima linha
    for i, linha in enumerate(linhas):
        if _RE_TOTAL.search(linha) and not _valores_da_linha(linha):
            for proxima in linhas[i + 1 : i + 3]:
                if vs := _valores_da_linha(proxima):
                    return max(vs), 0.7
    todos = [v for linha in linhas for v in _valores_da_linha(linha)]
    if todos:
        return max(todos), 0.5
    return None, 0.0


def extrair_campos(texto: str) -> CamposFatura:
    linhas = texto.splitlines()
    cnpj, conf_cnpj, idx_cnpj = _extrair_cnpj(linhas)
    fornecedor, conf_forn = _extrair_fornecedor(linhas, idx_cnpj)
    data, conf_data = _extrair_data(linhas)
    total, conf_total = _extrair_total(linhas)
    return CamposFatura(
        fornecedor=fornecedor,
        cnpj=cnpj,
        data_emissao=data,
        total=total,
        confiancas={
            "fornecedor": conf_forn,
            "cnpj": conf_cnpj,
            "data_emissao": conf_data,
            "total": conf_total,
        },
    )
