import pytest

from notaflow.cli import _parser, main


def test_version_sai_com_codigo_zero():
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0


def test_todos_os_subcomandos_tem_handler():
    p = _parser()
    for cmd in ("doctor", "setup", "init-db", "worker", "api", "portal", "painel", "demo"):
        assert getattr(p.parse_args([cmd]), "func", None) is not None, cmd
