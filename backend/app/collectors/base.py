"""Interface comum dos coletores.

Cada coletor só precisa implementar `coletar()`, que busca e normaliza os dados da fonte.
O método `executar()` cuida do resto: grava sem duplicar e registra a rodada.
"""

from __future__ import annotations

import hashlib
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DeteccaoBruta:
    fonte: str
    observado_em: datetime
    lat: float
    lon: float
    pixel_m: float | None = None
    frp_mw: float | None = None
    confianca_fonte: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.observado_em.tzinfo is None:
            raise ValueError("observado_em precisa ter fuso horário (UTC)")

    @property
    def hash_origem(self) -> str:
        """Identidade estável: mesma fonte, mesmo instante, mesmo ponto = mesma detecção."""
        chave = (
            f"{self.fonte}|{self.observado_em.astimezone(UTC).isoformat()}|"
            f"{self.lat:.4f}|{self.lon:.4f}"
        )
        return hashlib.sha256(chave.encode()).hexdigest()


@dataclass(slots=True)
class ResultadoColeta:
    deteccoes: list[DeteccaoBruta]
    cobertura_nuvem_pct: float | None = None


class Coletor(ABC):
    fonte: str
    intervalo_min: int

    @abstractmethod
    def coletar(self) -> ResultadoColeta:
        """Busca dados novos e devolve detecções normalizadas, recortadas pela região."""

    def executar(self, sessao: Session) -> int:
        from app.db import repositorio

        inicio = datetime.now(UTC)
        execucao = repositorio.abrir_execucao(sessao, self.fonte, inicio)
        try:
            resultado = self.coletar()
            novos = repositorio.gravar_deteccoes(sessao, resultado.deteccoes)
            repositorio.fechar_execucao(
                sessao,
                execucao,
                recebidos=len(resultado.deteccoes),
                novos=novos,
                cobertura_nuvem_pct=resultado.cobertura_nuvem_pct,
            )
            log.info(
                "coleta concluída",
                extra={
                    "dados": {
                        "fonte": self.fonte,
                        "recebidos": len(resultado.deteccoes),
                        "novos": novos,
                        "duracao_s": (datetime.now(UTC) - inicio).total_seconds(),
                    }
                },
            )
            return novos
        except Exception as exc:
            sessao.rollback()
            repositorio.registrar_falha(sessao, execucao, repr(exc))
            log.exception("coleta falhou", extra={"dados": {"fonte": self.fonte}})
            raise
