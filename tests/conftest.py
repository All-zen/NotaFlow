import sqlite3

import pytest

from notaflow.core.db import init_db


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    init_db(c)
    yield c
    c.close()


@pytest.fixture
def fatura(tmp_path):
    def criar(nome="fatura.pdf", conteudo=b"conteudo-fixo-da-fatura"):
        caminho = tmp_path / nome
        caminho.write_bytes(conteudo)
        return caminho

    return criar
