from notaflow.ai.classifier import Decisao
from notaflow.core.models import Estado
from notaflow.core.queue import enfileirar, worker_loop
from notaflow.ocr.extract import TextoExtraido
from notaflow.pipeline import montar_handlers

FATURA_BOA = """ACME DISTRIBUIDORA DE ALIMENTOS LTDA
CNPJ: 11.222.333/0001-81
Data de emissao: 15/03/2024
TOTAL R$ 1.434,56
"""

FATURA_CNPJ_INVALIDO = """EMPRESA X COMERCIO DE COISAS
CNPJ: 11.222.333/0001-80
Data de emissao: 15/03/2024
TOTAL R$ 1.000,00
"""

# campos ok mas sem as palavras-chave e sem fornecedor -> confianca abaixo do limiar, depende da IA
TEXTO_BAIXA_CONF = "JBS SA\n11.222.333/0001-81\n15/03/2024\nR$ 1.234,56\n"


class _Lancador:
    def __init__(self):
        self.lancados = []

    def lancar(self, campos, idempotencia=None):
        self.lancados.append(campos)
        return "ERP-OK-001"


def _handlers(texto, lancador=None, classificar=None, **extra):
    lancador = lancador or _Lancador()
    kwargs = {
        "extrair_texto": lambda _path: TextoExtraido(texto=texto, paginas=1, duracao_ms=1),
        "lancador_para": lambda _target: lancador,
        **extra,
    }
    if classificar is not None:
        kwargs["classificar"] = classificar
    return montar_handlers(**kwargs), lancador


def _estado(conn):
    return conn.execute("SELECT state FROM jobs").fetchone()["state"]


def test_pipeline_aprova_e_lanca(conn, fatura):
    enfileirar(conn, fatura())
    handlers, lancador = _handlers(FATURA_BOA)
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    assert _estado(conn) == Estado.CONCLUIDO.value
    assert len(lancador.lancados) == 1
    assert lancador.lancados[0].total == 1434.56


def test_pipeline_cnpj_invalido_vai_para_revisao(conn, fatura):
    enfileirar(conn, fatura())
    handlers, lancador = _handlers(FATURA_CNPJ_INVALIDO)
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    assert _estado(conn) == Estado.REVISAO_HUMANA.value
    assert lancador.lancados == []


def test_pipeline_baixa_confianca_sem_ia_vai_para_revisao(conn, fatura):
    enfileirar(conn, fatura())

    def so_regras(c, t="", **kw):
        return Decisao(True, "outros", "regras ok", "regras")

    handlers, _ = _handlers(TEXTO_BAIXA_CONF, classificar=so_regras)
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    assert _estado(conn) == Estado.REVISAO_HUMANA.value


def test_pipeline_baixa_confianca_ia_nunca_aprova_sozinha(conn, fatura):
    # LLM so objeta: mesmo a IA dizendo "aprovar", confianca baixa vai pra revisao humana (nunca lanca sozinho)
    enfileirar(conn, fatura())

    def ia_aprova(c, t="", **kw):
        return Decisao(True, "servico", "ia ok", "llm")

    handlers, lancador = _handlers(TEXTO_BAIXA_CONF, classificar=ia_aprova)
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    assert _estado(conn) == Estado.REVISAO_HUMANA.value
    assert lancador.lancados == []


def test_pipeline_cnpj_fora_do_cadastro_vai_para_revisao(conn, fatura):
    # allowlist ligada: CNPJ valido e bem-extraido, mas fora do cadastro -> revisao (nao lanca sozinho)
    enfileirar(conn, fatura())
    handlers, lancador = _handlers(FATURA_BOA, cadastro_cnpjs={"00000000000000"})
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    assert _estado(conn) == Estado.REVISAO_HUMANA.value
    assert lancador.lancados == []


def test_pipeline_cnpj_no_cadastro_lanca(conn, fatura):
    enfileirar(conn, fatura())
    handlers, lancador = _handlers(FATURA_BOA, cadastro_cnpjs={"11222333000181"})
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    assert _estado(conn) == Estado.CONCLUIDO.value
    assert len(lancador.lancados) == 1


def test_pipeline_ocr_vazio_e_transitorio(conn, fatura):
    # OCR sem texto util -> OcrIlegivel (falha transitoria) -> RETENTANDO, nao "confianca baixa" silenciosa
    from notaflow.core.queue import processar_job, proximo_job

    enfileirar(conn, fatura())
    handlers, _ = _handlers("   ")
    processar_job(conn, proximo_job(conn), handlers)
    assert _estado(conn) == Estado.RETENTANDO.value


def test_pipeline_grava_timeline_de_eventos(conn, fatura):
    enfileirar(conn, fatura())
    handlers, _ = _handlers(FATURA_BOA)
    worker_loop(conn, handlers, intervalo=0, max_ociosas=1)
    estados = [r["to_state"] for r in conn.execute("SELECT to_state FROM job_events ORDER BY id")]
    assert estados == ["RECEBIDO", "OCR_EM_ANDAMENTO", "EXTRAIDO", "VALIDADO", "LANCANDO", "CONCLUIDO"]
