"""Vento a 10 m numa grade sobre a região, do Open-Meteo (gratuito, sem chave).

Uso não comercial gratuito, com atribuição obrigatória (CC BY 4.0): o mapa mostra
"Vento: Open-Meteo". Uma chamada traz todos os pontos da grade, com o vento atual e
a previsão hora a hora para as próximas horas. O resultado fica em cache para não
gastar a cota diária.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import BBox

URL_OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
PONTOS_CARDEAIS = ["N", "NE", "L", "SE", "S", "SO", "O", "NO"]


@dataclass(frozen=True, slots=True)
class Leitura:
    hora: str  # ISO, UTC
    velocidade_kmh: float
    direcao_graus: float  # de onde o vento VEM (convenção meteorológica)
    rajada_kmh: float | None = None


@dataclass(frozen=True, slots=True)
class PontoVento:
    lat: float
    lon: float
    atual: Leitura
    previsao: list[Leitura]


def grade(bbox: BBox, passo: float) -> list[tuple[float, float]]:
    """Pontos (lat, lon) espaçados de `passo` graus, cobrindo a caixa inteira."""
    lats = [round(bbox.sul + i * passo, 4) for i in range(int((bbox.norte - bbox.sul) / passo) + 1)]
    lons = [
        round(bbox.oeste + j * passo, 4) for j in range(int((bbox.leste - bbox.oeste) / passo) + 1)
    ]
    return [(lat, lon) for lat in lats for lon in lons]


def cardinal(direcao_graus: float) -> str:
    """Rosa dos ventos de 8 pontos, em português (L = leste, O = oeste)."""
    return PONTOS_CARDEAIS[round((direcao_graus % 360) / 45) % 8]


def destino(direcao_graus: float) -> float:
    """Para onde o vento sopra (e leva a fumaça): o oposto de onde ele vem."""
    return (direcao_graus + 180) % 360


def parse_resposta(dados: Any, pontos: list[tuple[float, float]]) -> list[PontoVento]:
    """Converte a resposta do Open-Meteo (um objeto por ponto) na nossa estrutura."""
    itens = dados if isinstance(dados, list) else [dados]
    if len(itens) != len(pontos):
        raise ValueError(f"Open-Meteo devolveu {len(itens)} pontos, esperados {len(pontos)}")
    saida: list[PontoVento] = []
    for (lat, lon), item in zip(pontos, itens, strict=True):
        if "error" in item and item.get("error"):
            raise RuntimeError(f"Open-Meteo: {item.get('reason')}")
        c = item["current"]
        atual = Leitura(
            hora=c["time"],
            velocidade_kmh=float(c["wind_speed_10m"]),
            direcao_graus=float(c["wind_direction_10m"]),
            rajada_kmh=_num(c.get("wind_gusts_10m")),
        )
        h = item.get("hourly", {})
        previsao = [
            Leitura(hora=t, velocidade_kmh=float(v), direcao_graus=float(d))
            for t, v, d in zip(
                h.get("time", []),
                h.get("wind_speed_10m", []),
                h.get("wind_direction_10m", []),
                strict=False,
            )
            if v is not None and d is not None
        ]
        # Usa a posição pedida, não a do modelo, para a grade ficar regular no mapa.
        saida.append(PontoVento(lat=lat, lon=lon, atual=atual, previsao=previsao))
    return saida


def _num(valor: Any) -> float | None:
    return None if valor is None else float(valor)


def buscar(
    cliente: httpx.Client, pontos: list[tuple[float, float]], horas_previsao: int = 12
) -> list[PontoVento]:
    params = {
        "latitude": ",".join(str(lat) for lat, _ in pontos),
        "longitude": ",".join(str(lon) for _, lon in pontos),
        "current": "wind_speed_10m,wind_direction_10m,wind_gusts_10m",
        "hourly": "wind_speed_10m,wind_direction_10m",
        "forecast_hours": str(horas_previsao),
        "wind_speed_unit": "kmh",
        "timezone": "GMT",
    }
    resp = cliente.get(URL_OPEN_METEO, params=params)
    resp.raise_for_status()
    return parse_resposta(resp.json(), pontos)


def mais_proximo(pontos: list[PontoVento], lat: float, lon: float) -> PontoVento | None:
    if not pontos:
        return None
    return min(
        pontos,
        key=lambda p: (p.lat - lat) ** 2 + ((p.lon - lon) * math.cos(math.radians(lat))) ** 2,
    )


class CacheVento:
    """Guarda a última grade por `validade_s` segundos. Seguro para várias threads."""

    def __init__(self, validade_s: int) -> None:
        self.validade_s = validade_s
        self._dados: list[PontoVento] | None = None
        self._quando = 0.0
        self._trava = threading.Lock()

    def obter(self, carregar: Any) -> tuple[list[PontoVento], float]:
        with self._trava:
            if self._dados is None or time.monotonic() - self._quando > self.validade_s:
                self._dados = carregar()
                self._quando = time.monotonic()
            return self._dados, time.monotonic() - self._quando
