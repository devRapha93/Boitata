"""Fusão no banco: pega detecções sem evento, agrupa e grava os eventos.

Roda no worker a cada poucos minutos e também pela linha de comando depois de um backfill:
    python -m app.fusion
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.fusion.regras import INATIVO_APOS, JANELA, EventoMem, Ponto, agrupar, classificar

log = logging.getLogger(__name__)

LOTE_PADRAO = 5000

_SQL_PENDENTES = text(
    """
    SELECT id, fonte, observado_em, ST_Y(geom) AS lat, ST_X(geom) AS lon, pixel_m,
           extra->>'satelite' AS satelite
    FROM deteccoes
    WHERE evento_id IS NULL
    ORDER BY observado_em, id
    LIMIT :lote
    """
)

_SQL_EVENTOS_CANDIDATOS = text(
    """
    SELECT e.id, e.status, d.id AS det_id, d.fonte, d.observado_em, ST_Y(d.geom) AS lat,
           ST_X(d.geom) AS lon, d.pixel_m, d.extra->>'satelite' AS satelite
    FROM eventos e
    JOIN deteccoes d ON d.evento_id = e.id
    WHERE e.primeira_deteccao <= :tmax AND e.ultima_deteccao >= :tmin
    ORDER BY e.id
    """
)

_SQL_ZONA = text(
    """
    UPDATE eventos e SET
      zona = CASE
        WHEN EXISTS (SELECT 1 FROM areas a WHERE a.tipo = 'flona'
                     AND ST_Intersects(a.geom, e.geom_centro)) THEN 'flona'
        WHEN EXISTS (SELECT 1 FROM areas a WHERE a.tipo = 'buffer'
                     AND ST_Intersects(a.geom, e.geom_centro)) THEN 'buffer'
        WHEN EXISTS (SELECT 1 FROM areas a WHERE a.tipo IN ('flona', 'buffer')) THEN 'fora'
        ELSE NULL
      END,
      dist_comunidade_m = (
        SELECT MIN(ST_Distance(a.geom::geography, e.geom_centro::geography))
        FROM areas a WHERE a.tipo = 'comunidade'
      )
    WHERE e.id IN :ids
    """
).bindparams(bindparam("ids", expanding=True))

_SQL_LOCAL = text(
    """
    UPDATE eventos e SET
      municipio = (
        SELECT a.nome FROM areas a
        WHERE a.tipo = 'municipio' AND ST_Intersects(a.geom, e.geom_centro)
        LIMIT 1
      ),
      cidade_proxima = c.nome,
      dist_cidade_m = c.dist
    FROM eventos e2
    LEFT JOIN LATERAL (
      SELECT a.nome, ST_Distance(a.geom::geography, e2.geom_centro::geography) AS dist
      FROM areas a WHERE a.tipo = 'cidade'
      ORDER BY a.geom <-> e2.geom_centro
      LIMIT 1
    ) c ON true
    WHERE e.id = e2.id AND e.id IN :ids
    """
).bindparams(bindparam("ids", expanding=True))

_SQL_DENTRO = text(
    "UPDATE eventos SET dentro_flona = COALESCE(zona = 'flona', false) WHERE id IN :ids"
).bindparams(bindparam("ids", expanding=True))

_SQL_INATIVAR = text(
    """
    UPDATE eventos SET status = 'inativo', atualizado_em = now()
    WHERE status IN ('preliminar', 'confirmado') AND ultima_deteccao < :limite
    RETURNING id
    """
)


@dataclass
class Mudanca:
    """Mudança de um evento numa rodada; vira alerta em app.notificacoes.gerador."""

    evento_id: int
    tipo: str  # novo, confirmado, entrou_flona
    status: str
    zona: str | None


@dataclass
class Resumo:
    deteccoes: int = 0
    eventos_novos: int = 0
    eventos_atualizados: int = 0
    inativados: int = 0
    alertas: int = 0
    mudancas: list[Mudanca] = field(default_factory=list)


def _ponto(id_: int, linha: Any) -> Ponto:
    return Ponto(
        id=id_,
        fonte=linha.fonte,
        observado_em=linha.observado_em,
        lat=linha.lat,
        lon=linha.lon,
        pixel_m=linha.pixel_m,
        satelite=linha.satelite,
    )


def _envelope_wkt(oeste: float, sul: float, leste: float, norte: float) -> str:
    o, s, e, n = oeste, sul, leste, norte
    return f"SRID=4326;POLYGON(({o} {s},{e} {s},{e} {n},{o} {n},{o} {s}))"


def processar_lote(
    sessao: Session, lote: int = LOTE_PADRAO, agora: datetime | None = None
) -> Resumo:
    agora = agora or datetime.now(UTC)
    resumo = Resumo()

    pendentes = [_ponto(r.id, r) for r in sessao.execute(_SQL_PENDENTES, {"lote": lote})]
    if pendentes:
        tmin = min(p.observado_em for p in pendentes) - JANELA
        tmax = max(p.observado_em for p in pendentes) + JANELA
        por_id: dict[int, EventoMem] = {}
        for r in sessao.execute(_SQL_EVENTOS_CANDIDATOS, {"tmin": tmin, "tmax": tmax}):
            ev = por_id.setdefault(r.id, EventoMem(id=r.id, status=r.status))
            ev.pontos.append(_ponto(r.det_id, r))
        eventos = agrupar(list(por_id.values()), pendentes, agora)
        resumo.deteccoes = len(pendentes)
        ids_pendentes = {p.id for p in pendentes}

        tocados: list[int] = []
        antes: dict[int, tuple[str | None, str | None]] = {}
        for ev in eventos:
            if not ev.alterado:
                continue
            lat, lon = ev.centro()
            _, confianca = classificar(ev.pontos)
            valores = {
                "status": ev.status,
                "confianca": confianca,
                "primeira": ev.primeira,
                "ultima": ev.ultima,
                "centro": f"SRID=4326;POINT({lon} {lat})",
                "envelope": _envelope_wkt(*ev.envelope()),
                "n": len(ev.pontos),
                "fontes": json.dumps(ev.fontes),
            }
            if ev.id is None:
                ev.id = sessao.execute(
                    text(
                        """
                        INSERT INTO eventos (status, confianca, primeira_deteccao, ultima_deteccao,
                          geom_centro, geom_envelope, n_deteccoes, fontes)
                        VALUES (:status, :confianca, :primeira, :ultima, ST_GeomFromEWKT(:centro),
                          ST_GeomFromEWKT(:envelope), :n, CAST(:fontes AS jsonb))
                        RETURNING id
                        """
                    ),
                    valores,
                ).scalar_one()
                resumo.eventos_novos += 1
                antes[ev.id] = (None, None)
            else:
                antes[ev.id] = (
                    ev.status_anterior,
                    sessao.execute(
                        text("SELECT zona FROM eventos WHERE id = :id"), {"id": ev.id}
                    ).scalar(),
                )
                sessao.execute(
                    text(
                        """
                        UPDATE eventos SET status = :status, confianca = :confianca,
                          primeira_deteccao = :primeira, ultima_deteccao = :ultima,
                          geom_centro = ST_GeomFromEWKT(:centro),
                          geom_envelope = ST_GeomFromEWKT(:envelope),
                          n_deteccoes = :n, fontes = CAST(:fontes AS jsonb), atualizado_em = now()
                        WHERE id = :id
                        """
                    ),
                    {**valores, "id": ev.id},
                )
                resumo.eventos_atualizados += 1
            tocados.append(ev.id)
            ids_novos = [p.id for p in ev.pontos if p.id in ids_pendentes]
            if ids_novos:
                sessao.execute(
                    text("UPDATE deteccoes SET evento_id = :ev WHERE id IN :ids").bindparams(
                        bindparam("ids", expanding=True)
                    ),
                    {"ev": ev.id, "ids": ids_novos},
                )

        if tocados:
            sessao.execute(_SQL_ZONA, {"ids": tocados})
            sessao.execute(_SQL_LOCAL, {"ids": tocados})
            sessao.execute(_SQL_DENTRO, {"ids": tocados})
            for eid, status, zona in sessao.execute(
                text("SELECT id, status, zona FROM eventos WHERE id IN :ids").bindparams(
                    bindparam("ids", expanding=True)
                ),
                {"ids": tocados},
            ):
                status_antes, zona_antes = antes[eid]
                if status == "inativo":
                    continue
                if status_antes is None:
                    resumo.mudancas.append(Mudanca(eid, "novo", status, zona))
                    continue
                if status == "confirmado" and status_antes == "preliminar":
                    resumo.mudancas.append(Mudanca(eid, "confirmado", status, zona))
                if zona == "flona" and zona_antes != "flona":
                    resumo.mudancas.append(Mudanca(eid, "entrou_flona", status, zona))

    resumo.inativados = len(
        sessao.execute(_SQL_INATIVAR, {"limite": agora - INATIVO_APOS}).fetchall()
    )
    if resumo.mudancas:
        # Na mesma transação: nenhum alerta se perde entre a fusão e o disparador.
        from app.notificacoes.gerador import de_mudancas

        resumo.alertas = de_mudancas(sessao, resumo.mudancas, agora)
    sessao.commit()
    return resumo


def processar_tudo(sessao: Session, lote: int = LOTE_PADRAO) -> Resumo:
    """Repete até não sobrar detecção sem evento. Útil depois de um backfill."""
    total = Resumo()
    while True:
        r = processar_lote(sessao, lote)
        total.deteccoes += r.deteccoes
        total.eventos_novos += r.eventos_novos
        total.eventos_atualizados += r.eventos_atualizados
        total.inativados += r.inativados
        total.alertas += r.alertas
        total.mudancas.extend(r.mudancas)
        if r.deteccoes < lote:
            return total
