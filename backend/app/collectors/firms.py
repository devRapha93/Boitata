"""NASA FIRMS: focos VIIRS (375 m) e MODIS (1 km) quase em tempo real.

API: /api/area/csv/{MAP_KEY}/{FONTE}/{oeste,sul,leste,norte}/{dias}
Chave gratuita em https://firms.modaps.eosdis.nasa.gov/api/map_key/
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import httpx

from app.collectors.base import Coletor, DeteccaoBruta, ResultadoColeta
from app.core.config import BBox, Settings

URL_BASE = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"

# Nome interno da fonte e tamanho nominal do pixel no nadir.
# As versões _SP (processamento padrão) cobrem o histórico e são usadas no backfill.
FONTES = {
    "VIIRS_SNPP_NRT": ("viirs_snpp", 375.0),
    "VIIRS_NOAA20_NRT": ("viirs_noaa20", 375.0),
    "VIIRS_NOAA21_NRT": ("viirs_noaa21", 375.0),
    "MODIS_NRT": ("modis", 1000.0),
    "VIIRS_SNPP_SP": ("viirs_snpp", 375.0),
    "VIIRS_NOAA20_SP": ("viirs_noaa20", 375.0),
    "VIIRS_NOAA21_SP": ("viirs_noaa21", 375.0),
    "MODIS_SP": ("modis", 1000.0),
}
DIAS_MAX_POR_CONSULTA = 5


def url_area(map_key: str, fonte_firms: str, bbox: BBox, dias: int, data: str | None = None) -> str:
    """URL da consulta por área. `data` (AAAA-MM-DD) = início; sem ela, os dias mais recentes."""
    if not 1 <= dias <= DIAS_MAX_POR_CONSULTA:
        raise ValueError(f"dias deve ficar entre 1 e {DIAS_MAX_POR_CONSULTA}")
    url = f"{URL_BASE}/{map_key}/{fonte_firms}/{bbox.como_firms()}/{dias}"
    return f"{url}/{data}" if data else url


def _float(valor: str | None) -> float | None:
    try:
        return float(valor) if valor not in (None, "") else None
    except ValueError:
        return None


def parse_csv(texto: str, fonte_firms: str, bbox: BBox) -> list[DeteccaoBruta]:
    """Converte o CSV do FIRMS em detecções. Ignora linhas fora da região ou malformadas."""
    if texto.lstrip().lower().startswith(("invalid", "error")):
        raise RuntimeError(f"FIRMS recusou a requisição: {texto.strip()[:200]}")
    fonte, pixel_m = FONTES[fonte_firms]
    saida: list[DeteccaoBruta] = []
    for linha in csv.DictReader(io.StringIO(texto)):
        try:
            lat, lon = float(linha["latitude"]), float(linha["longitude"])
            hhmm = linha["acq_time"].zfill(4)
            observado = datetime.strptime(f"{linha['acq_date']} {hhmm}", "%Y-%m-%d %H%M").replace(
                tzinfo=UTC
            )
        except (KeyError, ValueError):
            continue
        if not bbox.contem(lat, lon):
            continue
        saida.append(
            DeteccaoBruta(
                fonte=fonte,
                observado_em=observado,
                lat=lat,
                lon=lon,
                pixel_m=pixel_m,
                frp_mw=_float(linha.get("frp")),
                confianca_fonte=(linha.get("confidence") or None),
                extra={
                    k: linha[k]
                    for k in ("bright_ti4", "brightness", "scan", "track", "daynight", "satellite")
                    if linha.get(k)
                },
            )
        )
    return saida


class ColetorFirms(Coletor):
    fonte = "firms"

    def __init__(self, settings: Settings, cliente: httpx.Client | None = None) -> None:
        if not settings.firms_map_key:
            raise ValueError("FIRMS_MAP_KEY não configurada")
        self.settings = settings
        self.intervalo_min = settings.firms_intervalo_min
        self.cliente = cliente or httpx.Client(timeout=60)

    def coletar(self) -> ResultadoColeta:
        bbox = self.settings.bbox
        todas: list[DeteccaoBruta] = []
        for fonte_firms in self.settings.lista_firms_fontes:
            url = url_area(self.settings.firms_map_key, fonte_firms, bbox, 1)
            resp = self.cliente.get(url)
            resp.raise_for_status()
            todas.extend(parse_csv(resp.text, fonte_firms, bbox))
        return ResultadoColeta(deteccoes=todas)
