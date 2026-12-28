"""GOES-19 (GOES-East) – produto ABI L2 Fire/Hot Spot Characterization, disco completo.

Os arquivos ficam no bucket público da NOAA na AWS (leitura anônima, sem custo):
    s3://noaa-goes19/ABI-L2-FDCF/AAAA/DDD/HH/OR_ABI-L2-FDCF-M6_G19_s...nc
Um arquivo novo a cada 10 minutos. Lemos só a janela de pixels que cobre a região.

A conversão entre ângulos de varredura (x, y) e latitude/longitude segue o
GOES-R Product User's Guide (PUG), volume 3, seção 4.2.8.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np

from app.collectors.base import Coletor, DeteccaoBruta, ResultadoColeta
from app.core.config import BBox, Settings

log = logging.getLogger(__name__)

PIXEL_M = 2000.0

# Categorias da máscara de fogo (Mask). 10–15 = processado; 30–35 = filtrado no tempo.
MASCARAS = {
    10: "boa",
    11: "saturada",
    12: "nuvem",
    13: "alta",
    14: "media",
    15: "baixa",
    30: "boa_filtrada",
    31: "saturada_filtrada",
    32: "nuvem_filtrada",
    33: "alta_filtrada",
    34: "media_filtrada",
    35: "baixa_filtrada",
}
# Flag de qualidade (DQF): 0 fogo, 1 terra sem fogo, 2 nuvem opaca,
# 3 inválido (superfície, reflexo solar, ângulo), 4 entrada ruim, 5 falha do algoritmo.
DQF_FOGO, DQF_LIVRE, DQF_NUVEM = 0, 1, 2

_RE_INICIO = re.compile(r"_s(\d{4})(\d{3})(\d{2})(\d{2})(\d{2})(\d)_")


@dataclass(frozen=True, slots=True)
class Projecao:
    """Parâmetros de `goes_imager_projection`."""

    h: float  # perspective_point_height + semi_major_axis
    r_eq: float
    r_pol: float
    lon0: float  # graus

    @classmethod
    def de_atributos(cls, attrs: dict[str, Any]) -> Projecao:
        r_eq = float(attrs["semi_major_axis"])
        return cls(
            h=float(attrs["perspective_point_height"]) + r_eq,
            r_eq=r_eq,
            r_pol=float(attrs["semi_minor_axis"]),
            lon0=float(attrs["longitude_of_projection_origin"]),
        )


def xy_para_latlon(x: np.ndarray, y: np.ndarray, p: Projecao) -> tuple[np.ndarray, np.ndarray]:
    """Ângulos de varredura (radianos) → latitude/longitude (graus). Fora do disco = NaN."""
    lam0 = np.deg2rad(p.lon0)
    sin_x, cos_x = np.sin(x), np.cos(x)
    sin_y, cos_y = np.sin(y), np.cos(y)
    a = sin_x**2 + cos_x**2 * (cos_y**2 + (p.r_eq**2 / p.r_pol**2) * sin_y**2)
    b = -2.0 * p.h * cos_x * cos_y
    c = p.h**2 - p.r_eq**2
    disc = b**2 - 4.0 * a * c
    with np.errstate(invalid="ignore"):
        rs = (-b - np.sqrt(disc)) / (2.0 * a)
        sx = rs * cos_x * cos_y
        sy = -rs * sin_x
        sz = rs * cos_x * sin_y
        lat = np.arctan((p.r_eq**2 / p.r_pol**2) * sz / np.sqrt((p.h - sx) ** 2 + sy**2))
        lon = lam0 - np.arctan(sy / (p.h - sx))
    lat_d, lon_d = np.rad2deg(lat), np.rad2deg(lon)
    fora = disc < 0
    lat_d = np.where(fora, np.nan, lat_d)
    lon_d = np.where(fora, np.nan, lon_d)
    return lat_d, lon_d


def latlon_para_xy(lat: float, lon: float, p: Projecao) -> tuple[float, float]:
    """Latitude/longitude (graus) → ângulos de varredura (radianos)."""
    e2 = 1.0 - (p.r_pol**2 / p.r_eq**2)
    phi = np.deg2rad(lat)
    lam = np.deg2rad(lon)
    lam0 = np.deg2rad(p.lon0)
    phi_c = np.arctan((p.r_pol**2 / p.r_eq**2) * np.tan(phi))
    r_c = p.r_pol / np.sqrt(1.0 - e2 * np.cos(phi_c) ** 2)
    sx = p.h - r_c * np.cos(phi_c) * np.cos(lam - lam0)
    sy = -r_c * np.cos(phi_c) * np.sin(lam - lam0)
    sz = r_c * np.sin(phi_c)
    x = np.arcsin(-sy / np.sqrt(sx**2 + sy**2 + sz**2))
    y = np.arctan(sz / sx)
    return float(x), float(y)


def janela_indices(
    xs: np.ndarray, ys: np.ndarray, bbox: BBox, p: Projecao, margem: int = 2
) -> tuple[slice, slice]:
    """Fatias (linhas, colunas) da grade que cobrem a caixa, com margem de pixels."""
    cantos = [
        latlon_para_xy(lat, lon, p)
        for lat in (bbox.sul, bbox.norte)
        for lon in (bbox.oeste, bbox.leste)
    ]
    cx = [c[0] for c in cantos]
    cy = [c[1] for c in cantos]

    def faixa(eixo: np.ndarray, vmin: float, vmax: float) -> slice:
        idx = np.where((eixo >= vmin) & (eixo <= vmax))[0]
        if idx.size == 0:
            return slice(0, 0)
        return slice(max(int(idx.min()) - margem, 0), min(int(idx.max()) + margem + 1, eixo.size))

    # y decresce de norte para sul na grade, x cresce de oeste para leste.
    return faixa(ys, min(cy), max(cy)), faixa(xs, min(cx), max(cx))


def inicio_da_varredura(nome_arquivo: str) -> datetime:
    m = _RE_INICIO.search(nome_arquivo)
    if not m:
        raise ValueError(f"nome de arquivo GOES inesperado: {nome_arquivo}")
    ano, doy, hh, mm, ss, _ = m.groups()
    base = datetime(int(ano), 1, 1, int(hh), int(mm), int(ss), tzinfo=UTC)
    return base + timedelta(days=int(doy) - 1)


def extrair_focos(
    ds: Any, bbox: BBox, mascaras_aceitas: set[int], observado_em: datetime
) -> ResultadoColeta:
    """Recebe um xarray.Dataset FDC já aberto e devolve focos dentro da caixa."""
    p = Projecao.de_atributos(ds["goes_imager_projection"].attrs)
    xs = np.asarray(ds["x"].values, dtype="float64")
    ys = np.asarray(ds["y"].values, dtype="float64")
    linhas, colunas = janela_indices(xs, ys, bbox, p)
    if linhas.stop - linhas.start <= 0 or colunas.stop - colunas.start <= 0:
        return ResultadoColeta(deteccoes=[])

    sub = ds.isel(y=linhas, x=colunas)
    mascara = np.asarray(sub["Mask"].values)
    gx, gy = np.meshgrid(xs[colunas], ys[linhas])
    lat, lon = xy_para_latlon(gx, gy, p)
    dentro = (lat >= bbox.sul) & (lat <= bbox.norte) & (lon >= bbox.oeste) & (lon <= bbox.leste)

    cobertura = None
    if "DQF" in sub:
        dqf = np.asarray(sub["DQF"].values)
        validos = dentro & np.isin(dqf, [DQF_FOGO, DQF_LIVRE, DQF_NUVEM])
        if validos.any():
            nuvem = int((validos & (dqf == DQF_NUVEM)).sum())
            cobertura = round(100.0 * nuvem / int(validos.sum()), 1)

    def valores(nome: str) -> np.ndarray | None:
        return np.asarray(sub[nome].values, dtype="float64") if nome in sub else None

    potencia, temperatura, area = valores("Power"), valores("Temp"), valores("Area")
    focos: list[DeteccaoBruta] = []
    for i, j in zip(*np.where(np.isin(mascara, list(mascaras_aceitas)) & dentro), strict=True):
        codigo = int(mascara[i, j])
        frp = None if potencia is None or np.isnan(potencia[i, j]) else float(potencia[i, j])
        extra: dict[str, Any] = {"mascara": codigo, "categoria": MASCARAS.get(codigo)}
        if temperatura is not None and not np.isnan(temperatura[i, j]):
            extra["temp_k"] = round(float(temperatura[i, j]), 1)
        if area is not None and not np.isnan(area[i, j]):
            extra["area_m2"] = round(float(area[i, j]), 1)
        focos.append(
            DeteccaoBruta(
                fonte="goes19",
                observado_em=observado_em,
                lat=round(float(lat[i, j]), 5),
                lon=round(float(lon[i, j]), 5),
                pixel_m=PIXEL_M,
                frp_mw=frp,
                confianca_fonte=MASCARAS.get(codigo),
                extra=extra,
            )
        )
    return ResultadoColeta(deteccoes=focos, cobertura_nuvem_pct=cobertura)


class ColetorGoes19(Coletor):
    fonte = "goes19"

    def __init__(self, settings: Settings, fs: Any | None = None) -> None:
        self.settings = settings
        self.intervalo_min = settings.goes_intervalo_min
        if fs is None:
            import s3fs

            fs = s3fs.S3FileSystem(anon=True)
        self.fs = fs

    def _arquivo_mais_recente(self, agora: datetime) -> str | None:
        # Procura na hora atual e, se vazia (virada de hora), na anterior.
        for horas_atras in (0, 1):
            t = agora - timedelta(hours=horas_atras)
            prefixo = (
                f"{self.settings.goes_bucket}/{self.settings.goes_produto}/"
                f"{t:%Y}/{t.timetuple().tm_yday:03d}/{t:%H}/"
            )
            try:
                arquivos = sorted(self.fs.ls(prefixo))
            except FileNotFoundError:
                arquivos = []
            if arquivos:
                return str(arquivos[-1])
        return None

    def coletar(self) -> ResultadoColeta:
        import xarray as xr

        caminho = self._arquivo_mais_recente(datetime.now(UTC))
        if caminho is None:
            log.warning("nenhum arquivo GOES-19 encontrado nas últimas 2 horas")
            return ResultadoColeta(deteccoes=[])
        observado = inicio_da_varredura(caminho.rsplit("/", 1)[-1])
        with self.fs.open(caminho, "rb") as f, xr.open_dataset(f, engine="h5netcdf") as ds:
            return extrair_focos(
                ds, self.settings.bbox, self.settings.lista_mascaras_goes, observado
            )
