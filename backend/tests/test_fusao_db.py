"""Fusão contra PostGIS real. Roda só com TEST_DATABASE_URL (ver test_integracao_db.py)."""

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL não definida")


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
                "TRUNCATE deteccoes, execucoes_coleta, eventos, areas, alertas, envios, contatos, inscricoes_push, dispositivos, sensores, medicoes_ar RESTART IDENTITY CASCADE"
            )
        )
        # FLONA de teste: quadrado em torno de (-3,5; -55,0); buffer maior em volta
        for tipo, d in (("flona", 0.2), ("buffer", 0.3)):
            s.execute(
                text(
                    "INSERT INTO areas (tipo, nome, geom) VALUES (:t, :t, "
                    "ST_Multi(ST_MakeEnvelope(:o, :s, :l, :n, 4326)))"
                ),
                {"t": tipo, "o": -55.0 - d, "s": -3.5 - d, "l": -55.0 + d, "n": -3.5 + d},
            )
    return session


def _gravar(session, pontos):
    from app.collectors.base import DeteccaoBruta
    from app.db import repositorio

    with session.sessao() as s:
        repositorio.gravar_deteccoes(s, [DeteccaoBruta(*pt) for pt in pontos])


def test_fusao_cria_confirma_e_classifica_zona(db):
    from app.fusion.servico import processar_tudo

    t = datetime.now(UTC) - timedelta(hours=2)
    _gravar(
        db,
        [
            ("goes19", t, -3.50, -55.00, 2000.0),
            ("goes19", t, -3.75, -55.00, 2000.0),  # no buffer
            ("goes19", t, -4.50, -55.00, 2000.0),  # fora
        ],
    )
    with db.sessao() as s:
        r1 = processar_tudo(s)
    assert (r1.deteccoes, r1.eventos_novos) == (3, 3)
    assert sorted(m.zona for m in r1.mudancas) == ["buffer", "flona", "fora"]
    assert all(m.tipo == "novo" for m in r1.mudancas)

    # Passagem VIIRS confirma o foco de dentro da FLONA
    _gravar(db, [("viirs_snpp", t + timedelta(minutes=30), -3.501, -55.001, 375.0)])
    with db.sessao() as s:
        r2 = processar_tudo(s)
        linha = s.execute(
            text(
                "SELECT status, confianca, zona, dentro_flona, n_deteccoes, fontes FROM eventos "
                "WHERE zona = 'flona'"
            )
        ).one()
        pendentes = s.execute(
            text("SELECT count(*) FROM deteccoes WHERE evento_id IS NULL")
        ).scalar()
    assert (r2.eventos_novos, r2.eventos_atualizados) == (0, 1)
    assert [m.tipo for m in r2.mudancas] == ["confirmado"]
    assert linha.status == "confirmado" and linha.confianca == 90
    assert linha.dentro_flona is True and linha.n_deteccoes == 2
    assert linha.fontes == ["goes19", "viirs_snpp"]
    assert pendentes == 0


def test_backfill_gera_eventos_inativos_sem_mudancas(db):
    from app.fusion.servico import processar_tudo

    antigo = datetime(2026, 9, 14, 17, 0, tzinfo=UTC)
    _gravar(db, [("viirs_snpp", antigo, -3.5, -55.0, 375.0)])
    with db.sessao() as s:
        r = processar_tudo(s)
        status = s.execute(text("SELECT status FROM eventos")).scalar()
    assert r.eventos_novos == 1
    assert r.mudancas == []  # histórico não dispara alerta
    assert status == "inativo"


def test_lotes_pequenos_nao_duplicam_evento(db):
    from app.fusion.servico import processar_tudo

    t = datetime.now(UTC) - timedelta(hours=1)
    _gravar(db, [("goes19", t + timedelta(minutes=10 * i), -3.5, -55.0, 2000.0) for i in range(5)])
    with db.sessao() as s:
        processar_tudo(s, lote=2)
        n = s.execute(text("SELECT count(*), max(n_deteccoes) FROM eventos")).one()
    assert tuple(n) == (1, 5)


def test_fusao_sem_poligono_carregado(db):
    """Antes de carregar a FLONA: eventos são criados, sem zona e fora da FLONA."""
    from app.fusion.servico import processar_tudo

    with db.sessao() as s:
        s.execute(text("TRUNCATE areas RESTART IDENTITY"))
    t = datetime.now(UTC) - timedelta(hours=1)
    _gravar(db, [("viirs_snpp", t, -3.5, -55.0, 375.0)])
    with db.sessao() as s:
        r = processar_tudo(s)
        linha = s.execute(text("SELECT zona, dentro_flona FROM eventos")).one()
    assert r.eventos_novos == 1
    assert linha.zona is None and linha.dentro_flona is False


