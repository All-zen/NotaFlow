"""Validacao de tipo por assinatura real (magic bytes), nao pelo nome/Content-Type declarado.

Os unicos tipos que o OCR processa: PDF (poppler) e PNG/JPG (PIL). Centralizado aqui pra a API
(upload) e o coletor web aplicarem a MESMA regra — nao confiar na declaracao da origem."""

from __future__ import annotations

ASSINATURAS = ((b"%PDF-", ".pdf"), (b"\x89PNG\r\n\x1a\n", ".png"), (b"\xff\xd8\xff", ".jpg"))


def extensao_por_assinatura(dados: bytes | bytearray) -> str | None:
    """Extensao (.pdf/.png/.jpg) se os primeiros bytes batem com um tipo suportado; senao None."""
    return next((ext for assinatura, ext in ASSINATURAS if dados.startswith(assinatura)), None)
