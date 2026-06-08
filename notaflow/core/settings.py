"""Config persistente do app (escolhas do onboarding). JSON em %LOCALAPPDATA%/NotaFlow/config.json.

Separado da fila/banco: isto e preferencia de uso (de onde vem a fatura, pra qual ERP vai),
nao estado de job. O painel le no inicio pra decidir entre wizard e dashboard."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

FONTES = ("upload", "portal", "pasta")
ALVOS = ("excel", "desktop", "sap_mock")


def caminho_config() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "NotaFlow" / "config.json"


@dataclass
class Config:
    # nomenclatura: 'fonte'/'alvo' nos dados = 'origem'/'destino' nos rotulos do painel
    onboarding_done: bool = False
    fonte: str = "upload"  # upload | portal | pasta
    portal_url: str = "http://localhost:5000"
    pasta_entrada: str = ""
    alvo: str = "excel"  # excel | desktop | sap_mock
    excel_path: str = "ERP-Lancamentos.xlsx"


def carregar() -> Config:
    p = caminho_config()
    if p.exists():
        try:
            dados = json.loads(p.read_text(encoding="utf-8"))
            return Config(**{**asdict(Config()), **{k: v for k, v in dados.items() if k in asdict(Config())}})
        except (OSError, ValueError, TypeError):
            pass
    return Config()


def salvar(cfg: Config) -> None:
    p = caminho_config()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(asdict(cfg), ensure_ascii=False, indent=2), encoding="utf-8")
