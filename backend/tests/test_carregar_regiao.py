import json

import httpx
from shapely.geometry import Point, box

from scripts import carregar_regiao as cr


def _transporte(geocodificacao: dict):
    def responder(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "localidades/estados/15/municipios" in url:
            return httpx.Response(
                200,
                json=[{"id": 1506807, "nome": "Santarém"}, {"id": 1504802, "nome": "Monte Alegre"}],
            )
        if "malhas/municipios/1506807" in url:
            geom = box(-55.0, -3.0, -54.2, -2.0).__geo_interface__
            return httpx.Response(
                200, json={"type": "FeatureCollection", "features": [{"geometry": geom}]}
            )
        if "malhas/municipios/1504802" in url:
            geom = box(-54.4, -2.3, -53.5, -1.0).__geo_interface__
            return httpx.Response(
                200, json={"type": "FeatureCollection", "features": [{"geometry": geom}]}
            )
        if "geocoding" in url:
            nome = req.url.params["name"]
            return httpx.Response(200, json={"results": geocodificacao.get(nome, [])})
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(responder))


def test_montar_resolve_codigo_limite_e_sede():
    geo = {
        "Santarém": [
            # Homônimo em outro estado e um ponto fora do município: devem ser ignorados
            {"name": "Santarém", "admin1": "Paraíba", "latitude": -6.4, "longitude": -38.4},
            {"name": "Santarém", "admin1": "Pará", "latitude": -2.44, "longitude": -54.71},
        ],
        "Monte Alegre": [],  # sem resultado: cai no ponto interno do município
    }
    itens = [
        {"nome": "Santarém", "papel": "alvo", "motivo": "x"},
        {"nome": "Monte Alegre", "papel": "leste", "motivo": "y"},
    ]
    ms = cr.montar(_transporte(geo), itens)
    assert [m.ibge for m in ms] == [1506807, 1504802]
    assert ms[0].sede == (-2.44, -54.71)
    lat, lon = ms[1].sede
    assert ms[1].limite.contains(Point(lon, lat))
    assert cr.bbox_sugerido(ms, folga=0) == "-55.00,-3.00,-53.50,-1.00"


def test_arquivo_da_regiao_e_valido():
    dados = json.loads(cr.ARQUIVO_PADRAO.read_text(encoding="utf-8"))
    nomes = [m["nome"] for m in dados["municipios"]]
    assert "Santarém" in nomes and len(nomes) == len(set(nomes))
    for pedido in ("Monte Alegre", "Prainha", "Almeirim", "Porto de Moz"):
        assert pedido in nomes


def test_normalizar():
    assert cr.normalizar("  Rurópolis ") == "ruropolis"
    assert cr.normalizar("Mojuí  dos Campos") == "mojui dos campos"
