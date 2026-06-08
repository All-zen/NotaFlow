from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler

console = Console()
_configurado = False


def configurar_logging(nivel: int = logging.INFO, arquivo: str | None = "logs/notaflow.log") -> logging.Logger:
    global _configurado
    raiz = logging.getLogger("notaflow")
    if _configurado:
        return raiz

    raiz.setLevel(nivel)
    raiz.propagate = False

    rich = RichHandler(console=console, show_path=False, rich_tracebacks=True, log_time_format="[%H:%M:%S]")
    rich.setFormatter(logging.Formatter("%(message)s"))
    raiz.addHandler(rich)

    if arquivo:
        Path(arquivo).parent.mkdir(parents=True, exist_ok=True)
        # rotaciona pra o log nao crescer sem limite num worker de longa duracao (5 MB x 3 arquivos)
        em_arquivo = RotatingFileHandler(arquivo, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        em_arquivo.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"))
        raiz.addHandler(em_arquivo)

    _configurado = True
    return raiz


def get_logger(nome: str = "notaflow") -> logging.Logger:
    if nome == "notaflow" or nome.startswith("notaflow."):
        return logging.getLogger(nome)
    return logging.getLogger(f"notaflow.{nome}")
