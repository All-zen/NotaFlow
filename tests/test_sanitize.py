from notaflow.core.sanitize import neutralizar_formula


def test_prefixa_quando_comeca_com_gatilho():
    assert neutralizar_formula("=HYPERLINK('http://x')") == "'=HYPERLINK('http://x')"
    assert neutralizar_formula("+1+1") == "'+1+1"
    assert neutralizar_formula("-2+3") == "'-2+3"
    assert neutralizar_formula("@SUM(A1)") == "'@SUM(A1)"
    assert neutralizar_formula("\t=cmd") == "'\t=cmd"


def test_pula_whitespace_e_controle_antes_do_gatilho():
    # Sheets/Excel aparam o branco a esquerda e avaliam a formula -> tem que neutralizar mesmo assim
    assert neutralizar_formula(" =1+1") == "' =1+1"
    assert neutralizar_formula("\xa0=cmd") == "'\xa0=cmd"  # nbsp
    assert neutralizar_formula("　=cmd") == "'　=cmd"  # espaco ideografico
    assert neutralizar_formula("\x00=cmd") == "'\x00=cmd"  # NUL (controle)
    assert neutralizar_formula("\x0b+1") == "'\x0b+1"  # vertical tab


def test_nao_mexe_em_valor_normal():
    assert neutralizar_formula("ENERSUL DISTRIBUIDORA SA") == "ENERSUL DISTRIBUIDORA SA"
    assert neutralizar_formula("11.222.333/0001-81") == "11.222.333/0001-81"
    assert neutralizar_formula("  ENERSUL com espaco a esquerda") == "  ENERSUL com espaco a esquerda"
    assert neutralizar_formula("") == ""


def test_ignora_nao_string():
    assert neutralizar_formula(1234.56) == 1234.56
    assert neutralizar_formula(None) is None
