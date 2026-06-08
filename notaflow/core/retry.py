"""Retry com backoff exponencial + jitter, e as excecoes que disparam retry.
Cada bot traduz o erro bruto (timeout do Selenium, popup, OCR vazio) pra uma destas;
fora da lista, sobe na hora."""

from __future__ import annotations

import functools
import random
import time
from collections.abc import Callable, Iterable

from .logging_setup import get_logger

log = get_logger("retry")


class ErroResiliente(Exception):
    pass


class PopupInesperado(ErroResiliente):
    pass


class ElementoNaoEncontrado(ErroResiliente):
    pass


class OcrIlegivel(ErroResiliente):
    pass


class TelaCarregando(ErroResiliente):
    pass


EXCECOES_PADRAO: tuple[type[BaseException], ...] = (ErroResiliente, TimeoutError, OSError)


def calcular_espera(
    tentativa: int, backoff_base: float, jitter_frac: float, _rng: Callable[[], float] = random.random
) -> float:
    # backoff_base**tentativa + jitter em [0, jitter_frac*base). base=2.0 -> 2s, 4s, 8s...
    base = backoff_base**tentativa
    return base + _rng() * jitter_frac * base


def com_retry(
    excecoes: type[BaseException] | Iterable[type[BaseException]] = EXCECOES_PADRAO,
    tentativas: int = 3,
    backoff_base: float = 2.0,
    jitter_frac: float = 0.1,
    dormir: Callable[[float], None] = time.sleep,
):
    if tentativas < 1:
        raise ValueError("tentativas deve ser >= 1")
    # aceita tanto uma classe (@com_retry(PopupInesperado)) quanto um iteravel delas
    excecoes = (excecoes,) if isinstance(excecoes, type) else tuple(excecoes)

    def decorador(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            ultimo = None
            for tentativa in range(1, tentativas + 1):
                try:
                    return fn(*args, **kwargs)
                except excecoes as e:
                    ultimo = e
                    if tentativa >= tentativas:
                        break
                    espera = calcular_espera(tentativa, backoff_base, jitter_frac)
                    log.warning(
                        "%s falhou (%d/%d): %s -> retry em %.1fs",
                        getattr(fn, "__name__", "func"),
                        tentativa,
                        tentativas,
                        type(e).__name__,
                        espera,
                    )
                    dormir(espera)
            raise ultimo

        return wrapper

    return decorador
