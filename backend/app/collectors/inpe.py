"""INPE – Programa Queimadas: arquivos de focos publicados a cada 10 minutos.

Formato: {base}/focos_10min_AAAAMMDD_HHMM.csv, cabeçalho "lat,lon,satelite,data",
data em UTC no formato "AAAA-MM-DD HH:MM:SS". O INPE já reúne vários satélites,
então o nome do satélite fica guardado em `extra` e a fonte interna é sempre "inpe".
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime, timedelta

import httpx

from app.collectors.base import Coletor, DeteccaoBruta, ResultadoColeta
from app.core.config import BBox, Settings

# Tamanho aproximado do pixel por família de satélite, para a fusão (fase 2).
PIXEL_POR_SATELITE = {
    "GOES": 2000.0,
    "MSG": 3000.0,
    "NPP": 375.0,
    "NOAA-20": 375.0,
    "NOAA-21": 375.0,
    "AQUA": 1000.0,
    "TERRA": 1000.0,
}


def pixel_do_satelite(nome: str) -> float | None:
    nome = nome.upper()
    for prefixo, pixel in PIXEL_POR_SATELITE.items():
        if nome.startswith(prefixo):
            return pixel
    return None


def nomes_arquivos(agora: datetime, quantidade: int) -> list[str]:
    """Últimos `quantidade` arquivos de 10 min já fechados, do mais novo ao mais antigo."""
    agora = agora.astimezone(UTC)
    base = agora.replace(minute=agora.minute - agora.minute % 10, second=0, microsecond=0)
    return [
        (base - timedelta(minutes=10 * i)).strftime("focos_10min_%Y%m%d_%H%M.csv")
        for i in range(1, quantidade + 1)
    ]


def parse_csv(texto: str, bbox: BBox) -> list[DeteccaoBruta]:
    saida: list[DeteccaoBruta] = []
    for linha in csv.DictReader(io.StringIO(texto)):
        try:
            lat, lon = float(linha["lat"]), float(linha["lon"])
            satelite = linha["satelite"].strip()
            observado = datetime.strptime(linha["data"].strip(), "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=UTC
            )
        except (KeyError, ValueError, AttributeError):
            continue
        if not bbox.contem(lat, lon):
            continue
        saida.append(
            DeteccaoBruta(
                fonte="inpe",
                observado_em=observado,
                lat=lat,
                lon=lon,
                pixel_m=pixel_do_satelite(satelite),
                extra={"satelite": satelite},
            )
        )
    return saida


class ColetorInpe(Coletor):
    fonte = "inpe"

    def __init__(self, settings: Settings, cliente: httpx.Client | None = None) -> None:
        self.settings = settings
        self.intervalo_min = settings.inpe_intervalo_min
        self.cliente = cliente or httpx.Client(timeout=30)

    def coletar(self) -> ResultadoColeta:
        # Relê a última hora a cada rodada: o hash evita duplicar e cobre arquivos que atrasaram.
        todas: list[DeteccaoBruta] = []
        for nome in nomes_arquivos(datetime.now(UTC), self.settings.inpe_arquivos_por_rodada):
            resp = self.cliente.get(f"{self.settings.inpe_base_url}/{nome}")
            if resp.status_code == 404:
                continue
            resp.raise_for_status()
            todas.extend(parse_csv(resp.text, self.settings.bbox))
        return ResultadoColeta(deteccoes=todas)
