import pytest

import notaflow.demo_portal.app as appmod
from notaflow.demo_portal import criar_portal


@pytest.fixture
def cliente(tmp_path):
    (tmp_path / "fatura.pdf").write_bytes(b"%PDF-1.4 conteudo fake")
    app = criar_portal(samples_dir=str(tmp_path), chaos=False)
    app.config.update(TESTING=True)
    return app.test_client()


def test_faturas_exige_login(cliente):
    assert cliente.get("/faturas").status_code == 302


def test_login_demo_lista_faturas(cliente):
    r = cliente.post("/login", data={"usuario": "demo", "senha": "demo"}, follow_redirects=True)
    assert r.status_code == 200
    assert b"fatura.pdf" in r.data


def test_login_errado_401(cliente):
    assert cliente.post("/login", data={"usuario": "x", "senha": "y"}).status_code == 401


def test_baixa_pdf_apos_login(cliente):
    cliente.post("/login", data={"usuario": "demo", "senha": "demo"})
    r = cliente.get("/faturas/fatura.pdf")
    assert r.status_code == 200
    assert r.data.startswith(b"%PDF")


def test_path_traversal_bloqueado(cliente):
    cliente.post("/login", data={"usuario": "demo", "senha": "demo"})
    assert cliente.get("/faturas/passwd").status_code == 404


def test_baixa_pdf_com_samples_dir_relativo(tmp_path, monkeypatch):
    # regressao: o `notaflow demo` passa samples_dir relativo ("samples"); send_file (Flask 3)
    # da 500 com path relativo. criar_portal precisa resolver pra absoluto.
    monkeypatch.chdir(tmp_path)
    (tmp_path / "samples").mkdir()
    (tmp_path / "samples" / "fatura.pdf").write_bytes(b"%PDF-1.4 conteudo fake")
    app = criar_portal(samples_dir="samples", chaos=False)
    app.config.update(TESTING=True)
    c = app.test_client()
    c.post("/login", data={"usuario": "demo", "senha": "demo"})
    r = c.get("/faturas/fatura.pdf")
    assert r.status_code == 200
    assert r.data.startswith(b"%PDF")


def test_modo_caos_da_500(monkeypatch, tmp_path):
    (tmp_path / "f.pdf").write_bytes(b"%PDF fake")
    monkeypatch.setattr(appmod.time, "sleep", lambda _s: None)
    app = criar_portal(samples_dir=str(tmp_path), chaos=True, erro_a_cada=1)
    c = app.test_client()
    c.post("/login", data={"usuario": "demo", "senha": "demo"})
    assert c.get("/faturas").status_code == 500
