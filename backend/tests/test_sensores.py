"""Sensores PurpleAir e combinação medição + modelo (sem banco)."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.clima import qualidade_ar as qa
from app.sensores.purpleair import ClientePurpleAir, LeituraPA, correcao_epa, qc_canais

# --- Correção da EPA -----------------------------------------------------------------------


def test_correcao_epa_valores_conhecidos():
    # Faixa principal: 0,786 x PA - 0,0862 x UR + 5,75
    assert correcao_epa(100, 50) == pytest.approx(80.0, abs=0.1)
    # Ar limpo e úmido: corrige para baixo
    assert correcao_epa(10, 80) == pytest.approx(0.524 * 10 - 0.0862 * 80 + 5.75, abs=0.1)
    # Fumaça muito densa: ramo quadrático
    assert correcao_epa(400, 40) == pytest.approx(2.966 + 0.69 * 400 + 8.84e-4 * 400**2, abs=0.1)


@pytest.mark.parametrize("limite", [30, 50, 210, 260])
@pytest.mark.parametrize("umidade", [20, 60, 95])
def test_correcao_epa_continua_nas_trocas_de_formula(limite, umidade):
    antes = correcao_epa(limite - 1e-6, umidade)
    depois = correcao_epa(limite + 1e-6, umidade)
    assert abs(antes - depois) <= 0.15


def test_correcao_epa_nunca_negativa_e_sem_umidade():
    assert correcao_epa(0, 100) == 0.0
    assert correcao_epa(-5, 50) == correcao_epa(0, 50) == 1.4  # PA negativo vira 0
    assert correcao_epa(100, None) == correcao_epa(100, 50)


@pytest.mark.parametrize(
    ("a", "b", "aceito"),
    [
        (10.0, 11.0, True),
        (1.0, 4.0, True),  # diferença relativa alta, mas só 3 µg/m³
        (10.0, 30.0, False),  # 20 µg/m³ e 100%
        (200.0, 260.0, True),  # 60 µg/m³, mas só 26%
        (None, 10.0, False),
    ],
)
def test_qc_canais(a, b, aceito):
    media, motivo = qc_canais(a, b)
    assert (media is not None) is aceito
    assert (motivo is None) is aceito


def test_leitura_reprovada_nao_tem_pm25():
    t = datetime(2026, 12, 29, tzinfo=UTC)
    assert LeituraPA(1, t, 10.0, 30.0, 70.0).pm25 is None
    assert LeituraPA(1, t, 100.0, 102.0, 50.0).pm25 == pytest.approx(80.8, abs=0.2)


# --- Cliente da API ------------------------------------------------------------------------


def _cliente(resposta: dict, status: int = 200, pedidos: list | None = None) -> ClientePurpleAir:
    def tratar(req: httpx.Request) -> httpx.Response:
        if pedidos is not None:
            pedidos.append(req)
        return httpx.Response(status, json=resposta)

    return ClientePurpleAir("CHAVE", httpx.Client(transport=httpx.MockTransport(tratar)))


def test_descobrir_sensores_externos_na_regiao():
    pedidos: list = []
    c = _cliente(
        {
            "fields": [
                "sensor_index",
                "name",
                "latitude",
                "longitude",
                "last_seen",
                "location_type",
            ],
            "data": [
                [128999, "Santarém (IPAM)", -2.43, -54.72, 1798560000, 0],
                [5, None, -2.0, -54.0, None, 0],
                ["x", "lixo", None, None, None, 0],
            ],
        },
        pedidos=pedidos,
    )
    achados = c.descobrir(-56.6, -6.0, -51.5, 1.2)
    assert [s.indice for s in achados] == [128999, 5]
    assert achados[0].nome == "Santarém (IPAM)" and achados[1].nome == "PurpleAir 5"
    q = pedidos[0].url.params
    assert pedidos[0].headers["X-API-Key"] == "CHAVE"
    assert (q["nwlng"], q["nwlat"], q["selng"], q["selat"]) == ("-56.6", "1.2", "-51.5", "-6.0")
    assert q["location_type"] == "0"


def test_ler_e_erros_da_api():
    pedidos: list = []
    c = _cliente(
        {
            "fields": ["sensor_index", "pm2.5_cf_1_a", "pm2.5_cf_1_b", "humidity", "last_seen"],
            "data": [[128999, 160.2, 158.4, 61, 1798560000]],
        },
        pedidos=pedidos,
    )
    (leitura,) = c.ler([128999, 7])
    assert leitura.indice == 128999 and leitura.umidade == 61 and leitura.pm25 is not None
    assert pedidos[0].url.params["show_only"] == "128999,7"
    assert c.ler([]) == []
    with pytest.raises(PermissionError):
        _cliente({}, 403).ler([1])
    with pytest.raises(RuntimeError, match="pontos"):
        _cliente({}, 402).ler([1])


# --- Combinação com o modelo ---------------------------------------------------------------

AGORA = datetime(2026, 12, 29, 17, 20, tzinfo=UTC)
BASE = AGORA.replace(minute=0)


def _serie(valor=20.0, n=60):
    horas = [BASE - timedelta(hours=30) + timedelta(hours=i) for i in range(n)]
    return qa.Serie(horas, [valor] * n, [None] * n)


def test_fator_medido_e_mediana_e_limitado():
    s = _serie(20.0)
    medidas = {BASE - timedelta(hours=h): v for h, v in enumerate([100, 120, 80, 60, 1000])}
    assert qa.fator_medido(s, medidas, AGORA) == (5.0, 5)  # mediana 100/20
    assert qa.fator_medido(s, {BASE: 100.0, BASE - timedelta(hours=1): 90.0}, AGORA) is None
    exagero = {BASE - timedelta(hours=h): 10_000.0 for h in range(4)}
    assert qa.fator_medido(s, exagero, AGORA) == (8.0, 4)  # teto contra sensor com defeito


def test_combinar_usa_medicao_corrige_passado_e_decai_no_futuro():
    s = _serie(20.0)
    medidas = {BASE - timedelta(hours=1): 110.0}
    comb, usadas = qa.combinar(
        s, AGORA, medidas, fator=5.0, medida_atual=(BASE - timedelta(hours=1), 110.0)
    )
    v = dict(zip(comb.horas, comb.pm25, strict=True))
    assert v[BASE - timedelta(hours=1)] == 110.0  # medido
    assert v[BASE] == 110.0  # hora atual sem leitura: persiste a última (até 2 h)
    assert v[BASE - timedelta(hours=5)] == 100.0  # passado sem medição: modelo x fator
    assert v[BASE + timedelta(hours=12)] == pytest.approx(20 * (1 + 4 * 0.3679), abs=0.2)
    assert v[BASE + timedelta(hours=24)] < v[BASE + timedelta(hours=12)]
    assert usadas == {BASE - timedelta(hours=1), BASE}


def test_prever_marca_a_base_de_cada_horizonte():
    s = _serie(20.0)
    comb, usadas = qa.combinar(s, AGORA, {BASE: 90.0}, fator=3.0)
    p = qa.prever(comb, AGORA, medidas=usadas, ajustado=True)
    assert [x.base for x in p] == ["medicao"] + ["modelo_ajustado"] * 4
    assert p[0].pm25 == 90.0
    assert [x.base for x in qa.prever(s, AGORA)] == ["modelo"] * 5


def test_sem_medicao_combinar_nao_muda_nada():
    s = _serie(20.0)
    comb, usadas = qa.combinar(s, AGORA)
    assert comb.pm25 == s.pm25 and usadas == frozenset()


def test_pico_medido_agora_persiste_nas_primeiras_horas():
    s = _serie(20.0)
    medidas = {BASE - timedelta(hours=h): 40.0 for h in range(1, 12)} | {BASE: 160.0}
    fator, _ = qa.fator_medido(s, medidas, AGORA)
    comb, usadas = qa.combinar(s, AGORA, medidas, fator)
    v = dict(zip(comb.horas, comb.pm25, strict=True))
    assert fator == 2.0  # mediana: o pico não distorce o ajuste de longo prazo
    assert v[BASE + timedelta(hours=3)] > 60  # mas a fumaça de agora não some em 3 h
    assert (
        v[BASE + timedelta(hours=3)] > v[BASE + timedelta(hours=6)] > v[BASE + timedelta(hours=12)]
    )
    assert v[BASE + timedelta(hours=24)] < 30  # e em 24 h vale quase só o modelo
