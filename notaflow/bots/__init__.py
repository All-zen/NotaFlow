"""Bots de lancamento. Cada alvo implementa o protocolo Lancador.

Imports concretos adiados: win32com/pyautogui so existem no Windows."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..core.models import CamposFatura, Target


@runtime_checkable
class Lancador(Protocol):
    # idempotencia = chave do job (sha256 do arquivo): um adapter transacional (REST/banco) a manda
    # como Idempotency-Key/chave externa pra um retro nao duplicar o lancamento. Excel/desktop ignoram.
    def lancar(self, campos: CamposFatura, idempotencia: str | None = None) -> str: ...


def lancador_para(target: str) -> Lancador:
    if target == Target.EXCEL:
        from .com_excel import LancadorExcel

        return LancadorExcel()
    if target == Target.DESKTOP:
        from .desktop_entry import LancadorDesktop

        return LancadorDesktop()
    if target == Target.SAP_MOCK:
        from .sap_adapter import SapGuiAdapter

        return SapGuiAdapter()
    raise ValueError(f"alvo de lancamento desconhecido: {target}")
