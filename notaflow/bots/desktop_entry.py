"""Lancamento no ERP desktop fake via PyAutoGUI.

Ativa a janela por titulo, preenche os campos por Tab e salva com Enter. Navega por
Tab em vez de coordenadas porque a janela foca o primeiro campo apos cada salvar."""

from __future__ import annotations

from ..core.logging_setup import get_logger
from ..core.models import CamposFatura
from ..core.retry import ElementoNaoEncontrado

log = get_logger("desktop")

TITULO_JANELA = "ERP Lancamento - NotaFlow Demo"


def _valor(total: float | None) -> str:
    return f"{total:.2f}".replace(".", ",") if total is not None else ""


class LancadorDesktop:
    def __init__(self, titulo: str = TITULO_JANELA, pausa: float = 0.25):
        self.titulo = titulo
        self.pausa = pausa

    def lancar(self, campos: CamposFatura, idempotencia: str | None = None) -> str:
        # idempotencia ignorada: alvo desktop nao tem chave externa; dedup ocorre na entrada
        import pyautogui
        import pygetwindow

        pyautogui.FAILSAFE = True
        janelas = pygetwindow.getWindowsWithTitle(self.titulo)
        if not janelas:
            raise ElementoNaoEncontrado(f"janela '{self.titulo}' nao encontrada")
        janelas[0].activate()
        pyautogui.sleep(self.pausa)

        for valor in (campos.fornecedor, campos.cnpj, campos.data_emissao, _valor(campos.total)):
            pyautogui.typewrite(valor or "", interval=0.01)
            pyautogui.press("tab")
        pyautogui.press("enter")  # Salvar ja tem foco depois do ultimo Tab
        pyautogui.sleep(self.pausa)
        log.info("desktop: %s digitado no ERP fake", campos.fornecedor)
        return "desktop:lancamentos_desktop.csv"
