from datetime import UTC, datetime, timedelta

from app.fusion.regras import EventoMem, Ponto, agrupar, classificar, distancia_m

T0 = datetime(2026, 9, 14, 17, 0, tzinfo=UTC)
AGORA = T0 + timedelta(hours=1)
_ids = iter(range(1, 10_000))


def p(fonte, minutos, lat, lon, pixel=None, satelite=None):
    pixel = pixel or {"goes19": 2000.0, "modis": 1000.0}.get(fonte, 375.0)
    return Ponto(next(_ids), fonte, T0 + timedelta(minutes=minutos), lat, lon, pixel, satelite)


def test_distancia():
    # 0,01° de latitude ≈ 1,11 km
    assert 1100 < distancia_m(-3.50, -55.0, -3.51, -55.0) < 1120


def test_classificar():
    assert classificar([p("goes19", 0, -3.5, -55.0)]) == ("preliminar", 30)
    assert classificar([p("goes19", 0, -3.5, -55.0), p("goes19", 10, -3.5, -55.0)]) == (
        "preliminar",
        55,
    )
    assert classificar([p("viirs_snpp", 0, -3.5, -55.0)]) == ("confirmado", 75)
    assert classificar([p("goes19", 0, -3.5, -55.0), p("viirs_snpp", 5, -3.5, -55.0)]) == (
        "confirmado",
        90,
    )


def test_inpe_repassando_goes_nao_confirma():
    pontos = [p("goes19", 0, -3.5, -55.0), p("inpe", 0, -3.5, -55.0, 2000, "GOES-19")]
    assert classificar(pontos)[0] == "preliminar"
    pontos.append(p("inpe", 30, -3.5, -55.0, 375, "NPP-375"))
    assert classificar(pontos)[0] == "confirmado"


def test_agrupa_proximos_e_separa_distantes():
    novos = [
        p("goes19", 0, -3.500, -55.000),
        p("goes19", 10, -3.505, -55.005),  # ~780 m: mesmo fogo
        p("viirs_snpp", 40, -3.502, -55.001),  # confirma
        p("viirs_snpp", 40, -3.700, -55.200),  # ~31 km: outro fogo
    ]
    eventos = agrupar([], novos, AGORA)
    assert len(eventos) == 2
    grande = max(eventos, key=lambda e: len(e.pontos))
    assert len(grande.pontos) == 3
    assert grande.status == "confirmado"
    assert grande.fontes == ["goes19", "viirs_snpp"]
    # centro puxado para o ponto VIIRS (pixel menor pesa mais)
    lat, lon = grande.centro()
    assert abs(lat - -3.502) < 0.001 and abs(lon - -55.001) < 0.001


def test_janela_de_tempo_separa_o_mesmo_lugar():
    novos = [p("viirs_snpp", 0, -3.5, -55.0), p("viirs_snpp", 60 * 8, -3.5, -55.0)]
    assert len(agrupar([], novos, T0 + timedelta(hours=9))) == 2


def test_ponto_novo_entra_em_evento_existente():
    existente = EventoMem(id=7, status="preliminar", pontos=[p("goes19", 0, -3.5, -55.0)])
    eventos = agrupar([existente], [p("viirs_noaa20", 20, -3.501, -55.001)], AGORA)
    assert len(eventos) == 1
    assert eventos[0].id == 7
    assert eventos[0].status_anterior == "preliminar"
    assert eventos[0].status == "confirmado"


def test_evento_antigo_fica_inativo():
    eventos = agrupar([], [p("viirs_snpp", 0, -3.5, -55.0)], T0 + timedelta(days=3))
    assert eventos[0].status == "inativo"


def test_status_manual_nao_e_sobrescrito():
    descartado = EventoMem(id=1, status="descartado", pontos=[p("goes19", 0, -3.5, -55.0)])
    eventos = agrupar([descartado], [p("viirs_snpp", 10, -3.5, -55.0)], AGORA)
    assert eventos[0].status == "descartado"


def test_envelope_cobre_o_pixel():
    ev = EventoMem(pontos=[p("goes19", 0, -3.5, -55.0)])
    o, s, e, n = ev.envelope()
    assert o < -55.0 < e and s < -3.5 < n
    assert 0.017 < (n - s) < 0.019  # 2 km ≈ 0,018°
