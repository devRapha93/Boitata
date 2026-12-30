"""Gravação das leituras dos sensores e médias por hora de cada cidade."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.clima.fumaca import Cidade
from app.db.models import MedicaoAr, Sensor
from app.db.repositorio import abrir_execucao, fechar_execucao, registrar_falha
from app.fusion.regras import distancia_m
from app.sensores.purpleair import ClientePurpleAir, LeituraPA, SensorPA

log = logging.getLogger(__name__)

HORAS_MINIMAS_24H = 18  # 75% das horas, como pede o guia técnico do MMA
MEDICAO_RECENTE = timedelta(hours=2)  # mais velha que isso não vale como "agora"
GUARDAR_DIAS = 15


@dataclass
class MedicaoCidade:
    """PM2.5 medido numa cidade, hora a hora (média dos sensores dela)."""

    cidade: str
    horas: dict[datetime, float] = field(default_factory=dict)
    sensores: list[str] = field(default_factory=list)
    hora_atual: datetime | None = None
    pm25_hora: float | None = None
    media24: float | None = None
    horas_validas_24h: int = 0


def cidade_do_sensor(
    lat: float, lon: float, cidades: list[Cidade], raio_km: float
) -> tuple[str | None, float | None]:
    melhor: tuple[str | None, float | None] = (None, None)
    for c in cidades:
        d = distancia_m(lat, lon, c.lat, c.lon) / 1000
        if d <= raio_km and (melhor[1] is None or d < melhor[1]):
            melhor = (c.nome, round(d, 1))
    return melhor


def sincronizar(
    sessao: Session,
    fonte: str,
    encontrados: list[SensorPA],
    cidades: list[Cidade],
    raio_km: float,
) -> int:
    """Grava os sensores achados na região e desativa os que sumiram. Devolve quantos ativos."""
    ids = []
    for s in encontrados:
        cidade, dist = cidade_do_sensor(s.lat, s.lon, cidades, raio_km)
        stmt = insert(Sensor).values(
            fonte=fonte,
            id_externo=str(s.indice),
            nome=s.nome,
            lat=s.lat,
            lon=s.lon,
            cidade=cidade,
            dist_cidade_km=dist,
            ativo=True,
            visto_em=s.visto_em,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["fonte", "id_externo"],
            set_={
                "nome": stmt.excluded.nome,
                "lat": stmt.excluded.lat,
                "lon": stmt.excluded.lon,
                "cidade": stmt.excluded.cidade,
                "dist_cidade_km": stmt.excluded.dist_cidade_km,
                "ativo": True,
                "visto_em": stmt.excluded.visto_em,
            },
        )
        sessao.execute(stmt)
        ids.append(str(s.indice))
    sessao.execute(
        update(Sensor)
        .where(Sensor.fonte == fonte, Sensor.id_externo.not_in(ids or [""]))
        .values(ativo=False)
    )
    sessao.commit()
    return len(ids)


def gravar(sessao: Session, fonte: str, leituras: list[LeituraPA]) -> tuple[int, int]:
    """Grava as leituras novas. Devolve (novas, válidas entre as novas)."""
    mapa = dict(
        sessao.execute(select(Sensor.id_externo, Sensor.id).where(Sensor.fonte == fonte)).all()
    )
    novas = validas = 0
    for leitura in leituras:
        sensor_id = mapa.get(str(leitura.indice))
        if sensor_id is None:
            continue
        pm25 = leitura.pm25
        r = sessao.execute(
            insert(MedicaoAr)
            .values(
                sensor_id=sensor_id,
                momento=leitura.momento,
                pm25=pm25,
                canal_a=leitura.canal_a,
                canal_b=leitura.canal_b,
                umidade=leitura.umidade,
                motivo_rejeicao=leitura.motivo_rejeicao,
            )
            .on_conflict_do_nothing(index_elements=["sensor_id", "momento"])
            .returning(MedicaoAr.id)
        ).first()
        if r is not None:
            novas += 1
            validas += pm25 is not None
        sessao.execute(
            update(Sensor).where(Sensor.id == sensor_id).values(visto_em=leitura.momento)
        )
    sessao.commit()
    return novas, validas


_SQL_HORARIAS = text(
    """
    WITH por_sensor AS (
        SELECT s.cidade, s.nome, date_trunc('hour', m.momento) AS hora, avg(m.pm25) AS pm25
        FROM medicoes_ar m JOIN sensores s ON s.id = m.sensor_id
        WHERE m.momento >= :desde AND m.pm25 IS NOT NULL AND s.cidade IS NOT NULL AND s.ativo
        GROUP BY s.cidade, s.nome, date_trunc('hour', m.momento)
    )
    SELECT cidade, hora, avg(pm25) AS pm25, array_agg(DISTINCT nome) AS sensores
    FROM por_sensor GROUP BY cidade, hora ORDER BY cidade, hora
    """
)


def medicoes_por_cidade(sessao: Session, agora: datetime) -> dict[str, MedicaoCidade]:
    """Médias horárias das últimas 30 h por cidade, com o valor de agora e a média de 24 h."""
    saida: dict[str, MedicaoCidade] = {}
    for r in sessao.execute(_SQL_HORARIAS, {"desde": agora - timedelta(hours=30)}):
        m = saida.setdefault(r.cidade, MedicaoCidade(cidade=r.cidade))
        m.horas[r.hora.astimezone(UTC)] = round(float(r.pm25), 1)
        for n in r.sensores:
            if n not in m.sensores:
                m.sensores.append(n)
    base = agora.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    for m in saida.values():
        recentes = [h for h in m.horas if h > agora - MEDICAO_RECENTE]
        if recentes:
            m.hora_atual = max(recentes)
            m.pm25_hora = m.horas[m.hora_atual]
        janela = [v for h, v in m.horas.items() if base - timedelta(hours=24) < h <= base]
        m.horas_validas_24h = len(janela)
        if len(janela) >= HORAS_MINIMAS_24H:
            m.media24 = round(sum(janela) / len(janela), 1)
        m.sensores.sort()
    return saida


def sensores_geojson(sessao: Session, agora: datetime) -> dict[str, Any]:
    """Sensores ativos com o último PM2.5 válido das últimas 2 h, para o mapa."""
    linhas = sessao.execute(
        text(
            """
            SELECT s.id, s.fonte, s.id_externo, s.nome, s.lat, s.lon, s.cidade, u.pm25, u.momento
            FROM sensores s
            LEFT JOIN LATERAL (
                SELECT pm25, momento FROM medicoes_ar m
                WHERE m.sensor_id = s.id AND m.pm25 IS NOT NULL AND m.momento >= :desde
                ORDER BY m.momento DESC LIMIT 1
            ) u ON true
            WHERE s.ativo ORDER BY s.nome
            """
        ),
        {"desde": agora - MEDICAO_RECENTE},
    ).all()
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [r.lon, r.lat]},
                "properties": {
                    "id": r.id,
                    "fonte": r.fonte,
                    "id_externo": r.id_externo,
                    "nome": r.nome,
                    "cidade": r.cidade,
                    "pm25": r.pm25,
                    "momento": r.momento.isoformat() if r.momento else None,
                },
            }
            for r in linhas
        ],
    }


def limpar(sessao: Session, agora: datetime) -> int:
    r = cast(
        CursorResult[Any],
        sessao.execute(
            delete(MedicaoAr).where(MedicaoAr.momento < agora - timedelta(days=GUARDAR_DIAS))
        ),
    )
    sessao.commit()
    return r.rowcount


class ColetorPurpleAir:
    """Descobre os sensores da região uma vez por dia e lê os ativos a cada rodada."""

    fonte = "purpleair"
    DESCOBRIR_A_CADA = timedelta(hours=24)

    def __init__(
        self,
        cliente: ClientePurpleAir,
        bbox: tuple[float, float, float, float],
        raio_cidade_km: float,
    ) -> None:
        self.cliente = cliente
        self.bbox = bbox
        self.raio_cidade_km = raio_cidade_km
        self._ultima_descoberta: datetime | None = None

    def executar(
        self, sessao: Session, cidades: list[Cidade], agora: datetime | None = None
    ) -> None:
        agora = agora or datetime.now(UTC)
        execucao = abrir_execucao(sessao, self.fonte, agora)
        try:
            if (
                self._ultima_descoberta is None
                or agora - self._ultima_descoberta >= self.DESCOBRIR_A_CADA
            ):
                achados = self.cliente.descobrir(*self.bbox)
                ativos = sincronizar(sessao, self.fonte, achados, cidades, self.raio_cidade_km)
                self._ultima_descoberta = agora
                log.info("sensores PurpleAir na região", extra={"dados": {"ativos": ativos}})
            indices = [
                int(i)
                for i in sessao.execute(
                    select(Sensor.id_externo).where(Sensor.fonte == self.fonte, Sensor.ativo)
                ).scalars()
            ]
            leituras = self.cliente.ler(indices)
            novas, _ = gravar(sessao, self.fonte, leituras)
            fechar_execucao(
                sessao, execucao, recebidos=len(leituras), novos=novas, cobertura_nuvem_pct=None
            )
        except Exception as exc:
            sessao.rollback()
            registrar_falha(sessao, execucao, f"{type(exc).__name__}: {exc}")
            log.warning("PurpleAir falhou: %s", exc)
            raise
