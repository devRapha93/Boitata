import pytest

from app.clima.fumaca import (
    Cidade,
    FocoAtivo,
    diferenca_angular,
    rotas_para_cidade,
    rumo_graus,
)
from app.clima.vento import Leitura, PontoVento

SANTAREM = Cidade("Santarém", -2.44, -54.71)
# Foco 100 km a leste de Santarém (na latitude da cidade, ~0,9° de longitude)
LESTE = FocoAtivo(1, -2.44, -53.81, "confirmado", "Monte Alegre")
OESTE = FocoAtivo(2, -2.44, -55.61, "confirmado", "Juruti")


def vento(de_graus, kmh, lat=-2.44, lon=-53.81):
    lei = Leitura("2026-09-14T17:00", kmh, de_graus)
    return PontoVento(lat, lon, lei, [lei])


@pytest.mark.parametrize(
    "destino,esperado",
    [((-1.44, -54.71), 0), ((-2.44, -53.71), 90), ((-3.44, -54.71), 180), ((-2.44, -55.71), 270)],
)
def test_rumo(destino, esperado):
    assert rumo_graus(-2.44, -54.71, *destino) == pytest.approx(esperado, abs=0.5)


def test_diferenca_angular_passa_pelo_norte():
    assert diferenca_angular(350, 10) == 20
    assert diferenca_angular(90, 270) == 180


def test_vento_leste_leva_fumaca_de_monte_alegre_para_santarem():
    # Vento de leste (90°) a 20 km/h: fumaça vai para oeste, ~100 km em ~5 h
    rotas = rotas_para_cidade(SANTAREM, [LESTE], [vento(90, 20)])
    assert len(rotas) == 1
    r = rotas[0]
    assert r.municipio_origem == "Monte Alegre"
    assert 95 < r.distancia_km < 105
    assert 4.7 < r.horas_estimadas < 5.3
    assert r.desvio_graus < 2


def test_vento_oeste_afasta_a_fumaca():
    assert rotas_para_cidade(SANTAREM, [LESTE], [vento(270, 20)]) == []


def test_fora_do_cone_nao_conta():
    # Vento de nordeste (45°): fumaça vai para sudoeste, 45° fora do rumo de Santarém
    assert rotas_para_cidade(SANTAREM, [LESTE], [vento(45, 20)]) == []


def test_vento_fraco_e_ignorado():
    assert rotas_para_cidade(SANTAREM, [LESTE], [vento(90, 1.5)]) == []


def test_sem_dados_de_vento():
    assert rotas_para_cidade(SANTAREM, [LESTE], []) == []


def test_usa_vento_do_local_do_foco_e_ordena_por_tempo():
    perto = FocoAtivo(3, -2.44, -54.26, "preliminar", "Mojuí")  # ~50 km a leste
    ventos = [vento(90, 20, lon=-53.81), vento(90, 20, lon=-54.26), vento(90, 20, lon=-55.61)]
    rotas = rotas_para_cidade(SANTAREM, [LESTE, perto, OESTE], ventos)
    assert [r.evento_id for r in rotas] == [3, 1]  # o de oeste não chega com vento de leste
