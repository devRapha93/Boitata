from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.clima import qualidade_ar as qa


@pytest.mark.parametrize(
    "pm25,indice,categoria",
    [
        (0, 0, "boa"),
        (15, 40, "boa"),
        (16, 41, "moderada"),
        (50, 80, "moderada"),
        (51, 81, "ruim"),
        (75, 120, "ruim"),
        (76, 121, "muito_ruim"),
        (125, 200, "muito_ruim"),
        (126, 201, "pessima"),
        (300, 400, "pessima"),
        (450, 400, "pessima"),  # acima da escala
    ],
)
def test_iqar_limites_das_faixas(pm25, indice, categoria):
    r = qa.iqar_pm25(pm25)
    assert (r.indice, r.categoria) == (indice, categoria)


def test_iqar_arredonda_concentracao_meio_para_par():
    assert qa.iqar_pm25(15.5).categoria == "moderada"  # 15,5 → 16
    assert qa.iqar_pm25(14.5).categoria == "boa"  # 14,5 → 14
    assert qa.iqar_pm25(33).indice == 60  # 41 + 39/34 × 17 = 60,5 → 60 (meio para o par)


AGORA = datetime(2026, 9, 14, 17, 20, tzinfo=UTC)


def _serie(valor_por_hora):
    inicio = datetime(2026, 9, 13, 0, tzinfo=UTC)
    horas = [inicio + timedelta(hours=i) for i in range(96)]
    return qa.Serie(horas, [valor_por_hora(t) for t in horas], [None] * 96)


def test_media_24h_e_previsao_por_horizonte():
    # 10 µg/m³ até as 17h de hoje; depois sobe para 100 (fumaça chegando)
    serie = _serie(lambda t: 10.0 if t <= datetime(2026, 9, 14, 17, tzinfo=UTC) else 100.0)
    prev = qa.prever(serie, AGORA)
    assert [p.horizonte_h for p in prev] == [0, 3, 6, 12, 24]
    agora, mais3, mais24 = prev[0], prev[1], prev[4]
    assert agora.hora == datetime(2026, 9, 14, 17, tzinfo=UTC)
    assert agora.pm25 == 10.0 and agora.iqar.categoria == "boa"
    assert mais3.pm25 == 100.0
    assert mais3.media24_pm25 == pytest.approx((21 * 10 + 3 * 100) / 24, abs=0.1)
    assert mais3.iqar.categoria == "moderada"
    assert mais24.media24_pm25 == 100.0 and mais24.iqar.categoria == "muito_ruim"


def test_media_24h_exige_dados_suficientes():
    serie = _serie(lambda t: None if t.hour % 2 else 20.0)  # só metade das horas
    assert qa.media_24h(serie, AGORA.replace(minute=0)) is None


def test_buscar_e_parse():
    pedidos = []

    def responder(req):
        pedidos.append(req)
        item = {
            "hourly": {
                "time": ["2026-09-14T17:00", "2026-09-14T18:00"],
                "pm2_5": [12.3, None],
                "pm10": [20.0, 21.0],
            }
        }
        return httpx.Response(200, json=[item, item])

    series = qa.buscar(
        httpx.Client(transport=httpx.MockTransport(responder)), [(-2.4, -54.7), (-2.0, -54.0)]
    )
    assert len(series) == 2 and series[0].pm25 == [12.3, None]
    assert series[0].horas[0] == datetime(2026, 9, 14, 17, tzinfo=UTC)
    q = pedidos[0].url.params
    assert q["latitude"] == "-2.4,-2.0" and q["past_days"] == "1" and "pm2_5" in q["hourly"]


def test_cache_recarrega_quando_as_cidades_mudam():
    chamadas = []
    cache = qa.CacheSeries(3600)
    carregar = lambda pts: chamadas.append(pts) or ["x"]  # noqa: E731
    cache.obter([(1.0, 2.0)], carregar)
    cache.obter([(1.0, 2.0)], carregar)
    cache.obter([(1.0, 2.0), (3.0, 4.0)], carregar)
    assert len(chamadas) == 2
