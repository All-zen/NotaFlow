"""Enums e dataclasses do dominio. Espelham as colunas de `notaflow.db`."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum


class Estado(StrEnum):
    RECEBIDO = "RECEBIDO"
    OCR_EM_ANDAMENTO = "OCR_EM_ANDAMENTO"
    EXTRAIDO = "EXTRAIDO"
    VALIDADO = "VALIDADO"
    LANCANDO = "LANCANDO"
    CONCLUIDO = "CONCLUIDO"
    RETENTANDO = "RETENTANDO"
    REVISAO_HUMANA = "REVISAO_HUMANA"
    FALHOU = "FALHOU"


class Source(StrEnum):
    PORTAL = "portal"
    UPLOAD = "upload"


class Target(StrEnum):
    EXCEL = "excel"
    DESKTOP = "desktop"
    SAP_MOCK = "sap_mock"


# Estados em que o worker para: terminais ou a espera de evento externo
# (aprovacao humana / backoff de retentativa).
ESTADOS_REPOUSO = frozenset(
    {Estado.CONCLUIDO, Estado.FALHOU, Estado.REVISAO_HUMANA, Estado.RETENTANDO}
)


@dataclass
class Job:
    id: str
    idempotency_key: str
    source: str
    file_path: str
    state: str = Estado.RECEBIDO.value
    attempts: int = 0
    max_attempts: int = 3
    payload_json: str | None = None
    target: str = Target.EXCEL.value
    error: str | None = None
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, row) -> Job:
        return cls(
            id=row["id"],
            idempotency_key=row["idempotency_key"],
            source=row["source"],
            file_path=row["file_path"],
            state=row["state"],
            attempts=row["attempts"],
            max_attempts=row["max_attempts"],
            payload_json=row["payload_json"],
            target=row["target"],
            error=row["error"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @property
    def payload(self) -> dict:
        return json.loads(self.payload_json) if self.payload_json else {}

    @property
    def id_curto(self) -> str:
        return self.id[:8]


# Pesos do gate de confianca: o CNPJ (validado por digito verificador) e o sinal de identidade
# mais forte; o fornecedor e heuristico e fraco, entao pesa pouco e nao afunda uma fatura boa
# quando o nome curto (ex.: "JBS SA") nao bate a heuristica.
PESOS_CONFIANCA = {"cnpj": 0.35, "total": 0.30, "data_emissao": 0.20, "fornecedor": 0.15}


@dataclass
class CamposFatura:
    fornecedor: str | None = None
    cnpj: str | None = None
    data_emissao: str | None = None
    total: float | None = None
    confiancas: dict[str, float] = field(default_factory=dict)

    @property
    def confianca_media(self) -> float:
        if not self.confiancas:
            return 0.0
        peso = sum(PESOS_CONFIANCA.get(campo, 0.0) for campo in self.confiancas)
        if peso == 0:
            return sum(self.confiancas.values()) / len(self.confiancas)
        return sum(c * PESOS_CONFIANCA.get(campo, 0.0) for campo, c in self.confiancas.items()) / peso

    def to_payload(self) -> dict:
        return {
            "fornecedor": self.fornecedor,
            "cnpj": self.cnpj,
            "data_emissao": self.data_emissao,
            "total": self.total,
            "confiancas": self.confiancas,
            "confianca_media": round(self.confianca_media, 3),
        }

    @classmethod
    def from_payload(cls, dados: dict) -> CamposFatura:
        return cls(
            fornecedor=dados.get("fornecedor"),
            cnpj=dados.get("cnpj"),
            data_emissao=dados.get("data_emissao"),
            total=dados.get("total"),
            confiancas=dados.get("confiancas", {}),
        )
