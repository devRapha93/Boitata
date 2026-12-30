"""Sensores PurpleAir: leitura pela API v1, controle de qualidade e correção da EPA.

O PurpleAir mede PM2.5 com dois contadores de partículas a laser (canais A e B). Sem
correção, ele superestima o PM2.5 em ar úmido; a EPA dos EUA publicou uma correção
nacional, estendida para fumaça densa de queimadas, que usa o valor CF=1 e a umidade
medida pelo próprio sensor. É a correção que o mapa de fumaça da EPA (AirNow Fire and
Smoke Map) aplica.

Documentação da API: https://api.purpleair.com (chave de leitura gratuita em
https://develop.purpleair.com).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

URL = "https://api.purpleair.com/v1"
CAMPOS_DESCOBERTA = ("name", "latitude", "longitude", "last_seen", "location_type")
CAMPOS_LEITURA = ("pm2.5_cf_1_a", "pm2.5_cf_1_b", "humidity", "last_seen")

# Controle de qualidade da EPA: descarta quando os canais A e B discordam ao mesmo tempo
# por mais de 5 µg/m³ e por mais de 70% da média deles.
QC_DIF_ABS = 5.0
QC_DIF_REL = 0.7


def correcao_epa(pa: float, umidade: float | None) -> float:
    """PM2.5 corrigido (µg/m³) a partir do CF=1 médio dos canais (`pa`) e da umidade (%).

    Correção nacional dos EUA (Barkjohn et al., 2021) com a extensão para fumaça densa
    (EPA, 2023): troca suavemente de fórmula conforme a concentração sobe.
    """
    pa = max(pa, 0.0)
    rh = 50.0 if umidade is None else min(max(umidade, 0.0), 100.0)
    if pa < 30:
        v = 0.524 * pa - 0.0862 * rh + 5.75
    elif pa < 50:
        w = pa / 20 - 3 / 2
        v = (0.786 * w + 0.524 * (1 - w)) * pa - 0.0862 * rh + 5.75
    elif pa < 210:
        v = 0.786 * pa - 0.0862 * rh + 5.75
    elif pa < 260:
        w = pa / 50 - 21 / 5
        v = (
            (0.69 * w + 0.786 * (1 - w)) * pa
            - 0.0862 * rh * (1 - w)
            + 2.966 * w
            + 5.75 * (1 - w)
            + 8.84e-4 * pa**2 * w
        )
    else:
        v = 2.966 + 0.69 * pa + 8.84e-4 * pa**2
    return round(max(v, 0.0), 1)


def qc_canais(a: float | None, b: float | None) -> tuple[float | None, str | None]:
    """(média dos canais válida, motivo da rejeição). Um canal sozinho não é aceito."""
    if a is None or b is None:
        return None, "canal sem dado"
    media = (a + b) / 2
    dif = abs(a - b)
    if dif > QC_DIF_ABS and media > 0 and dif / media > QC_DIF_REL:
        return None, f"canais discordam (A={a:g}, B={b:g})"
    return media, None


@dataclass(frozen=True, slots=True)
class SensorPA:
    indice: int
    nome: str
    lat: float
    lon: float
    visto_em: datetime | None


@dataclass(frozen=True, slots=True)
class LeituraPA:
    indice: int
    momento: datetime
    canal_a: float | None
    canal_b: float | None
    umidade: float | None

    @property
    def pm25(self) -> float | None:
        """PM2.5 corrigido, ou None se a leitura não passou no controle de qualidade."""
        media, _ = qc_canais(self.canal_a, self.canal_b)
        return None if media is None else correcao_epa(media, self.umidade)

    @property
    def motivo_rejeicao(self) -> str | None:
        return qc_canais(self.canal_a, self.canal_b)[1]


def _linhas(dados: dict[str, Any]) -> list[dict[str, Any]]:
    """A API devolve {"fields": [...], "data": [[...], ...]}; vira uma lista de dicionários."""
    campos = dados.get("fields") or []
    return [dict(zip(campos, linha, strict=False)) for linha in dados.get("data") or []]


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) else None


def _quando(v: Any) -> datetime | None:
    return datetime.fromtimestamp(v, UTC) if isinstance(v, int | float) else None


class ClientePurpleAir:
    def __init__(self, chave: str, cliente: httpx.Client | None = None) -> None:
        self.chave = chave
        self.cliente = cliente or httpx.Client(timeout=30)

    def _get(self, params: dict[str, Any]) -> dict[str, Any]:
        r = self.cliente.get(f"{URL}/sensors", params=params, headers={"X-API-Key": self.chave})
        if r.status_code in (401, 403):
            raise PermissionError("chave da PurpleAir recusada (confira PURPLEAIR_CHAVE)")
        if r.status_code == 402:
            raise RuntimeError("PurpleAir: pontos de consulta esgotados")
        r.raise_for_status()
        return r.json()

    def descobrir(self, oeste: float, sul: float, leste: float, norte: float) -> list[SensorPA]:
        """Sensores externos ativos nos últimos 7 dias dentro do retângulo."""
        dados = self._get(
            {
                "fields": ",".join(CAMPOS_DESCOBERTA),
                "location_type": 0,  # só externos
                "max_age": 7 * 86400,
                "nwlng": oeste,
                "nwlat": norte,
                "selng": leste,
                "selat": sul,
            }
        )
        saida = []
        for d in _linhas(dados):
            lat, lon = _num(d.get("latitude")), _num(d.get("longitude"))
            if lat is None or lon is None or not isinstance(d.get("sensor_index"), int):
                continue
            saida.append(
                SensorPA(
                    indice=d["sensor_index"],
                    nome=str(d.get("name") or f"PurpleAir {d['sensor_index']}")[:120],
                    lat=lat,
                    lon=lon,
                    visto_em=_quando(d.get("last_seen")),
                )
            )
        return saida

    def ler(self, indices: list[int]) -> list[LeituraPA]:
        if not indices:
            return []
        dados = self._get(
            {"fields": ",".join(CAMPOS_LEITURA), "show_only": ",".join(map(str, indices))}
        )
        saida = []
        for d in _linhas(dados):
            momento = _quando(d.get("last_seen"))
            if momento is None or not isinstance(d.get("sensor_index"), int):
                continue
            saida.append(
                LeituraPA(
                    indice=d["sensor_index"],
                    momento=momento,
                    canal_a=_num(d.get("pm2.5_cf_1_a")),
                    canal_b=_num(d.get("pm2.5_cf_1_b")),
                    umidade=_num(d.get("humidity")),
                )
            )
        return saida
