from datetime import UTC, datetime

import pytest

from app.collectors import firms, inpe
from app.collectors.base import DeteccaoBruta
from app.core.config import BBox

BBOX = BBox((-56.0, -4.6, -54.3, -2.4))

FIRMS_VIIRS = """latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight
-3.51234,-55.10234,340.5,0.39,0.36,2026-09-14,1712,N,VIIRS,n,2.0NRT,300.1,12.4,D
-3.60000,-55.20000,330.0,0.39,0.36,2026-09-14,512,N,VIIRS,l,2.0NRT,295.0,,N
-10.00000,-60.00000,350.0,0.39,0.36,2026-09-14,1712,N,VIIRS,h,2.0NRT,301.0,40.0,D
"""

INPE_10MIN = """lat,lon,satelite,data
  -3.402200, -54.913700,GOES-19,2026-09-14 17:40:00
  -3.100000, -55.500000,NPP-375,2026-09-14 17:12:00
   6.802200, -68.413700,GOES-19,2026-09-14 17:40:00
linha,quebrada
"""


def test_firms_parse_filtra_regiao_e_converte_horario():
    dets = firms.parse_csv(FIRMS_VIIRS, "VIIRS_SNPP_NRT", BBOX)
    assert len(dets) == 2
    d = dets[0]
    assert d.fonte == "viirs_snpp"
    assert d.observado_em == datetime(2026, 9, 14, 17, 12, tzinfo=UTC)
    assert d.pixel_m == 375.0
    assert d.frp_mw == 12.4
    assert d.confianca_fonte == "n"
    # acq_time com 3 dígitos (05:12) e FRP vazio
    assert dets[1].observado_em == datetime(2026, 9, 14, 5, 12, tzinfo=UTC)
    assert dets[1].frp_mw is None


def test_firms_resposta_de_erro_levanta():
    with pytest.raises(RuntimeError):
        firms.parse_csv("Invalid MAP_KEY.", "VIIRS_SNPP_NRT", BBOX)


def test_inpe_parse():
    dets = inpe.parse_csv(INPE_10MIN, BBOX)
    assert [d.extra["satelite"] for d in dets] == ["GOES-19", "NPP-375"]
    assert dets[0].pixel_m == 2000.0
    assert dets[1].pixel_m == 375.0
    assert dets[0].observado_em == datetime(2026, 9, 14, 17, 40, tzinfo=UTC)


def test_inpe_nomes_arquivos_pega_janelas_fechadas():
    agora = datetime(2026, 9, 14, 17, 47, 12, tzinfo=UTC)
    assert inpe.nomes_arquivos(agora, 3) == [
        "focos_10min_20260914_1730.csv",
        "focos_10min_20260914_1720.csv",
        "focos_10min_20260914_1710.csv",
    ]


def test_hash_estavel_e_sensivel_a_fonte():
    t = datetime(2026, 9, 14, 17, 40, tzinfo=UTC)
    a = DeteccaoBruta("inpe", t, -3.4, -54.9)
    b = DeteccaoBruta("inpe", t, -3.40000001, -54.9)
    c = DeteccaoBruta("goes19", t, -3.4, -54.9)
    assert a.hash_origem == b.hash_origem
    assert a.hash_origem != c.hash_origem


def test_deteccao_exige_fuso():
    with pytest.raises(ValueError):
        DeteccaoBruta("inpe", datetime(2026, 9, 14), -3.4, -54.9)
