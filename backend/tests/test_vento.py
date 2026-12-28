import httpx
import pytest

from app.clima import vento
from app.core.config import BBox


def _item(vel, dire, horas=3):
    return {
        "latitude": -3.5,
        "longitude": -55.0,
        "current": {
            "time": "2026-09-14T17:00",
            "wind_speed_10m": vel,
            "wind_direction_10m": dire,
            "wind_gusts_10m": vel * 1.8,
        },
        "hourly": {
            "time": [f"2026-09-14T{17 + i}:00" for i in range(horas)],
            "wind_speed_10m": [vel + i for i in range(horas)],
            "wind_direction_10m": [dire] * horas,
        },
    }


def test_grade_cobre_a_caixa():
    pts = vento.grade(BBox((-56.0, -4.6, -54.3, -2.4)), 0.25)
    lats = sorted({p[0] for p in pts})
    lons = sorted({p[1] for p in pts})
    assert lats[0] == -4.6 and lats[-1] <= -2.4 and len(lats) == 9
    assert lons[0] == -56.0 and lons[-1] <= -54.3 and len(lons) == 7
    assert len(pts) == 63


@pytest.mark.parametrize(
    "graus,esperado", [(0, "N"), (44, "NE"), (90, "L"), (180, "S"), (250, "O"), (337, "NO")]
)
def test_cardinal(graus, esperado):
    assert vento.cardinal(graus) == esperado


def test_destino_e_o_oposto():
    assert vento.destino(45) == 225  # vento de NE leva a fumaça para SO
    assert vento.cardinal(vento.destino(45)) == "SO"


def test_parse_varios_pontos():
    pontos = [(-3.5, -55.0), (-3.25, -55.0)]
    r = vento.parse_resposta([_item(10, 45), _item(20, 90)], pontos)
    assert [p.atual.velocidade_kmh for p in r] == [10.0, 20.0]
    assert r[0].atual.rajada_kmh == 18.0
    assert (r[1].lat, r[1].lon) == (-3.25, -55.0)
    assert [x.velocidade_kmh for x in r[0].previsao] == [10.0, 11.0, 12.0]


def test_parse_um_ponto_vem_como_objeto():
    r = vento.parse_resposta(_item(5, 0), [(-3.5, -55.0)])
    assert len(r) == 1


def test_parse_quantidade_errada():
    with pytest.raises(ValueError):
        vento.parse_resposta([_item(5, 0)], [(-3.5, -55.0), (-3.0, -55.0)])


def test_buscar_monta_a_requisicao():
    pedidos = []

    def responder(req: httpx.Request) -> httpx.Response:
        pedidos.append(req)
        return httpx.Response(200, json=[_item(10, 45), _item(12, 50)])

    cliente = httpx.Client(transport=httpx.MockTransport(responder))
    r = vento.buscar(cliente, [(-3.5, -55.0), (-3.25, -55.0)], horas_previsao=6)
    assert len(r) == 2
    q = pedidos[0].url.params
    assert q["latitude"] == "-3.5,-3.25"
    assert q["forecast_hours"] == "6"
    assert "wind_direction_10m" in q["current"]


def test_mais_proximo():
    pontos = vento.parse_resposta([_item(10, 45), _item(20, 90)], [(-3.5, -55.0), (-3.0, -55.0)])
    assert vento.mais_proximo(pontos, -3.1, -55.05).atual.velocidade_kmh == 20.0
    assert vento.mais_proximo([], 0, 0) is None


def test_cache_reaproveita():
    chamadas = []
    cache = vento.CacheVento(validade_s=60)

    def carregar():
        chamadas.append(1)
        return ["x"]

    cache.obter(carregar)
    cache.obter(carregar)
    assert len(chamadas) == 1


def test_endpoint_vento(monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import main

    pontos = vento.parse_resposta([_item(15, 45)], [(-3.5, -55.0)])
    monkeypatch.setattr(main, "_cache_vento", vento.CacheVento(60))
    monkeypatch.setattr(main, "_carregar_vento", lambda: pontos)
    geo = TestClient(main.app).get("/api/v1/vento").json()
    props = geo["features"][0]["properties"]
    assert props["atual"]["de"] == "NE" and props["atual"]["para"] == "SO"
    assert len(props["previsao"]) == 3
    assert geo["fonte"].startswith("Open-Meteo")


def test_endpoint_vento_falha_vira_502(monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import main

    def falhar():
        raise httpx.ConnectError("sem rede")

    monkeypatch.setattr(main, "_cache_vento", vento.CacheVento(60))
    monkeypatch.setattr(main, "_carregar_vento", falhar)
    r = TestClient(main.app).get("/api/v1/vento")
    assert r.status_code == 502
