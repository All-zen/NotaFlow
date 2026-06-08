import pytest

from notaflow.core.retry import (
    ElementoNaoEncontrado,
    PopupInesperado,
    calcular_espera,
    com_retry,
)


def test_sucesso_na_segunda_tentativa():
    chamadas = []

    @com_retry(excecoes=(PopupInesperado,), tentativas=3, dormir=lambda s: None)
    def acao():
        chamadas.append(1)
        if len(chamadas) < 2:
            raise PopupInesperado("modal")
        return "ok"

    assert acao() == "ok"
    assert len(chamadas) == 2


def test_estouro_propaga_ultimo_erro():
    chamadas = []

    @com_retry(excecoes=(ElementoNaoEncontrado,), tentativas=3, dormir=lambda s: None)
    def acao():
        chamadas.append(1)
        raise ElementoNaoEncontrado("sumiu")

    with pytest.raises(ElementoNaoEncontrado):
        acao()
    assert len(chamadas) == 3


def test_excecao_fora_da_lista_nao_faz_retry():
    chamadas = []

    @com_retry(excecoes=(PopupInesperado,), tentativas=3, dormir=lambda s: None)
    def acao():
        chamadas.append(1)
        raise ValueError("outro tipo")

    with pytest.raises(ValueError):
        acao()
    assert len(chamadas) == 1


def test_jitter_dentro_do_range():
    esperas = []

    @com_retry(excecoes=(PopupInesperado,), tentativas=4, backoff_base=2.0, jitter_frac=0.1, dormir=esperas.append)
    def acao():
        raise PopupInesperado("x")

    with pytest.raises(PopupInesperado):
        acao()
    assert len(esperas) == 3  # dorme antes das tentativas 1,2,3
    for tentativa, espera in zip((1, 2, 3), esperas, strict=True):
        base = 2.0**tentativa
        assert base <= espera < base * 1.1


def test_backoff_sem_jitter_e_exponencial():
    assert calcular_espera(1, 2.0, 0.0, _rng=lambda: 0.0) == 2.0
    assert calcular_espera(2, 2.0, 0.0, _rng=lambda: 0.0) == 4.0
    assert calcular_espera(3, 2.0, 0.0, _rng=lambda: 0.0) == 8.0


def test_tentativas_invalida_falha_rapido():
    with pytest.raises(ValueError):
        com_retry(tentativas=0)


def test_aceita_uma_classe_sem_tupla():
    chamadas = []

    @com_retry(PopupInesperado, tentativas=2, dormir=lambda s: None)
    def acao():
        chamadas.append(1)
        if len(chamadas) < 2:
            raise PopupInesperado("modal")
        return "ok"

    assert acao() == "ok"
    assert len(chamadas) == 2
