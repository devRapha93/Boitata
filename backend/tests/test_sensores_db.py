"""Sensores contra PostGIS real: coletor, médias por hora, API e alertas."""

import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL não definida")

AGORA = datetime.now(UTC).replace(second=0, microsecond=0)
BASE = AGORA.replace(minute=0)


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    from app.core.config import get_settings
    from app.db import session

    get_settings.cache_clear()
    session.get_engine.cache_clear()
    session._fabrica.cache_clear()
    with session.sessao() as s:
        s.execute(
            text(
                "TRUNCATE deteccoes, execucoes_coleta, eventos, areas, alertas, envios, contatos, "
                "inscricoes_push, dispositivos, sensores, medicoes_ar RESTART IDENTITY CASCADE"
            )
        )
        s.execute(
            text(
                "INSERT INTO areas (tipo, nome, geom) VALUES "
                "('cidade', 'Santarém', ST_SetSRID(ST_MakePoint(-54.71, -2.44), 4326)), "
                "('cidade', 'Belterra', ST_SetSRID(ST_MakePoint(-54.94, -2.64), 4326)), "
                "('cidade', 'Monte Alegre', ST_SetSRID(ST_MakePoint(-54.07, -2.0), 4326))"
            )
        )
    yield session
    get_settings.cache_clear()


class ApiPurpleAirFalsa:
    """Responde à descoberta e à leitura como a API v1 da PurpleAir."""

    def __init__(self):
        self.valores = {128999: (160.0, 158.0, 60.0), 77: (20.0, 21.0, 70.0)}
        self.momento = AGORA

    def __call__(self, req: httpx.Request) -> httpx.Response:
        q = req.url.params
        if "show_only" in q:
            linhas = [
                [i, *self.valores[i], int(self.momento.timestamp())]
                for i in map(int, q["show_only"].split(","))
                if i in self.valores
            ]
            campos = ["sensor_index", "pm2.5_cf_1_a", "pm2.5_cf_1_b", "humidity", "last_seen"]
            return httpx.Response(200, json={"fields": campos, "data": linhas})
        return httpx.Response(
            200,
            json={
                "fields": ["sensor_index", "name", "latitude", "longitude", "last_seen"],
                "data": [
                    [128999, "Santarém (IPAM)", -2.43, -54.72, int(AGORA.timestamp())],
                    [77, "Sítio no meio do rio", -1.0, -53.0, int(AGORA.timestamp())],  # longe
                ],
            },
        )


def _coletor(api):
    from app.sensores.purpleair import ClientePurpleAir
    from app.sensores.servico import ColetorPurpleAir

    cliente = ClientePurpleAir("CHAVE", httpx.Client(transport=httpx.MockTransport(api)))
    return ColetorPurpleAir(cliente, (-56.6, -6.0, -51.5, 1.2), 20.0)


