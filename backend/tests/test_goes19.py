from datetime import UTC, datetime

import numpy as np
import pytest
import xarray as xr

from app.collectors.goes19 import (
    Projecao,
    extrair_focos,
    inicio_da_varredura,
    latlon_para_xy,
    xy_para_latlon,
)
from app.core.config import BBox

# Parâmetros reais da projeção do GOES-East (75,2° W).
ATTRS = {
    "perspective_point_height": 35786023.0,
    "semi_major_axis": 6378137.0,
    "semi_minor_axis": 6356752.31414,
    "longitude_of_projection_origin": -75.2,
}
P = Projecao.de_atributos(ATTRS)
BBOX = BBox((-56.0, -4.6, -54.3, -2.4))


@pytest.mark.parametrize("lat,lon", [(-3.5, -55.0), (0.0, -75.2), (-20.0, -45.0), (10.0, -90.0)])
def test_conversao_ida_e_volta(lat, lon):
    x, y = latlon_para_xy(lat, lon, P)
    lat2, lon2 = xy_para_latlon(np.array(x), np.array(y), P)
    assert float(lat2) == pytest.approx(lat, abs=1e-6)
    assert float(lon2) == pytest.approx(lon, abs=1e-6)


def test_ponto_fora_do_disco_vira_nan():
    lat, _ = xy_para_latlon(np.array(0.2), np.array(0.2), P)
    assert np.isnan(lat)


def test_inicio_da_varredura():
    nome = "OR_ABI-L2-FDCF-M6_G19_s20262571740205_e20262571749513_c20262571750140.nc"
    # dia 257 de 2026 = 14 de setembro
    assert inicio_da_varredura(nome) == datetime(2026, 9, 14, 17, 40, 20, tzinfo=UTC)


def _dataset_sintetico() -> tuple[xr.Dataset, tuple[float, float]]:
    """Grade de 2 km (~56 µrad) em torno da região, com um foco plantado em -3,5 / -55,0."""
    passo = 56e-6
    x0, y0 = latlon_para_xy(-3.5, -55.0, P)
    xs = x0 + passo * np.arange(-60, 61)
    ys = y0 - passo * np.arange(-60, 61)  # y decresce para o sul, como no arquivo real
    forma = (ys.size, xs.size)
    mask = np.full(forma, 100, dtype="int16")  # terra sem fogo
    dqf = np.ones(forma, dtype="int8")
    power = np.full(forma, np.nan)
    mask[60, 60], dqf[60, 60], power[60, 60] = 10, 0, 85.0  # fogo boa qualidade
    mask[10, 10], dqf[10, 10] = 15, 0  # fogo de baixa probabilidade (não aceito)
    dqf[0:20, 0:121] = 2  # faixa de nuvem
    ds = xr.Dataset(
        {
            "Mask": (("y", "x"), mask),
            "DQF": (("y", "x"), dqf),
            "Power": (("y", "x"), power),
            "goes_imager_projection": ((), 0, ATTRS),
        },
        coords={"x": xs, "y": ys},
    )
    return ds, (x0, y0)


def test_extrair_focos_filtra_por_mascara_e_localiza():
    ds, _ = _dataset_sintetico()
    t = datetime(2026, 9, 14, 17, 40, tzinfo=UTC)
    r = extrair_focos(ds, BBOX, {10, 11, 13, 14, 30, 31, 33, 34}, t)
    assert len(r.deteccoes) == 1
    d = r.deteccoes[0]
    assert d.fonte == "goes19"
    assert d.lat == pytest.approx(-3.5, abs=1e-4)
    assert d.lon == pytest.approx(-55.0, abs=1e-4)
    assert d.frp_mw == 85.0
    assert d.confianca_fonte == "boa"
    assert r.cobertura_nuvem_pct is not None and 0 < r.cobertura_nuvem_pct < 100


def test_regiao_fora_da_grade_nao_gera_focos():
    ds, _ = _dataset_sintetico()
    longe = BBox((-40.0, -25.0, -39.0, -24.0))
    r = extrair_focos(ds, longe, {10}, datetime(2026, 9, 14, tzinfo=UTC))
    assert r.deteccoes == []


def test_coletor_le_arquivo_netcdf_de_verdade(tmp_path, monkeypatch):
    """Caminho completo: achar o arquivo mais recente, abrir com h5netcdf e extrair focos."""
    import fsspec

    from app.collectors.goes19 import ColetorGoes19
    from app.core.config import Settings

    agora = datetime.now(UTC)
    pasta = tmp_path / "bucket" / "ABI-L2-FDCF" / f"{agora:%Y}" / f"{agora.timetuple().tm_yday:03d}"
    pasta = pasta / f"{agora:%H}"
    pasta.mkdir(parents=True)
    inicio = f"{agora:%Y}{agora.timetuple().tm_yday:03d}{agora:%H%M%S}0"
    nome = f"OR_ABI-L2-FDCF-M6_G19_s{inicio}_e{inicio}_c{inicio}.nc"
    ds, _ = _dataset_sintetico()
    ds.to_netcdf(pasta / nome, engine="h5netcdf")

    settings = Settings(goes_bucket=str(tmp_path / "bucket"), regiao_bbox="-56.0,-4.6,-54.3,-2.4")
    coletor = ColetorGoes19(settings, fs=fsspec.filesystem("file"))
    r = coletor.coletar()
    assert len(r.deteccoes) == 1
    assert r.deteccoes[0].observado_em == agora.replace(microsecond=0)
    assert r.cobertura_nuvem_pct is not None
