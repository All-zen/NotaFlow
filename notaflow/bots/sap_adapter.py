"""Adaptador SAP via SAP GUI Scripting, em mock por padrao.

A API publica (findById, sendVKey, transacao FB60) e a mesma do SAP real; o mock so loga cada
chamada. mock=False usa o COM real. No SAP de verdade seria:

    import win32com.client
    session = win32com.client.GetObject("SAPGUI").GetScriptingEngine.Children(0).Children(0)
    session.findById("wnd[0]/tbar[0]/okcd").text = "/nFB60"
    session.findById("wnd[0]").sendVKey(0)
    session.findById("wnd[0]/usr/ctxtINVFO-ACCNT").text = cnpj
    session.findById("wnd[0]/usr/txtINVFO-WRBTR").text = total
    session.findById("wnd[0]").sendVKey(11)

Ref: SAP GUI Scripting API (sapgui_scripting_api.pdf)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..core.logging_setup import get_logger
from ..core.models import CamposFatura

log = get_logger("sap")


@dataclass
class ChamadaSap:
    metodo: str
    alvo: str
    valor: str | None = None


class _ElementoMock:
    # imita o .text = valor do elemento SAP, so que logando

    def __init__(self, adapter: SapGuiAdapter, elemento_id: str):
        self._adapter = adapter
        self._id = elemento_id
        self._text = ""

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, valor: str) -> None:
        self._text = valor
        self._adapter._registrar("findById.text", self._id, valor)


def _so_digitos(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _valor_sap(total: float | None) -> str:
    return f"{total:.2f}".replace(".", ",") if total is not None else ""


class SapGuiAdapter:
    def __init__(self, mock: bool = True):
        self.mock = mock
        self.session = None
        self.chamadas: list[ChamadaSap] = []
        self._contador = 0

    def connect(self) -> SapGuiAdapter:
        if self.mock:
            self._registrar("GetObject", "SAPGUI")
            return self
        import win32com.client

        sap_gui = win32com.client.GetObject("SAPGUI")
        self.session = sap_gui.GetScriptingEngine.Children(0).Children(0)
        return self

    def find_by_id(self, elemento_id: str):
        self._registrar("findById", elemento_id)
        return _ElementoMock(self, elemento_id) if self.mock else self.session.findById(elemento_id)

    def send_vkey(self, tecla: int) -> None:
        self._registrar("sendVKey", "wnd[0]", str(tecla))
        if not self.mock:
            self.session.findById("wnd[0]").sendVKey(tecla)

    def abrir_transacao(self, codigo: str) -> None:
        self.find_by_id("wnd[0]/tbar[0]/okcd").text = f"/n{codigo}"
        self.send_vkey(0)

    def lancar_fatura(self, campos: CamposFatura, idempotencia: str | None = None) -> str:
        self.connect()
        self.abrir_transacao("FB60")
        self.find_by_id("wnd[0]/usr/ctxtINVFO-ACCNT").text = _so_digitos(campos.cnpj)
        self.find_by_id("wnd[0]/usr/txtINVFO-BLDAT").text = campos.data_emissao or ""
        self.find_by_id("wnd[0]/usr/txtINVFO-WRBTR").text = _valor_sap(campos.total)
        if idempotencia:
            # num SAP real isto iria no campo de referencia (XBLNR) -> retro nao duplica o documento
            self.find_by_id("wnd[0]/usr/txtINVFO-XBLNR").text = idempotencia[:16]
        self.send_vkey(0)
        self.send_vkey(11)  # salvar
        doc = self._proximo_documento()
        log.info("FB60: fatura de %s lancada como documento %s (mock=%s)", campos.fornecedor, doc, self.mock)
        return doc

    def lancar(self, campos: CamposFatura, idempotencia: str | None = None) -> str:
        return self.lancar_fatura(campos, idempotencia)

    def _proximo_documento(self) -> str:
        self._contador += 1
        return f"51{self._contador:08d}"

    def _registrar(self, metodo: str, alvo: str, valor: str | None = None) -> None:
        self.chamadas.append(ChamadaSap(metodo, alvo, valor))
        log.info("session.%s(%r)%s", metodo, alvo, f".text = {valor!r}" if valor is not None else "")
