from datetime import date

import pytest

from app.collectors.firms import url_area
from app.core.config import BBox
from scripts.backfill_firms import janelas


def test_janelas_cobrem_o_periodo_sem_sobrepor():
    js = list(janelas(date(2026, 9, 1), date(2026, 9, 12)))
    assert js == [(date(2026, 9, 1), 5), (date(2026, 9, 6), 5), (date(2026, 9, 11), 2)]


def test_janela_de_um_dia():
    assert list(janelas(date(2026, 9, 1), date(2026, 9, 1))) == [(date(2026, 9, 1), 1)]


def test_url_area_com_e_sem_data():
    bbox = BBox((-56.0, -4.6, -54.3, -2.4))
    base = "https://firms.modaps.eosdis.nasa.gov/api/area/csv/K/VIIRS_SNPP_SP/-56.0,-4.6,-54.3,-2.4"
    assert url_area("K", "VIIRS_SNPP_SP", bbox, 5, "2026-09-01") == f"{base}/5/2026-09-01"
    assert url_area("K", "VIIRS_SNPP_SP", bbox, 1) == f"{base}/1"
    with pytest.raises(ValueError):
        url_area("K", "VIIRS_SNPP_SP", bbox, 6)
