from notaflow.ocr.parser import LIMIAR_CONFIANCA, cnpj_valido, extrair_campos

# CNPJ 11.222.333/0001-81 tem digitos verificadores corretos (conferidos pelo modulo 11).
FATURA = """ACME DISTRIBUIDORA DE ALIMENTOS LTDA
CNPJ: 11.222.333/0001-81
Rua das Flores, 100 - Porto Alegre/RS

Data de emissao: 15/03/2026

Descricao               Valor
Produto A             R$ 1.200,00
Produto B               R$ 234,56
TOTAL                 R$ 1.434,56
"""


def test_cnpj_valido_extrai_e_formata():
    campos = extrair_campos(FATURA)
    assert campos.cnpj == "11.222.333/0001-81"
    assert campos.confiancas["cnpj"] == 0.95


def test_cnpj_funcao_aceita_valido_e_rejeita_invalido():
    assert cnpj_valido("11.222.333/0001-81")
    assert not cnpj_valido("11.222.333/0001-80")  # digito errado
    assert not cnpj_valido("11.111.111/1111-11")  # todos iguais
    assert not cnpj_valido("123")


def test_cnpj_digito_errado_baixa_confianca():
    texto = "EMPRESA X\nCNPJ 11.222.333/0001-80\n"
    campos = extrair_campos(texto)
    assert campos.confiancas["cnpj"] == 0.4


def test_data_tres_formatos_normalizam_para_iso():
    for bruto in ("15/03/2026", "15-03-2026", "2026-03-15"):
        campos = extrair_campos(f"Data de emissao: {bruto}")
        assert campos.data_emissao == "2026-03-15"


def test_data_desambigua_por_contexto():
    texto = "Vencimento: 20/04/2026\nData de emissao: 15/03/2026\n"
    campos = extrair_campos(texto)
    assert campos.data_emissao == "2026-03-15"
    assert campos.confiancas["data_emissao"] == 0.9


def test_data_invalida_e_ignorada():
    campos = extrair_campos("Data de emissao: 31/02/2026")  # dia invalido
    assert campos.data_emissao is None


def test_total_pega_maior_valor_perto_da_palavra_total():
    campos = extrair_campos(FATURA)
    assert campos.total == 1434.56
    assert campos.confiancas["total"] == 0.85


def test_total_fallback_maior_valor_quando_sem_palavra_total():
    texto = "Item A R$ 50,00\nItem B R$ 980,00\nItem C R$ 120,00\n"
    campos = extrair_campos(texto)
    assert campos.total == 980.0
    assert campos.confiancas["total"] == 0.5


def test_fornecedor_primeira_linha_com_mais_de_tres_palavras():
    campos = extrair_campos(FATURA)
    assert campos.fornecedor == "ACME DISTRIBUIDORA DE ALIMENTOS LTDA"


def test_texto_vazio_zera_tudo():
    campos = extrair_campos("")
    assert campos.cnpj is None
    assert campos.data_emissao is None
    assert campos.total is None
    assert campos.fornecedor is None
    assert campos.confianca_media == 0.0


def test_fatura_boa_passa_do_limiar_e_borrada_cai_para_revisao():
    boa = extrair_campos(FATURA)
    assert boa.confianca_media >= LIMIAR_CONFIANCA

    borrada = extrair_campos("NF servico\nCNPJ 11.222.333/0001-80\nvalor aproximado")
    assert borrada.confianca_media < LIMIAR_CONFIANCA


def test_total_nao_confunde_ncm_com_valor():
    texto = "Leite UHT NCM 0402.21.10 unidade\nTOTAL DA NOTA R$ 90,00\n"
    assert extrair_campos(texto).total == 90.0


def test_total_ignora_subtotal_e_desconto():
    texto = "Subtotal: R$ 1.500,00\nDesconto: R$ 300,00\nTotal a pagar: R$ 1.200,00\n"
    assert extrair_campos(texto).total == 1200.0


def test_total_pega_o_total_geral_que_vem_por_ultimo():
    texto = "Valor total dos produtos R$ 4.000,00\nDesconto R$ 2.500,00\nValor TOTAL da nota R$ 1.500,00\n"
    assert extrair_campos(texto).total == 1500.0


def test_total_sem_milhar_explicito():
    assert extrair_campos("TOTAL R$ 1200,00").total == 1200.0


def test_cnpj_nao_sai_de_dentro_da_chave_de_acesso():
    chave = "35200611222333000181550010000000040000000400"  # 44 digitos, embute o CNPJ
    texto = f"Chave de acesso: {chave}\nEMPRESA BOA LTDA COMERCIO DE ALIMENTOS\nCNPJ: 11.222.333/0001-81\n"
    assert extrair_campos(texto).cnpj == "11.222.333/0001-81"


def test_formato_us_nao_vira_valor_truncado():
    assert extrair_campos("Total US$ 1,234.56").total != 234.56


def test_fornecedor_curto_ausente_nao_reprova_fatura_forte():
    texto = "JBS SA\nCNPJ: 11.222.333/0001-81\nData de emissao: 15/03/2026\nTOTAL R$ 1.434,56\n"
    assert extrair_campos(texto).confianca_media >= LIMIAR_CONFIANCA
