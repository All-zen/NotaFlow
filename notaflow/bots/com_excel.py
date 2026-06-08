"""Lancamento no Excel via COM (win32com.client.Dispatch).

O try/finally garante Quit() mesmo se a escrita falhar, senao fica processo Excel zumbi."""

from __future__ import annotations

from pathlib import Path

from ..core.logging_setup import get_logger
from ..core.models import CamposFatura
from ..core.sanitize import neutralizar_formula

log = get_logger("excel")

_XL_UP = -4162  # xlUp
CABECALHO = ("Fornecedor", "CNPJ", "Data emissao", "Total", "Lancado em")


class LancadorExcel:
    def __init__(self, caminho: str = "ERP-Lancamentos.xlsx", visivel: bool = False):
        self.caminho = Path(caminho).resolve()
        self.visivel = visivel

    def lancar(self, campos: CamposFatura, idempotencia: str | None = None) -> str:
        # idempotencia ignorada: a planilha e append e a deduplicacao ja ocorre na entrada (sha256)
        import win32com.client

        novo = not self.caminho.exists()
        excel = win32com.client.Dispatch("Excel.Application")
        excel.Visible = self.visivel
        excel.DisplayAlerts = False
        wb = None
        try:
            wb = excel.Workbooks.Add() if novo else excel.Workbooks.Open(str(self.caminho))
            ws = wb.ActiveSheet
            if novo:
                for coluna, titulo in enumerate(CABECALHO, start=1):
                    ws.Cells(1, coluna).Value = titulo
            linha = ws.Cells(ws.Rows.Count, 1).End(_XL_UP).Row + 1
            # campos de texto vem do OCR -> neutraliza formula injection (=, +, -, @). total e numerico.
            ws.Cells(linha, 1).Value = neutralizar_formula(campos.fornecedor)
            ws.Cells(linha, 2).Value = neutralizar_formula(campos.cnpj)
            ws.Cells(linha, 3).Value = neutralizar_formula(campos.data_emissao)
            ws.Cells(linha, 4).Value = campos.total
            ws.Cells(linha, 5).Value = "NotaFlow"
            if novo:
                wb.SaveAs(str(self.caminho))
            else:
                wb.Save()
            log.info("Excel: %s lancado na linha %d de %s", campos.fornecedor, linha, self.caminho.name)
            return f"{self.caminho.name}!A{linha}"
        finally:
            if wb is not None:
                wb.Close(SaveChanges=True)
            excel.Quit()
