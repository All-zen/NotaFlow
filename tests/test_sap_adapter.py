from notaflow.bots.sap_adapter import SapGuiAdapter
from notaflow.core.models import CamposFatura


def _campos():
    return CamposFatura(
        fornecedor="ACME LTDA",
        cnpj="11.222.333/0001-81",
        data_emissao="2024-03-15",
        total=1234.56,
    )


def test_mock_abre_fb60_preenche_campos_e_retorna_documento():
    sap = SapGuiAdapter(mock=True)
    doc = sap.lancar(_campos())

    assert doc.startswith("51")
    alvos = [c.alvo for c in sap.chamadas]
    assert any("okcd" in a for a in alvos)  # abriu a transacao
    assert "wnd[0]/usr/ctxtINVFO-ACCNT" in alvos  # campo do fornecedor/CNPJ
    assert "wnd[0]/usr/txtINVFO-WRBTR" in alvos  # campo do valor


def test_mock_lanca_cnpj_so_com_digitos_e_valor_em_formato_sap():
    sap = SapGuiAdapter(mock=True)
    sap.lancar(_campos())
    valores = {c.alvo: c.valor for c in sap.chamadas if c.metodo == "findById.text"}
    assert valores["wnd[0]/usr/ctxtINVFO-ACCNT"] == "11222333000181"
    assert valores["wnd[0]/usr/txtINVFO-WRBTR"] == "1234,56"


def test_mock_gera_documentos_sequenciais():
    sap = SapGuiAdapter(mock=True)
    assert sap.lancar(_campos()) != sap.lancar(_campos())
