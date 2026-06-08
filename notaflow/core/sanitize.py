"""Neutraliza formula/CSV injection.

Texto vindo do OCR (fornecedor etc.) que comeca com = + - @ (ou tab/CR) seria executado como
formula por Excel/Sheets ao abrir a planilha (ex.: =HYPERLINK, =cmd|...). Prefixar "'" forca o
campo a ser tratado como texto literal."""

from __future__ import annotations

_GATILHOS = ("=", "+", "-", "@")


def neutralizar_formula(valor):
    """Prefixa "'" se o primeiro caractere NAO-branco for gatilho de formula; senao devolve igual.

    Pula whitespace/controle a esquerda (espaco, nbsp, espaco ideografico, \\t \\r \\n, \\x00-\\x1f):
    " =1+1" e "\\xa0=cmd" tambem viram formula no Sheets/Excel, que apara o branco a esquerda."""
    if not isinstance(valor, str):
        return valor
    i = 0
    while i < len(valor) and (valor[i].isspace() or ord(valor[i]) < 0x20):
        i += 1
    if valor[i : i + 1] in _GATILHOS:
        return "'" + valor
    return valor
