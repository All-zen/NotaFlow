from notaflow.core import settings


def test_default_quando_nao_existe(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cfg = settings.carregar()
    assert cfg.onboarding_done is False
    assert cfg.fonte == "upload"
    assert cfg.alvo == "excel"


def test_salvar_e_recarregar(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cfg = settings.Config(onboarding_done=True, fonte="portal", portal_url="http://x:5000", alvo="sap_mock")
    settings.salvar(cfg)
    de_volta = settings.carregar()
    assert de_volta.onboarding_done is True
    assert de_volta.fonte == "portal"
    assert de_volta.portal_url == "http://x:5000"
    assert de_volta.alvo == "sap_mock"


def test_ignora_chave_desconhecida(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    p = settings.caminho_config()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('{"fonte": "pasta", "lixo": 123}', encoding="utf-8")
    cfg = settings.carregar()
    assert cfg.fonte == "pasta"
    assert not hasattr(cfg, "lixo")