def _medir(session, valores_por_hora: dict[int, float], sensor="128999"):
    """Grava medições já corrigidas, uma por hora (horas atrás -> PM2.5)."""
    with session.sessao() as s:
        sid = s.execute(
            text("SELECT id FROM sensores WHERE id_externo = :i"), {"i": sensor}
        ).scalar()
        for h, v in valores_por_hora.items():
            s.execute(
                text(
                    "INSERT INTO medicoes_ar (sensor_id, momento, pm25) VALUES (:s, :m, :v) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"s": sid, "m": BASE - timedelta(hours=h) + timedelta(minutes=10), "v": v},
            )


def test_coletor_descobre_liga_a_cidade_e_grava(db):
    from app.clima import consultas
    from app.sensores.servico import medicoes_por_cidade

    api = ApiPurpleAirFalsa()
    coletor = _coletor(api)
    with db.sessao() as s:
        coletor.executar(s, consultas.cidades(s), AGORA)
        sensores = s.execute(
            text(
                "SELECT id_externo, cidade, dist_cidade_km, ativo FROM sensores ORDER BY id_externo"
            )
        ).all()
        assert [(x.id_externo, x.cidade) for x in sensores] == [
            ("128999", "Santarém"),
            ("77", None),  # fora do raio de 20 km de qualquer sede: fica só no mapa
        ]
        assert sensores[0].dist_cidade_km < 2
        # Mesma leitura de novo não duplica; leitura nova entra
        coletor.executar(s, consultas.cidades(s), AGORA + timedelta(minutes=15))
        api.momento = AGORA + timedelta(minutes=15)
        coletor.executar(s, consultas.cidades(s), AGORA + timedelta(minutes=30))
        assert s.execute(text("SELECT count(*) FROM medicoes_ar")).scalar() == 4
        exec_ = s.execute(
            text("SELECT sucesso, itens_novos FROM execucoes_coleta ORDER BY id")
        ).all()
        assert [tuple(e) for e in exec_] == [(True, 2), (True, 0), (True, 2)]
        m = medicoes_por_cidade(s, AGORA + timedelta(minutes=30))
    assert set(m) == {"Santarém"}
    assert m["Santarém"].pm25_hora == pytest.approx(
        125.6, abs=0.1
    )  # 159 corrigido pela EPA (UR 60%)
    assert m["Santarém"].sensores == ["Santarém (IPAM)"]
    assert m["Santarém"].media24 is None  # ainda sem 18 horas


def test_falha_da_api_fica_registrada(db):
    from app.clima import consultas

    coletor = _coletor(lambda req: httpx.Response(403, json={}))
    with db.sessao() as s, pytest.raises(PermissionError):
        coletor.executar(s, consultas.cidades(s), AGORA)
    with db.sessao() as s:
        r = s.execute(text("SELECT sucesso, erro FROM execucoes_coleta")).one()
    assert r.sucesso is False and "PurpleAir" in r.erro


def test_media_24h_com_horas_suficientes(db):
    from app.clima import consultas
    from app.sensores.servico import medicoes_por_cidade

    with db.sessao() as s:
        _coletor(ApiPurpleAirFalsa()).executar(s, consultas.cidades(s), AGORA)
    _medir(db, {h: 40.0 for h in range(1, 20)})
    with db.sessao() as s:
        m = medicoes_por_cidade(s, AGORA)["Santarém"]
    assert m.horas_validas_24h == 20 and m.media24 is not None
    assert 40 <= m.media24 <= 50


def _api_ar(db, monkeypatch, valor_modelo=20.0):
    from fastapi.testclient import TestClient

    from app.api import main
    from app.clima import qualidade_ar as qa

    horas = [BASE - timedelta(hours=30) + timedelta(hours=i) for i in range(80)]
    monkeypatch.setattr(
        main,
        "_carregar_ar",
        lambda pts: [qa.Serie(horas, [valor_modelo] * 80, [None] * 80)] * len(pts),
    )
    monkeypatch.setattr(main, "_cache_ar", qa.CacheSeries(0))
    monkeypatch.setattr(main, "_ventos", lambda: ([], False))
    return TestClient(main.app)


def test_api_qualidade_do_ar_usa_sensor_e_corrige_vizinhas(db, monkeypatch):
    from app.clima import consultas

    with db.sessao() as s:
        _coletor(ApiPurpleAirFalsa()).executar(s, consultas.cidades(s), AGORA)
    _medir(db, {h: 100.0 for h in range(1, 13)})  # modelo diz 20, sensor mede 100: fator 5
    r = _api_ar(db, monkeypatch).get("/api/v1/qualidade-ar").json()
    por_nome = {c["nome"]: c for c in r["cidades"]}

    stm = por_nome["Santarém"]
    assert stm["medicao"]["sensores"] == ["Santarém (IPAM)"]
    assert stm["medicao"]["vezes_limite_oms"] == pytest.approx(
        stm["medicao"]["pm25_hora"] / 15, abs=0.1
    )
    assert stm["ajuste"] == {"fator": 5.0, "referencia": "Santarém", "distancia_km": 0.0}
    agora, mais24 = stm["previsoes"][0], stm["previsoes"][-1]
    assert agora["base"] == "medicao" and agora["pm25"] > 100
    assert agora["iqar"]["categoria"] in ("ruim", "muito_ruim")  # média 24 h já subiu
    assert mais24["base"] == "modelo_ajustado" and 20 < mais24["pm25"] < 60  # decai para o modelo

    bel = por_nome["Belterra"]  # ~34 km de Santarém, sem sensor: fator enfraquecido
    assert bel["medicao"] is None
    assert bel["ajuste"]["referencia"] == "Santarém"
    assert 1 < bel["ajuste"]["fator"] < 5
    assert bel["previsoes"][0]["base"] == "modelo_ajustado"

    ma = por_nome["Monte Alegre"]  # ~90 km: fora do raio de 80 km
    assert ma["ajuste"] is None and ma["previsoes"][0]["base"] == "modelo"
    assert ma["previsoes"][0]["pm25"] == 20.0


def test_api_sensores_para_o_mapa(db, monkeypatch):
    from app.clima import consultas

    with db.sessao() as s:
        _coletor(ApiPurpleAirFalsa()).executar(s, consultas.cidades(s), AGORA)
    r = _api_ar(db, monkeypatch).get("/api/v1/sensores").json()
    props = {f["properties"]["id_externo"]: f["properties"] for f in r["features"]}
    assert props["128999"]["cidade"] == "Santarém" and props["128999"]["pm25"] > 100
    assert props["77"]["cidade"] is None


def test_alerta_de_fumaca_medida_e_ar_ruim_agora(db):
    from app.clima import consultas
    from app.clima import qualidade_ar as qa
    from app.clima.ar_combinado import combinar_cidades
    from app.notificacoes import gerador
    from app.sensores.servico import medicoes_por_cidade

    with db.sessao() as s:
        _coletor(ApiPurpleAirFalsa()).executar(s, consultas.cidades(s), AGORA)
    _medir(db, {h: 100.0 for h in range(1, 20)})
    with db.sessao() as s:
        medicoes = medicoes_por_cidade(s, AGORA)
        assert gerador.ar_medido(s, AGORA, medicoes) == 1
        assert gerador.ar_medido(s, AGORA, medicoes) == 0  # uma vez a cada 6 h
        horas = [BASE - timedelta(hours=30) + timedelta(hours=i) for i in range(80)]
        cidades = consultas.cidades(s)
        series = [qa.Serie(horas, [10.0] * 80, [None] * 80)] * len(cidades)
        comb = combinar_cidades(cidades, series, medicoes, AGORA)
        assert gerador.ar_cidades(s, AGORA, [(a.cidade, a.previsoes) for a in comb]) >= 1
        alertas = {
            r.tipo: r
            for r in s.execute(
                text("SELECT tipo, titulo, corpo FROM alertas WHERE cidade = 'Santarém'")
            )
        }
    assert alertas["ar_medido"].titulo == "Fumaça muito alta agora em Santarém"
    assert "vezes o limite diário recomendado pela OMS" in alertas["ar_medido"].corpo
    assert alertas["ar"].titulo.endswith("agora em Santarém")
