"""Testes contra um PostGIS real. Rodam só se TEST_DATABASE_URL estiver definida.

Exemplo: TEST_DATABASE_URL=postgresql+psycopg://boitata:boitata@localhost:5432/boitata_test
O banco precisa existir e estar migrado (alembic upgrade head).
"""

import os
from datetime import UTC, datetime, timedelta

import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL não definida")


@pytest.fixture
def ambiente(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    from app.core.config import get_settings
    from app.db import session

    get_settings.cache_clear()
    session.get_engine.cache_clear()
    session._fabrica.cache_clear()
    with session.sessao() as s:
        from sqlalchemy import text

        s.execute(
            text(
                "TRUNCATE deteccoes, execucoes_coleta, eventos, areas, alertas, envios, contatos, inscricoes_push, dispositivos, sensores, medicoes_ar RESTART IDENTITY CASCADE"
            )
        )
    yield session


def _coletor(deteccoes, erro=None):
    from app.collectors.base import Coletor, DeteccaoBruta, ResultadoColeta

    class Falso(Coletor):
        fonte = "teste"
        intervalo_min = 1

        def coletar(self):
            if erro:
                raise erro
            return ResultadoColeta(
                deteccoes=[DeteccaoBruta("teste", *d) for d in deteccoes],
                cobertura_nuvem_pct=12.5,
            )

    return Falso()


def test_gravacao_idempotente_e_registro_de_execucao(ambiente):
    t = (datetime.now(UTC) - timedelta(hours=1)).replace(microsecond=0)
    coletor = _coletor([(t, -3.5, -55.0), (t, -3.6, -55.1)])
    with ambiente.sessao() as s:
        assert coletor.executar(s) == 2
    with ambiente.sessao() as s:
        assert coletor.executar(s) == 0  # mesma coleta de novo: nada duplicado

    from fastapi.testclient import TestClient

    from app.api.main import app

    cliente = TestClient(app)
    assert cliente.get("/health").json() == {"status": "ok"}

    status = cliente.get("/api/v1/status").json()["fontes"]
    assert status[0]["fonte"] == "teste"
    assert status[0]["ultima_execucao_ok"] is True
    assert status[0]["cobertura_nuvem_pct"] == 12.5

    geo = cliente.get("/api/v1/deteccoes", params={"horas": 6}).json()
    assert len(geo["features"]) == 2
    assert geo["features"][0]["geometry"]["type"] == "Point"


def test_falha_fica_registrada(ambiente):
    coletor = _coletor([], erro=RuntimeError("fonte fora do ar"))
    with ambiente.sessao() as s, pytest.raises(RuntimeError):
        coletor.executar(s)

    from fastapi.testclient import TestClient

    from app.api.main import app

    fonte = TestClient(app).get("/api/v1/status").json()["fontes"][0]
    assert fonte["ultima_execucao_ok"] is False
    assert "fonte fora do ar" in fonte["erro"]
    assert fonte["ultimo_sucesso"] is None
