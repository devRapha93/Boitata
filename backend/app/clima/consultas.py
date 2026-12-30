"""Consultas usadas pela API e pelo notificador: cidades, focos ativos, vento e ar."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.clima import fumaca, qualidade_ar
from app.clima import vento as vento_mod
from app.core.config import get_settings

STATUS_ATIVOS = ("preliminar", "confirmado", "em_combate")


def cidades(db: Session) -> list[fumaca.Cidade]:
    return [
        fumaca.Cidade(nome, lat, lon)
        for nome, lat, lon in db.execute(
            text(
                "SELECT nome, ST_Y(geom), ST_X(geom) FROM areas WHERE tipo = 'cidade' ORDER BY nome"
            )
        )
    ]


def focos_ativos(db: Session, agora: datetime | None = None) -> list[fumaca.FocoAtivo]:
    desde = (agora or datetime.now(UTC)) - timedelta(hours=6)
    return [
        fumaca.FocoAtivo(eid, lat, lon, status, municipio)
        for eid, lat, lon, status, municipio in db.execute(
            text(
                "SELECT id, ST_Y(geom_centro), ST_X(geom_centro), status, municipio "
                "FROM eventos WHERE status IN :st AND ultima_deteccao >= :desde"
            ).bindparams(bindparam("st", expanding=True)),
            {"st": list(STATUS_ATIVOS), "desde": desde},
        )
    ]


def carregar_vento() -> list[vento_mod.PontoVento]:
    s = get_settings()
    pontos = vento_mod.grade(s.bbox, s.vento_passo_graus)
    with httpx.Client(timeout=30) as cliente:
        return vento_mod.buscar(cliente, pontos, s.vento_horas_previsao)


def carregar_ar(pontos: list[tuple[float, float]]) -> list[qualidade_ar.Serie]:
    with httpx.Client(timeout=30) as cliente:
        return qualidade_ar.buscar(cliente, pontos)
