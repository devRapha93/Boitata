"""Previsão da qualidade do ar por cidade: PM2.5 do CAMS e o IQAr da Resolução Conama 506/2024.

Fonte: API de qualidade do ar do Open-Meteo, que entrega a previsão global do CAMS
(Copernicus) numa grade de 0,4° (~45 km), gratuita para uso não comercial, com atribuição
ao CAMS e ao Open-Meteo.

O IQAr de PM2.5 é definido sobre a média de 24 horas. Para cada horizonte mostramos:
- o valor previsto naquela hora (como o ar estará naquele momento);
- a média das 24 h que terminam ali, que define a categoria oficial do IQAr.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

URL_QUALIDADE_AR = "https://air-quality-api.open-meteo.com/v1/air-quality"
HORIZONTES_H = (0, 3, 6, 12, 24)

# Faixas do IQAr para MP2,5 (média de 24 h), conforme a orientação técnica do MMA (jan/2025)
# que aplica a Resolução Conama 506/2024. A norma lista "0–15, >15–50, >50–75, >75–125,
# >125–300"; como a concentração é arredondada para inteiro antes do cálculo, cada faixa
# começa no inteiro seguinte ao limite anterior.
# (código, nome, conc. inicial, conc. final, índice inicial, índice final)
FAIXAS_PM25 = (
    ("boa", "Boa", 0, 15, 0, 40),
    ("moderada", "Moderada", 16, 50, 41, 80),
    ("ruim", "Ruim", 51, 75, 81, 120),
    ("muito_ruim", "Muito ruim", 76, 125, 121, 200),
    ("pessima", "Péssima", 126, 300, 201, 400),
)


@dataclass(frozen=True, slots=True)
class Iqar:
    indice: int
    categoria: str  # boa, moderada, ruim, muito_ruim, pessima
    nome: str


def iqar_pm25(concentracao: float) -> Iqar:
    """IQAr de PM2.5 pela interpolação linear dentro da faixa (Equação 1 da orientação do MMA).

    A concentração é arredondada para inteiro antes (meio para o par, como pede a norma).
    """
    c = round(max(concentracao, 0.0))  # round() do Python já arredonda .5 para o par
    for cod, nome, c_ini, c_fin, i_ini, i_fin in FAIXAS_PM25:
        if c <= c_fin:
            indice = i_ini + (i_fin - i_ini) / (c_fin - c_ini) * (c - c_ini)
            return Iqar(round(indice), cod, nome)
    return Iqar(400, "pessima", "Péssima")  # acima da escala


@dataclass(frozen=True, slots=True)
class Serie:
    """PM2.5 hora a hora (UTC) num ponto."""

    horas: list[datetime]
    pm25: list[float | None]
    pm10: list[float | None]


@dataclass(frozen=True, slots=True)
class Previsao:
    horizonte_h: int
    hora: datetime
    pm25: float | None
    media24_pm25: float | None
    iqar: Iqar | None
    # De onde vem o valor da hora: "medicao" (sensor), "modelo_ajustado" (CAMS corrigido
    # por sensor) ou "modelo" (CAMS puro).
    base: str = "modelo"


def parse_resposta(dados: Any, n_pontos: int) -> list[Serie]:
    itens = dados if isinstance(dados, list) else [dados]
    if len(itens) != n_pontos:
        raise ValueError(f"Open-Meteo devolveu {len(itens)} pontos, esperados {n_pontos}")
    series = []
    for item in itens:
        if item.get("error"):
            raise RuntimeError(f"Open-Meteo: {item.get('reason')}")
        h = item["hourly"]
        horas = [datetime.fromisoformat(t).replace(tzinfo=UTC) for t in h["time"]]
        series.append(Serie(horas, list(h.get("pm2_5", [])), list(h.get("pm10", []))))
    return series


def media_24h(serie: Serie, fim: datetime) -> float | None:
    """Média do PM2.5 nas 24 h que terminam em `fim` (inclusive). Exige ao menos 18 horas."""
    inicio = fim - timedelta(hours=24)
    valores = [
        v
        for t, v in zip(serie.horas, serie.pm25, strict=True)
        if inicio < t <= fim and v is not None
    ]
    return round(sum(valores) / len(valores), 1) if len(valores) >= 18 else None


def prever(
    serie: Serie,
    agora: datetime,
    horizontes: tuple[int, ...] = HORIZONTES_H,
    *,
    medidas: frozenset[datetime] = frozenset(),
    ajustado: bool = False,
) -> list[Previsao]:
    """Valor da hora e média de 24 h em cada horizonte.

    `medidas` são as horas da série que vieram de sensor; `ajustado` diz se o resto da série
    é o CAMS corrigido por sensor.
    """
    base = agora.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    por_hora = dict(zip(serie.horas, serie.pm25, strict=True))
    saida = []
    for h in horizontes:
        t = base + timedelta(hours=h)
        valor = por_hora.get(t)
        media = media_24h(serie, t)
        saida.append(
            Previsao(
                horizonte_h=h,
                hora=t,
                pm25=None if valor is None else round(valor, 1),
                media24_pm25=media,
                iqar=iqar_pm25(media) if media is not None else None,
                base="medicao" if t in medidas else ("modelo_ajustado" if ajustado else "modelo"),
            )
        )
    return saida


# --- Correção do modelo por sensores --------------------------------------------------------

TAU_AJUSTE_H = 12.0  # a correção perde ~63% da força a cada 12 h de previsão
TAU_PERSISTENCIA_H = 3.0  # o pico medido agora pesa nas primeiras horas e some em ~6-9 h
JANELA_AJUSTE_H = 12
PARES_MINIMOS = 3
FATOR_MIN, FATOR_MAX = 0.3, 8.0


def fator_medido(
    serie: Serie, medidas: dict[datetime, float], agora: datetime
) -> tuple[float, int] | None:
    """Mediana de medido/modelo nas últimas 12 h: quanto o CAMS erra agora neste lugar.

    Devolve (fator, número de horas comparadas), ou None se há menos de 3 horas.
    """
    modelo = dict(zip(serie.horas, serie.pm25, strict=True))
    razoes = sorted(
        m / c
        for h, m in medidas.items()
        if agora - timedelta(hours=JANELA_AJUSTE_H) < h <= agora
        and (c := modelo.get(h)) is not None
        and c >= 1.0
    )
    if len(razoes) < PARES_MINIMOS:
        return None
    meio = len(razoes) // 2
    mediana = razoes[meio] if len(razoes) % 2 else (razoes[meio - 1] + razoes[meio]) / 2
    return round(min(max(mediana, FATOR_MIN), FATOR_MAX), 2), len(razoes)


def combinar(
    serie: Serie,
    agora: datetime,
    medidas: dict[datetime, float] | None = None,
    fator: float = 1.0,
    medida_atual: tuple[datetime, float] | None = None,
) -> tuple[Serie, frozenset[datetime]]:
    """Série com medições no passado e o CAMS corrigido no resto.

    - hora com medição: o valor medido;
    - hora passada sem medição: CAMS x fator;
    - hora futura: CAMS x fator, com o fator voltando a 1 aos poucos (fumaça muda);
      nas primeiras horas pesa também a razão medido/modelo da hora atual, para um pico
      de fumaça que acabou de chegar não sumir da previsão de +3 h.
    `medida_atual` (hora, valor) cobre a hora corrente quando ela ainda não tem leitura.
    Devolve a série e o conjunto de horas que vieram de medição.
    """
    medidas = dict(medidas or {})
    base = agora.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    if medida_atual is not None and base not in medidas:
        medidas[base] = medida_atual[1]  # persistência da última leitura (até 2 h)
    modelo_agora = dict(zip(serie.horas, serie.pm25, strict=True)).get(base)
    fator_agora = fator
    if base in medidas and modelo_agora:
        fator_agora = min(max(medidas[base] / modelo_agora, FATOR_MIN), FATOR_MAX)
    valores: list[float | None] = []
    for t, v in zip(serie.horas, serie.pm25, strict=True):
        if t in medidas and t <= base:
            valores.append(medidas[t])
        elif v is None:
            valores.append(None)
        elif t <= base:
            valores.append(round(v * fator, 1))
        else:
            horas = (t - base).total_seconds() / 3600
            curto = fator + (fator_agora - fator) * math.exp(-horas / TAU_PERSISTENCIA_H)
            f = 1 + (curto - 1) * math.exp(-horas / TAU_AJUSTE_H)
            valores.append(round(v * f, 1))
    usadas = frozenset(t for t in serie.horas if t in medidas and t <= base)
    return Serie(serie.horas, valores, serie.pm10), usadas


def buscar(cliente: httpx.Client, pontos: list[tuple[float, float]]) -> list[Serie]:
    params = {
        "latitude": ",".join(str(lat) for lat, _ in pontos),
        "longitude": ",".join(str(lon) for _, lon in pontos),
        "hourly": "pm2_5,pm10",
        "past_days": "1",  # para a média de 24 h de "agora"
        "forecast_days": "3",  # cobre +24 h com folga
        "timezone": "GMT",
    }
    resp = cliente.get(URL_QUALIDADE_AR, params=params)
    resp.raise_for_status()
    return parse_resposta(resp.json(), len(pontos))


class CacheSeries:
    """Guarda as séries por cidade. O CAMS só atualiza duas vezes por dia."""

    def __init__(self, validade_s: int) -> None:
        self.validade_s = validade_s
        self._chave: tuple[tuple[float, float], ...] | None = None
        self._dados: list[Serie] | None = None
        self._quando = 0.0
        self._trava = threading.Lock()

    def obter(self, pontos: list[tuple[float, float]], carregar: Any) -> list[Serie]:
        chave = tuple(pontos)
        with self._trava:
            expirado = time.monotonic() - self._quando > self.validade_s
            if self._dados is None or expirado or chave != self._chave:
                self._dados = carregar(pontos)
                self._chave = chave
                self._quando = time.monotonic()
            return self._dados
