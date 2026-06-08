import pytest
from fastapi.testclient import TestClient

from notaflow.api.main import criar_app
from notaflow.core.db import conectar
from notaflow.core.models import Estado
from notaflow.core.state import transicionar


@pytest.fixture
def cliente(tmp_path):
    db = tmp_path / "api.db"
    uploads = tmp_path / "uploads"
    app = criar_app(db_path=str(db), upload_dir=str(uploads))
    with TestClient(app) as c:
        c._db = str(db)
        c._uploads = uploads
        yield c


def _subir(cliente, nome="nota.pdf", conteudo=b"conteudo-da-fatura"):
    # prefixo %PDF- = assinatura real exigida pela validacao de tipo (magic bytes)
    return cliente.post("/jobs", files={"arquivo": (nome, b"%PDF-1.4\n" + conteudo, "application/pdf")})


def test_post_jobs_enfileira_pdf(cliente):
    r = _subir(cliente)
    assert r.status_code == 201
    corpo = r.json()
    assert corpo["state"] == "RECEBIDO"
    assert corpo["source"] == "upload"


def test_post_jobs_duplicata_retorna_409(cliente):
    primeiro = _subir(cliente).json()
    repetido = _subir(cliente)
    assert repetido.status_code == 409
    assert repetido.json()["id"] == primeiro["id"]
    assert repetido.json()["duplicata"] is True


def test_get_job_traz_timeline(cliente):
    job_id = _subir(cliente).json()["id"]
    r = cliente.get(f"/jobs/{job_id}")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["id"] == job_id
    assert corpo["eventos"][0]["to_state"] == "RECEBIDO"


def test_get_job_inexistente_404(cliente):
    assert cliente.get("/jobs/nao-existe").status_code == 404


def test_lista_filtra_por_estado(cliente):
    _subir(cliente, "a.pdf", b"aaa")
    _subir(cliente, "b.pdf", b"bbb")
    todos = cliente.get("/jobs").json()
    assert len(todos) == 2
    recebidos = cliente.get("/jobs", params={"state": "RECEBIDO"}).json()
    assert len(recebidos) == 2
    falhos = cliente.get("/jobs", params={"state": "FALHOU"}).json()
    assert falhos == []


def test_retry_so_em_estado_reprocessavel(cliente):
    job_id = _subir(cliente).json()["id"]
    # RECEBIDO nao e reprocessavel
    assert cliente.post(f"/jobs/{job_id}/retry").status_code == 409

    conn = conectar(cliente._db)
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    from notaflow.core.models import Job

    job = Job.from_row(row)
    transicionar(conn, job, Estado.OCR_EM_ANDAMENTO)
    transicionar(conn, job, Estado.FALHOU, "forcado")
    conn.close()

    r = cliente.post(f"/jobs/{job_id}/retry")
    assert r.status_code == 200
    assert r.json()["state"] == "RECEBIDO"
    assert r.json()["attempts"] == 0


def test_aprovar_revisao_humana_vai_para_validado(cliente):
    job_id = _subir(cliente).json()["id"]
    conn = conectar(cliente._db)
    from notaflow.core.models import Job

    job = Job.from_row(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
    transicionar(conn, job, Estado.OCR_EM_ANDAMENTO)
    transicionar(conn, job, Estado.EXTRAIDO)
    transicionar(conn, job, Estado.REVISAO_HUMANA, "confianca baixa")
    conn.close()

    r = cliente.post(f"/jobs/{job_id}/aprovar")
    assert r.status_code == 200
    assert r.json()["state"] == "VALIDADO"
    # nao da pra aprovar de novo (ja saiu de REVISAO_HUMANA)
    assert cliente.post(f"/jobs/{job_id}/aprovar").status_code == 409


def test_upload_ignora_filename_malicioso(cliente):
    # path traversal: o filename do cliente nao pode escapar de uploads/
    r = cliente.post(
        "/jobs",
        files={"arquivo": ("../../evil.pdf", b"%PDF-1.4\nx", "application/pdf")},
    )
    assert r.status_code == 201
    gravados = list(cliente._uploads.iterdir())
    assert len(gravados) == 1
    nome = gravados[0].name
    assert "evil" not in nome and ".." not in nome
    assert nome.endswith(".pdf") and len(nome) == 64 + len(".pdf")  # sha256 hex + extensao


def test_upload_rejeita_tipo_nao_suportado(cliente):
    r = cliente.post(
        "/jobs",
        files={"arquivo": ("x.pdf", b"<html>nao sou pdf</html>", "application/pdf")},
    )
    assert r.status_code == 400


def test_upload_acima_do_teto_retorna_413(tmp_path):
    # corpo pequeno: passa o middleware (margem) e e barrado dentro do handler por _ler_com_teto
    app = criar_app(db_path=str(tmp_path / "t.db"), upload_dir=str(tmp_path / "up"), max_upload_bytes=10)
    with TestClient(app) as c:
        r = c.post("/jobs", files={"arquivo": ("g.pdf", b"%PDF-1.4\n" + b"x" * 50, "application/pdf")})
    assert r.status_code == 413


def test_corpo_gigante_barrado_na_borda_por_content_length(tmp_path):
    # corpo > teto + margem: o middleware corta pelo Content-Length ANTES de bufferizar o multipart
    app = criar_app(db_path=str(tmp_path / "t.db"), upload_dir=str(tmp_path / "up"), max_upload_bytes=10)
    with TestClient(app) as c:
        r = c.post("/jobs", files={"arquivo": ("g.pdf", b"%PDF-1.4\n" + b"x" * (100 * 1024), "application/pdf")})
    assert r.status_code == 413
    assert r.json()["detail"] == "corpo da requisicao acima do limite"


def test_health_conta_por_estado(cliente):
    _subir(cliente)
    r = cliente.get("/health")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["ok"] is True
    assert corpo["total"] == 1
    assert corpo["por_estado"]["RECEBIDO"] == 1
