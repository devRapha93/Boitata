"""Regras da fusão, sem banco: agrupar detecções em eventos e calcular a confiança.

Um evento é o fogo que o sistema acredita existir. Detecções entram no mesmo evento
quando caem perto de algum ponto dele (distância) e dentro da janela de tempo dele.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

RAIO_BASE_M = 2000.0
JANELA = timedelta(hours=6)
INATIVO_APOS = timedelta(hours=24)
CELULA_GRAUS = 0.05  # ~5,5 km: maior que qualquer raio de busca

# Status que só uma pessoa define (fases 2 e 4). A fusão não os sobrescreve.
STATUS_MANUAIS = {"descartado", "em_combate", "extinto"}


@dataclass(frozen=True, slots=True)
class Ponto:
    id: int
    fonte: str
    observado_em: datetime
    lat: float
    lon: float
    pixel_m: float | None = None
    satelite: str | None = None

    @property
    def familia(self) -> str:
        """De qual sistema de observação o ponto veio, para contar fontes independentes.

        O INPE repassa focos de vários satélites, inclusive do próprio GOES-19:
        nesse caso ele não confirma um foco que o nosso coletor do GOES já viu.
        """
        if self.fonte == "goes19":
            return "geoestacionario"
        if self.fonte == "inpe":
            sat = (self.satelite or "").upper()
            return "geoestacionario" if sat.startswith(("GOES", "MSG")) else "polar"
        return "polar"  # VIIRS e MODIS


@dataclass
class EventoMem:
    id: int | None = None
    status: str = "preliminar"
    pontos: list[Ponto] = field(default_factory=list)
    status_anterior: str | None = None
    alterado: bool = False

    @property
    def primeira(self) -> datetime:
        return min(p.observado_em for p in self.pontos)

    @property
    def ultima(self) -> datetime:
        return max(p.observado_em for p in self.pontos)

    def aceita_no_tempo(self, t: datetime, janela: timedelta = JANELA) -> bool:
        return self.primeira - janela <= t <= self.ultima + janela

    def centro(self) -> tuple[float, float]:
        """Média ponderada por 1/pixel²: um ponto VIIRS (375 m) pesa mais que um GOES (2 km)."""
        pesos = [1.0 / (p.pixel_m or 1000.0) ** 2 for p in self.pontos]
        total = sum(pesos)
        lat = sum(p.lat * w for p, w in zip(self.pontos, pesos, strict=True)) / total
        lon = sum(p.lon * w for p, w in zip(self.pontos, pesos, strict=True)) / total
        return lat, lon

    def envelope(self) -> tuple[float, float, float, float]:
        """Caixa (oeste, sul, leste, norte) que cobre os pixels, não só os centros."""
        margem = max((p.pixel_m or 1000.0) for p in self.pontos) / 2
        dlat = margem / 111_320
        lat_media = sum(p.lat for p in self.pontos) / len(self.pontos)
        dlon = margem / (111_320 * max(math.cos(math.radians(lat_media)), 0.01))
        return (
            min(p.lon for p in self.pontos) - dlon,
            min(p.lat for p in self.pontos) - dlat,
            max(p.lon for p in self.pontos) + dlon,
            max(p.lat for p in self.pontos) + dlat,
        )

    @property
    def fontes(self) -> list[str]:
        return sorted({p.fonte for p in self.pontos})


def distancia_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distância em metros (haversine)."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def classificar(pontos: list[Ponto]) -> tuple[str, int]:
    """Devolve (status, confiança 0–100) a partir das detecções do evento.

    - só geoestacionário, uma imagem     → preliminar, 30
    - só geoestacionário, 2+ imagens     → preliminar, 55
    - algum satélite polar (VIIRS/MODIS) → confirmado, 75
    - polar + geoestacionário            → confirmado, 90
    - 2+ passagens polares distintas     → +5 (até 95)
    """
    familias = {p.familia for p in pontos}
    if "polar" in familias:
        confianca = 90 if "geoestacionario" in familias else 75
        passagens = {(p.fonte, p.observado_em) for p in pontos if p.familia == "polar"}
        if len(passagens) >= 2:
            confianca = min(confianca + 5, 95)
        return "confirmado", confianca
    imagens = {p.observado_em for p in pontos}
    return "preliminar", 55 if len(imagens) >= 2 else 30


def _celula(lat: float, lon: float) -> tuple[int, int]:
    return math.floor(lat / CELULA_GRAUS), math.floor(lon / CELULA_GRAUS)


def agrupar(
    eventos: list[EventoMem],
    novos: list[Ponto],
    agora: datetime,
    raio_base_m: float = RAIO_BASE_M,
    janela: timedelta = JANELA,
) -> list[EventoMem]:
    """Encaixa cada ponto novo no evento compatível mais próximo, ou cria um evento.

    Altera `eventos` no lugar e devolve a lista completa (antigos + criados).
    Os pontos são processados em ordem de tempo, o que também serve para o backfill.
    """
    indice: dict[tuple[int, int], set[int]] = defaultdict(set)

    def indexar(i: int, p: Ponto) -> None:
        indice[_celula(p.lat, p.lon)].add(i)

    for i, ev in enumerate(eventos):
        ev.status_anterior = ev.status
        for p in ev.pontos:
            indexar(i, p)

    for ponto in sorted(novos, key=lambda p: p.observado_em):
        limite = raio_base_m + (ponto.pixel_m or 1000.0) / 2
        ci, cj = _celula(ponto.lat, ponto.lon)
        candidatos = {
            i for di in (-1, 0, 1) for dj in (-1, 0, 1) for i in indice[(ci + di, cj + dj)]
        }

        melhor: tuple[float, int] | None = None
        for i in candidatos:
            ev = eventos[i]
            if not ev.aceita_no_tempo(ponto.observado_em, janela):
                continue
            d = min(distancia_m(ponto.lat, ponto.lon, q.lat, q.lon) for q in ev.pontos)
            if d <= limite and (melhor is None or d < melhor[0]):
                melhor = (d, i)

        if melhor is None:
            eventos.append(EventoMem(pontos=[ponto], alterado=True))
            indexar(len(eventos) - 1, ponto)
        else:
            ev = eventos[melhor[1]]
            ev.pontos.append(ponto)
            ev.alterado = True
            indexar(melhor[1], ponto)

    for ev in eventos:
        if ev.alterado and ev.status not in STATUS_MANUAIS:
            ev.status, _ = classificar(ev.pontos)
            if agora - ev.ultima > INATIVO_APOS:
                ev.status = "inativo"
    return eventos
