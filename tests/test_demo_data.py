from notaflow.demo_data import _cnpj, gerar_samples
from notaflow.ocr.parser import cnpj_valido


def test_gera_cinco_pdfs_com_duplicata_byte_identica(tmp_path):
    arquivos = gerar_samples(str(tmp_path))
    assert len(arquivos) == 5
    original = (tmp_path / "fatura_01_energia.pdf").read_bytes()
    duplicata = (tmp_path / "fatura_05_duplicata.pdf").read_bytes()
    assert original == duplicata
    assert all(b.read_bytes().startswith(b"%PDF") for b in arquivos)


def test_cnpjs_gerados_passam_no_digito_verificador():
    assert cnpj_valido(_cnpj("061981180001"))
    assert cnpj_valido(_cnpj("112223330001"))
    assert cnpj_valido(_cnpj("334455660001"))
