"""Localiza os binarios nativos (Tesseract/Poppler) e monta o ambiente pra subprocessos,
sem depender do PATH do terminal. Usado pelo `setup` (cli) e pelo wizard (painel)."""

from __future__ import annotations

import os
from pathlib import Path


def tesseract_dir() -> Path | None:
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR"
    return p if (p / "tesseract.exe").exists() else None


def poppler_bin() -> str | None:
    base = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    if not base.exists():
        return None
    return next((str(p.parent) for p in base.glob("oschwartz10612.Poppler_*/**/pdfinfo.exe")), None)


def tessdata_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "tessdata"


def env_subprocess() -> dict[str, str]:
    """os.environ + PATH (Tesseract/Poppler) e TESSDATA_PREFIX embutidos, pra um subprocesso
    achar os binarios mesmo que o terminal que abriu o app esteja com PATH velho."""
    env = dict(os.environ)
    extra = [str(d) for d in (tesseract_dir(), poppler_bin()) if d]
    if extra:
        env["PATH"] = os.pathsep.join(extra) + os.pathsep + env.get("PATH", "")
    if tessdata_dir().exists():
        env["TESSDATA_PREFIX"] = str(tessdata_dir())
    # saida em UTF-8 pra acentuacao chegar limpa ao painel e ao console
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env