def test_municipio_cidade_e_fumaca_rumo_a_cidade(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import main
    from app.clima.vento import CacheVento, Leitura, PontoVento
    from app.fusion.servico import processar_tudo

    with db.sessao() as s:
        s.execute(
            text(
                "INSERT INTO areas (tipo, nome, geom) VALUES "
                "('municipio', 'Monte Alegre', ST_Multi(ST_MakeEnvelope(-54.2, -2.8, -53.4, -2.0, 4326))), "
                "('cidade', 'Santarém', ST_SetSRID(ST_MakePoint(-54.71, -2.44), 4326)), "
                "('cidade', 'Monte Alegre', ST_SetSRID(ST_MakePoint(-54.07, -2.01), 4326))"
            )
        )
    t = datetime.now(UTC) - timedelta(hours=1)
    _gravar(db, [("viirs_snpp", t, -2.44, -53.81, 375.0)])  # ~100 km a leste de Santarém
    with db.sessao() as s:
        processar_tudo(s)
        ev = s.execute(text("SELECT municipio, cidade_proxima, dist_cidade_m FROM eventos")).one()
    assert ev.municipio == "Monte Alegre"
    assert ev.cidade_proxima == "Monte Alegre"
    assert 54_000 < ev.dist_cidade_m < 57_000  # ~55,7 km em linha reta

    lei = Leitura("2026-09-14T17:00", 20.0, 90.0)  # vento de leste
    monkeypatch.setattr(main, "_cache_vento", CacheVento(60))
    monkeypatch.setattr(main, "_carregar_vento", lambda: [PontoVento(-2.44, -53.81, lei, [lei])])
    r = TestClient(main.app).get("/api/v1/cidades").json()
    por_nome = {c["nome"]: c for c in r["cidades"]}
    assert r["vento_disponivel"] is True and r["focos_ativos_considerados"] == 1
    assert por_nome["Santarém"]["focos_a_caminho"] == 1
    assert 4.5 < por_nome["Santarém"]["primeira_chegada_h"] < 5.5
    assert por_nome["Santarém"]["rotas"][0]["municipio_origem"] == "Monte Alegre"
    assert por_nome["Monte Alegre"]["focos_a_caminho"] == 0  # está a norte, fora do cone


def test_endpoint_qualidade_do_ar(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import main
    from app.clima import qualidade_ar as qa
    from app.clima.vento import CacheVento, Leitura, PontoVento
    from app.fusion.servico import processar_tudo

    with db.sessao() as s:
        s.execute(
            text(
                "INSERT INTO areas (tipo, nome, geom) VALUES "
                "('cidade', 'Santarém', ST_SetSRID(ST_MakePoint(-54.71, -2.44), 4326))"
            )
        )
    agora = datetime.now(UTC)
    _gravar(db, [("viirs_snpp", agora - timedelta(hours=1), -2.44, -53.81, 375.0)])
    with db.sessao() as s:
        processar_tudo(s)

    base = agora.replace(minute=0, second=0, microsecond=0)
    horas = [base + timedelta(hours=i) for i in range(-30, 30)]
    serie = qa.Serie(horas, [8.0 if t <= base else 60.0 for t in horas], [None] * len(horas))
    lei = Leitura("x", 20.0, 90.0)  # vento de leste: fumaça a ~5 h de Santarém
    monkeypatch.setattr(main, "_cache_ar", qa.CacheSeries(3600))
    monkeypatch.setattr(main, "_carregar_ar", lambda pts: [serie] * len(pts))
    monkeypatch.setattr(main, "_cache_vento", CacheVento(60))
    monkeypatch.setattr(main, "_carregar_vento", lambda: [PontoVento(-2.44, -53.81, lei, [lei])])

    r = TestClient(main.app).get("/api/v1/qualidade-ar").json()
    stm = r["cidades"][0]
    por_h = {p["horizonte_h"]: p for p in stm["previsoes"]}
    assert por_h[0]["iqar"]["categoria"] == "boa"
    assert por_h[24]["iqar"]["categoria"] == "ruim"  # média de 24 h a 60 µg/m³
    assert por_h[3]["fumaca_local_ate_aqui"] is False  # chega em ~5 h
    assert por_h[6]["fumaca_local_ate_aqui"] is True
    assert stm["focos_a_caminho"] == 1
    assert r["fonte"].startswith("CAMS")
