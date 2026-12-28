"""Estimativa simples de fumaça indo em direção às cidades.

Para cada evento ativo, usa o vento no local do fogo: se a cidade está na direção para
onde o vento sopra (dentro de um cone) e a uma distância alcançável, a fumaça pode chegar.
O tempo estimado é distância ÷ velocidade do vento.

É uma aproximação de primeira ordem: linha reta e vento constante, sem relevo, sem
altura da pluma e sem dispersão. Serve para priorizar a atenção; a previsão de
concentração (PM2.5) virá do modelo CAMS na Fase 2B.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.clima.vento import PontoVento, destino, mais_proximo
from app.fusion.regras import distancia_m

CONE_GRAUS = 30.0  # meia-abertura do cone em torno do rumo do vento
ALCANCE_MAX_KM = 250.0
VENTO_MIN_KMH = 3.0  # abaixo disso, a direção do vento é instável demais
HORAS_MAX = 24.0


@dataclass(frozen=True, slots=True)
class Cidade:
    nome: str
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class FocoAtivo:
    evento_id: int
    lat: float
    lon: float
    status: str
    municipio: str | None = None


@dataclass(frozen=True, slots=True)
class Rota:
    evento_id: int
    status: str
    municipio_origem: str | None
    distancia_km: float
    horas_estimadas: float
    vento_kmh: float
    desvio_graus: float


def rumo_graus(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Rumo inicial de 1 para 2, em graus a partir do norte (0–360)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def diferenca_angular(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def rotas_para_cidade(
    cidade: Cidade,
    focos: list[FocoAtivo],
    ventos: list[PontoVento],
    cone_graus: float = CONE_GRAUS,
    alcance_km: float = ALCANCE_MAX_KM,
) -> list[Rota]:
    """Focos cuja fumaça, com o vento atual, segue na direção da cidade. Mais próximos primeiro."""
    rotas: list[Rota] = []
    for f in focos:
        v = mais_proximo(ventos, f.lat, f.lon)
        if v is None or v.atual.velocidade_kmh < VENTO_MIN_KMH:
            continue
        dist_km = distancia_m(f.lat, f.lon, cidade.lat, cidade.lon) / 1000
        if dist_km > alcance_km or dist_km < 1:
            continue
        rumo_cidade = rumo_graus(f.lat, f.lon, cidade.lat, cidade.lon)
        desvio = diferenca_angular(destino(v.atual.direcao_graus), rumo_cidade)
        if desvio > cone_graus:
            continue
        horas = dist_km / v.atual.velocidade_kmh
        if horas > HORAS_MAX:
            continue
        rotas.append(
            Rota(
                evento_id=f.evento_id,
                status=f.status,
                municipio_origem=f.municipio,
                distancia_km=round(dist_km, 1),
                horas_estimadas=round(horas, 1),
                vento_kmh=v.atual.velocidade_kmh,
                desvio_graus=round(desvio, 1),
            )
        )
    return sorted(rotas, key=lambda r: r.horas_estimadas)
