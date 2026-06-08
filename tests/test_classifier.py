from datetime import date

import requests

from notaflow.ai import classifier
from notaflow.core.models import CamposFatura

HOJE = date(2026, 6, 7)


def _campos(cnpj="11.222.333/0001-81", total=100.0, data="2026-03-15", fornecedor="ACME LTDA COMERCIO"):
    return CamposFatura(
        fornecedor=fornecedor,
        cnpj=cnpj,
        data_emissao=data,
        total=total,
        confiancas={"cnpj": 0.95, "total": 0.85, "data_emissao": 0.9, "fornecedor": 0.6},
    )


def _resposta_fake(conteudo: str):
    class Fake:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": conteudo}}]}

    return Fake()


def test_categorizar_por_palavra_chave():
    assert classifier.categorizar("conta de energia eletrica kWh") == "energia"
    assert classifier.categorizar("servico de internet banda larga") == "telecom"
    assert classifier.categorizar("nota de material e insumo") == "material"
    assert classifier.categorizar("prestacao de servico de manutencao") == "servico"
    assert classifier.categorizar("texto qualquer sem pista") == "outros"


def test_flags_cnpj_invalido_total_ausente_data_futura():
    assert classifier.flags_bloqueantes(_campos(cnpj="11.222.333/0001-80"), HOJE) == ["cnpj_invalido"]
    assert classifier.flags_bloqueantes(_campos(total=None), HOJE) == ["total_ausente"]
    assert classifier.flags_bloqueantes(_campos(data="2099-01-01"), HOJE) == ["data_futura"]


def test_fatura_valida_sem_flags():
    assert classifier.flags_bloqueantes(_campos(), HOJE) == []


def test_classificar_sem_llm_aprova_pelas_regras():
    d = classifier.classificar(_campos(), "conta de energia", usar_llm=False, hoje=HOJE)
    assert d.aprovado
    assert d.fonte == "regras"
    assert d.categoria == "energia"


def test_classificar_reprova_quando_ha_flag():
    d = classifier.classificar(_campos(cnpj="11.222.333/0001-80"), "material", usar_llm=False, hoje=HOJE)
    assert not d.aprovado
    assert "cnpj_invalido" in d.flags


def test_consultar_llm_aprova(monkeypatch):
    conteudo = '{"categoria": "energia", "aprovar": true, "motivo": "ok"}'
    monkeypatch.setattr(classifier.requests, "post", lambda *a, **k: _resposta_fake(conteudo))
    r = classifier.consultar_llm(_campos(), "conta de energia")
    assert r is not None
    assert r.aprovar and r.categoria == "energia"


def test_consultar_llm_indisponivel_retorna_none(monkeypatch):
    def recusa(*a, **k):
        raise requests.ConnectionError("conexao recusada")

    monkeypatch.setattr(classifier.requests, "post", recusa)
    assert classifier.consultar_llm(_campos(), "x") is None


def test_consultar_llm_json_invalido_retorna_none(monkeypatch):
    monkeypatch.setattr(classifier.requests, "post", lambda *a, **k: _resposta_fake("nao e json"))
    assert classifier.consultar_llm(_campos(), "x") is None


def test_consultar_llm_aprovar_como_string_e_coagido(monkeypatch):
    conteudo = '{"categoria": "material", "aprovar": "false", "motivo": "x"}'
    monkeypatch.setattr(classifier.requests, "post", lambda *a, **k: _resposta_fake(conteudo))
    r = classifier.consultar_llm(_campos(), "x")
    assert r is not None and r.aprovar is False


def test_classificar_com_llm_reprovando_vai_para_revisao(monkeypatch):
    conteudo = '{"categoria": "servico", "aprovar": false, "motivo": "valor suspeito"}'
    monkeypatch.setattr(classifier.requests, "post", lambda *a, **k: _resposta_fake(conteudo))
    d = classifier.classificar(_campos(), "servico", usar_llm=True, hoje=HOJE)
    assert not d.aprovado
    assert d.fonte == "llm"


def test_classificar_degrada_para_revisao_quando_llm_fora(monkeypatch):
    def recusa(*a, **k):
        raise requests.Timeout("estourou")

    monkeypatch.setattr(classifier.requests, "post", recusa)
    d = classifier.classificar(_campos(), "x", usar_llm=True, hoje=HOJE)
    assert not d.aprovado
    assert d.fonte == "degradacao"
