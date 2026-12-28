"""Operações de gravação usadas pelos coletores."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.models import Deteccao, ExecucaoColeta

if TYPE_CHECKING:
    from app.collectors.base import DeteccaoBruta


def gravar_deteccoes(sessao: Session, deteccoes: Sequence[DeteccaoBruta]) -> int:
    """Insere sem duplicar (hash_origem único). Devolve quantas eram novas."""
    if not deteccoes:
        return 0
    linhas = [
        {
            "fonte": d.fonte,
            "observado_em": d.observado_em,
            "geom": f"SRID=4326;POINT({d.lon} {d.lat})",
            "pixel_m": d.pixel_m,
            "frp_mw": d.frp_mw,
            "confianca_fonte": d.confianca_fonte,
            "extra": d.extra or None,
            "hash_origem": d.hash_origem,
        }
        for d in deteccoes
    ]
    stmt = (
        insert(Deteccao)
        .values(linhas)
        .on_conflict_do_nothing(index_elements=["hash_origem"])
        .returning(Deteccao.id)
    )
    novos = sessao.execute(stmt).fetchall()
    sessao.commit()
    return len(novos)


def abrir_execucao(sessao: Session, fonte: str, inicio: datetime) -> ExecucaoColeta:
    execucao = ExecucaoColeta(fonte=fonte, inicio=inicio)
    sessao.add(execucao)
    sessao.commit()
    return execucao


def fechar_execucao(
    sessao: Session,
    execucao: ExecucaoColeta,
    *,
    recebidos: int,
    novos: int,
    cobertura_nuvem_pct: float | None,
) -> None:
    execucao.fim = datetime.now(UTC)
    execucao.itens_recebidos = recebidos
    execucao.itens_novos = novos
    execucao.cobertura_nuvem_pct = cobertura_nuvem_pct
    execucao.sucesso = True
    sessao.commit()


def registrar_falha(sessao: Session, execucao: ExecucaoColeta, erro: str) -> None:
    execucao.fim = datetime.now(UTC)
    execucao.sucesso = False
    execucao.erro = erro[:4000]
    sessao.commit()
