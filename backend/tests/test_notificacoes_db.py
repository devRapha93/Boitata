"""Alertas de ponta a ponta contra PostGIS real. Rodam só com TEST_DATABASE_URL."""

import os
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL não definida")

SEGREDO = "segredo-de-teste"


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", URL)
    monkeypatch.setenv("SEGREDO_APP", SEGREDO)
    monkeypatch.setenv("TELEGRAM_ADMIN_CHAT_ID", "999")
    monkeypatch.setenv("EQUIPE_CODIGO", "brigada-2027")
    monkeypatch.setenv("BASE_URL", "https://boitata.exemplo")
    for v in ("VAPID_PRIVADA", "VAPID_PUBLICA", "TELEGRAM_BOT_TOKEN", "SMTP_USUARIO"):
        monkeypatch.delenv(v, raising=False)
    from app.core.config import get_settings
    from app.db import session

    get_settings.cache_clear()
    session.get_engine.cache_clear()
    session._fabrica.cache_clear()
    with session.sessao() as s:
        s.execute(
            text(
                "TRUNCATE deteccoes, execucoes_coleta, eventos, areas, alertas, envios, "
                "contatos, inscricoes_push, dispositivos, sensores, medicoes_ar RESTART IDENTITY CASCADE"
            )
        )
        for tipo, d in (("flona", 0.2), ("buffer", 0.3)):
            s.execute(
                text(
                    "INSERT INTO areas (tipo, nome, geom) VALUES (:t, :t, "
                    "ST_Multi(ST_MakeEnvelope(:o, :s, :l, :n, 4326)))"
                ),
                {"t": tipo, "o": -55.0 - d, "s": -3.5 - d, "l": -55.0 + d, "n": -3.5 + d},
            )
        s.execute(
            text(
                "INSERT INTO areas (tipo, nome, geom) VALUES "
                "('cidade', 'Santarém', ST_SetSRID(ST_MakePoint(-54.71, -2.44), 4326)), "
                "('cidade', 'Belterra', ST_SetSRID(ST_MakePoint(-54.94, -2.64), 4326))"
            )
        )
    yield session
    get_settings.cache_clear()


def _settings():
    from app.core.config import get_settings

    return get_settings()


class CanalFalso:
    def __init__(self, nome, falha=None):
        self.nome = nome
        self.falha = falha
        self.enviados = []

    def enviar(self, destino, msg):
        if self.falha:
            raise self.falha
        self.enviados.append((destino, msg))


def _canais(**falhas):
    return {n: CanalFalso(n, falhas.get(n)) for n in ("push", "fcm", "telegram", "email")}


def _contato(s, canal="telegram", destino="111", equipe=False, **prefs):
    from app.db.models import Contato
    from app.notificacoes.preferencias import Preferencias

    c = Contato(
        canal=canal,
        destino=destino,
        status="ativo",
        equipe=equipe,
        preferencias=Preferencias(**prefs).model_dump(),
        consentimento_em=datetime.now(UTC),
        versao_consentimento="t",
    )
    s.add(c)
    s.flush()
    return c


def _inscricao(s, endpoint="https://push.exemplo/1", **prefs):
    from app.db.models import InscricaoPush
    from app.notificacoes.preferencias import Preferencias

    i = InscricaoPush(
        endpoint=endpoint,
        p256dh="p",
        auth="a",
        preferencias=Preferencias(**prefs).model_dump(),
        equipe=False,
        falhas_seguidas=0,
    )
    s.add(i)
    s.flush()
    return i


def _detectar(session, pontos):
    from app.collectors.base import DeteccaoBruta
    from app.db import repositorio
    from app.fusion.servico import processar_tudo

    with session.sessao() as s:
        repositorio.gravar_deteccoes(s, [DeteccaoBruta(*p) for p in pontos])
    with session.sessao() as s:
        return processar_tudo(s)


def _rodar(session, agora=None, **falhas):
    from app.notificacoes import disparador

    agora = agora or datetime.now(UTC)
    canais = _canais(**falhas)
    with session.sessao() as s:
        a = disparador.expandir(s, agora, _settings())
        b = disparador.enviar_pendentes(s, agora, _settings(), canais)
    return a, b, canais


def _sem_silencio():
    return {"silencio": None}


# --- Fusão → alertas → entrega -------------------------------------------------------------


def test_fogo_na_flona_do_preliminar_ao_confirmado(db):
    with db.sessao() as s:
        _contato(s, destino="111", **_sem_silencio())  # público
        _contato(s, destino="222", equipe=True, **_sem_silencio())  # brigada
        _inscricao(s, **_sem_silencio())

    t = datetime.now(UTC) - timedelta(minutes=30)
    r = _detectar(db, [("goes19", t, -3.50, -55.00, 2000.0)])
    assert r.alertas == 1
    _, b, canais = _rodar(db)
    # Preliminar: só a equipe, com os botões
    assert [d for d, _ in canais["telegram"].enviados] == ["222"]
    msg = canais["telegram"].enviados[0][1]
    assert msg.titulo == "Possível foco dentro da FLONA" and msg.botoes_equipe
    assert msg.url.startswith("https://boitata.exemplo/?evento=")
    assert msg.link_gerir.startswith("https://boitata.exemplo/?gerir=")
    assert canais["push"].enviados == []

    # VIIRS confirma: todos recebem, sem botões
    r = _detectar(db, [("viirs_snpp", t + timedelta(minutes=10), -3.501, -55.001, 375.0)])
    assert r.alertas == 1
    _, b, canais = _rodar(db)
    assert sorted(d for d, _ in canais["telegram"].enviados) == ["111", "222"]
    assert len(canais["push"].enviados) == 1
    destino, msg = canais["push"].enviados[0]
    assert destino == {"endpoint": "https://push.exemplo/1", "keys": {"p256dh": "p", "auth": "a"}}
    assert msg.titulo == "Fogo confirmado dentro da FLONA" and msg.prioridade == "alta"
    assert "GOES-19, VIIRS" in msg.corpo and not msg.botoes_equipe

    # Rodar de novo não repete nada
    _, b, canais = _rodar(db)
    assert b.enviados == 0
    _detectar(db, [("viirs_noaa20", t + timedelta(minutes=20), -3.502, -55.0, 375.0)])
    with db.sessao() as s:
        assert s.execute(text("SELECT count(*) FROM alertas")).scalar() == 2


def test_fogo_fora_da_flona_e_do_buffer_nao_gera_alerta(db):
    t = datetime.now(UTC) - timedelta(minutes=30)
    r = _detectar(
        db,
        [("goes19", t, -4.5, -55.0, 2000.0), ("viirs_snpp", t, -4.5, -55.0, 375.0)],
    )
    assert r.eventos_novos == 1 and r.alertas == 0


def test_buffer_confirmado_so_para_quem_escolheu(db):
    with db.sessao() as s:
        _contato(s, destino="111", **_sem_silencio())
        _contato(s, destino="333", tipos=["fogo_buffer"], **_sem_silencio())
    t = datetime.now(UTC) - timedelta(minutes=30)
    _detectar(db, [("viirs_snpp", t, -3.75, -55.0, 375.0)])
    _, _, canais = _rodar(db)
    assert [d for d, _ in canais["telegram"].enviados] == ["333"]
    assert canais["telegram"].enviados[0][1].titulo == "Fogo confirmado perto da FLONA"


# --- Silêncio, teto, validade e falhas -----------------------------------------------------


def _alerta(s, tipo="fumaca", cidade="Santarém", prioridade="normal", horas=6, **kw):
    from app.notificacoes.gerador import inserir

    return inserir(
        s,
        tipo=tipo,
        chave=kw.pop("chave", f"{tipo}:{cidade}:{datetime.now(UTC).timestamp()}"),
        titulo=kw.pop("titulo", "Fumaça a caminho"),
        corpo="corpo",
        url="/",
        valido_ate=kw.pop("valido_ate", datetime.now(UTC) + timedelta(hours=horas)),
        cidade=cidade,
        prioridade=prioridade,
        **kw,
    )


def test_silencio_adia_e_fogo_na_flona_fura_o_silencio(db):
    noite = datetime(2026, 12, 30, 3, 0, tzinfo=UTC)  # meia-noite em Santarém
    with db.sessao() as s:
        _contato(s, destino="111")  # silêncio padrão 22h–6h
        _alerta(s, valido_ate=noite + timedelta(hours=24))
        _alerta(
            s,
            tipo="fogo_flona",
            cidade=None,
            prioridade="alta",
            chave="f1",
            valido_ate=noite + timedelta(hours=24),
        )
    _, b, canais = _rodar(db, agora=noite)
    assert [m.prioridade for _, m in canais["telegram"].enviados] == ["alta"]
    with db.sessao() as s:
        adiado = s.execute(text("SELECT enviar_apos FROM envios WHERE status = 'pendente'")).one()
    assert adiado.enviar_apos == datetime(2026, 12, 30, 9, 0, tzinfo=UTC)  # 6h local
    _, b, canais = _rodar(db, agora=datetime(2026, 12, 30, 9, 1, tzinfo=UTC))
    assert b.enviados == 1


def test_alerta_que_vence_no_silencio_nem_e_agendado(db):
    noite = datetime(2026, 12, 30, 3, 0, tzinfo=UTC)
    with db.sessao() as s:
        _contato(s, destino="111")
        _alerta(s, valido_ate=noite + timedelta(hours=2))
    a, _, _ = _rodar(db, agora=noite)
    assert a.envios_criados == 0


def test_teto_por_hora_suprime_o_excedente_mas_nao_o_urgente(db):
    with db.sessao() as s:
        _contato(s, destino="111", **_sem_silencio())
        for i in range(8):
            _alerta(s, chave=f"x{i}")
        _alerta(s, tipo="fogo_flona", cidade=None, prioridade="alta", chave="urgente")
    _, b, canais = _rodar(db)
    # O urgente sai primeiro e conta no teto: mais 5 normais e o resto é suprimido
    assert (b.enviados, b.suprimidos) == (6, 3)
    assert any(m.prioridade == "alta" for _, m in canais["telegram"].enviados)


def test_falha_passageira_tenta_de_novo_e_permanente_remove(db):
    from app.db.models import Contato, InscricaoPush
    from app.notificacoes.canais import FalhaEnvio

    with db.sessao() as s:
        _contato(s, destino="111", **_sem_silencio())
        _inscricao(s, **_sem_silencio())
        _alerta(s)
    agora = datetime.now(UTC)
    _, b, _ = _rodar(db, agora=agora, telegram=FalhaEnvio("429"), push=FalhaEnvio("410", True))
    assert b.removidos == 1 and b.enviados == 0
    with db.sessao() as s:
        assert s.execute(select(InscricaoPush)).first() is None
        envio = s.execute(text("SELECT status, tentativas, enviar_apos FROM envios")).one()
        assert s.execute(select(Contato)).first() is not None
    assert envio.status == "pendente" and envio.tentativas == 1
    _, b, _ = _rodar(db, agora=envio.enviar_apos)
    assert b.enviados == 1


def test_canal_nao_configurado_falha_sem_travar(db):
    from app.notificacoes import disparador

    with db.sessao() as s:
        _contato(s, canal="email", destino="a@b.com", **_sem_silencio())
        _alerta(s)
    agora = datetime.now(UTC)
    with db.sessao() as s:
        disparador.expandir(s, agora, _settings())
        b = disparador.enviar_pendentes(s, agora, _settings(), {})
    assert b.falhas == 1


def test_fonte_parada_vai_so_para_o_administrador(db):
    from app.notificacoes import gerador

    agora = datetime.now(UTC)
    with db.sessao() as s:
        _contato(s, destino="111", equipe=True, **_sem_silencio())
        s.execute(
            text(
                "INSERT INTO execucoes_coleta (fonte, inicio, sucesso, erro, itens_recebidos, "
                "itens_novos) VALUES ('goes19', :a, true, null, 0, 0), "
                "('goes19', :b, false, 'tempo esgotado', 0, 0), "
                "('inpe', :b, true, null, 0, 0)"
            ),
            {"a": agora - timedelta(hours=3), "b": agora - timedelta(minutes=5)},
        )
        assert gerador.fontes_paradas(s, agora) == 1
        assert gerador.fontes_paradas(s, agora) == 0  # mesma janela de 6 h
    _, b, canais = _rodar(db, agora)
    assert [d for d, _ in canais["telegram"].enviados] == ["999"]
    assert "tempo esgotado" in canais["telegram"].enviados[0][1].corpo


# --- Fumaça e ar ---------------------------------------------------------------------------


def _vento(lat, lon, kmh, de_graus):
    from app.clima.vento import Leitura, PontoVento

    lei = Leitura("2026-12-29T12:00", kmh, de_graus)
    return PontoVento(lat, lon, lei, [lei])


def test_fumaca_avisa_e_depois_normaliza_so_para_quem_recebeu(db):
    from app.notificacoes import gerador

    with db.sessao() as s:
        _contato(s, destino="111", **_sem_silencio())
        _contato(s, destino="444", cidades=["Belterra"], **_sem_silencio())
    t = datetime.now(UTC) - timedelta(minutes=30)
    # Foco confirmado a ~40 km ao sul de Santarém; vento de sul (180°) leva a fumaça para o norte
    _detectar(db, [("viirs_snpp", t, -2.80, -54.71, 375.0)])
    agora = datetime.now(UTC)
    with db.sessao() as s:
        assert gerador.fumaca_cidades(s, agora, [_vento(-2.8, -54.7, 15, 180)]) == 1
        assert gerador.fumaca_cidades(s, agora, [_vento(-2.8, -54.7, 15, 180)]) == 0
        assert gerador.fumaca_cidades(s, agora, []) == 0  # sem vento: não conclui nada
    _, _, canais = _rodar(db, agora)
    assert [d for d, _ in canais["telegram"].enviados] == ["111"]
    msg = canais["telegram"].enviados[0][1]
    assert msg.titulo == "Fumaça a caminho de Santarém" and "cerca de 3 horas" in msg.corpo
    assert msg.url == "https://boitata.exemplo/?cidade=Santar%C3%A9m"

    # O vento vira para norte: a fumaça se afasta. Antes de 30 min não normaliza.
    with db.sessao() as s:
        assert gerador.fumaca_cidades(s, agora, [_vento(-2.8, -54.7, 15, 0)]) == 0
        depois = agora + timedelta(minutes=40)
        assert gerador.fumaca_cidades(s, depois, [_vento(-2.8, -54.7, 15, 0)]) == 1
        assert gerador.fumaca_cidades(s, depois, [_vento(-2.8, -54.7, 15, 0)]) == 0
    _, _, canais = _rodar(db, depois)
    assert [(d, m.titulo) for d, m in canais["telegram"].enviados] == [
        ("111", "Fumaça se afastou de Santarém")
    ]
    assert canais["telegram"].enviados[0][1].tag == "fumaca:Santarém"


def test_ar_ruim_avisa_uma_vez_por_dia_e_normaliza(db):
    from app.clima import qualidade_ar as qa
    from app.clima.fumaca import Cidade
    from app.notificacoes import gerador

    with db.sessao() as s:
        _contato(s, destino="111", **_sem_silencio())
    # Hora real: o banco grava criado_em com now(), e a normalização compara com ela.
    agora = datetime.now(UTC)
    base = agora.replace(minute=0) - timedelta(hours=30)
    horas = [base + timedelta(hours=i) for i in range(80)]

    def serie(valor):
        return qa.Serie(horas, [valor] * 80, [None] * 80)

    stm = Cidade("Santarém", -2.44, -54.71)
    with db.sessao() as s:
        assert gerador.ar_cidades(s, agora, [(stm, serie(60.0))]) == 1
        assert gerador.ar_cidades(s, agora + timedelta(hours=2), [(stm, serie(90.0))]) == 0
    _, _, canais = _rodar(db, agora)
    msg = canais["telegram"].enviados[0][1]
    assert msg.titulo == "Ar previsto ruim em Santarém"
    assert "agora (IQAr 96" in msg.corpo and msg.url.endswith("&aba=ar")

    with db.sessao() as s:
        depois = agora + timedelta(hours=3)
        assert gerador.ar_cidades(s, depois, [(stm, serie(10.0))]) == 1
    _, _, canais = _rodar(db, depois)
    assert canais["telegram"].enviados[0][1].titulo == "Ar volta a níveis aceitáveis em Santarém"


def test_resumo_diario_so_por_email(db):
    from app.notificacoes import gerador

    with db.sessao() as s:
        _contato(s, canal="email", destino="a@b.com", tipos=["resumo"], **_sem_silencio())
        _contato(s, destino="111", tipos=["resumo", "fogo_flona"], **_sem_silencio())
    agora = datetime.now(UTC)
    with db.sessao() as s:
        assert gerador.resumo_diario(s, agora) == 1
        assert gerador.resumo_diario(s, agora) == 0
    _, _, canais = _rodar(db, agora)
    assert [d for d, _ in canais["email"].enviados] == ["a@b.com"]
    assert canais["telegram"].enviados == []
    assert "Nenhum foco" in canais["email"].enviados[0][1].corpo


# --- Bot do Telegram -----------------------------------------------------------------------


class TelegramFalso:
    def __init__(self):
        self.textos = []
        self.chamadas = []

    def texto(self, chat_id, texto):
        self.textos.append((str(chat_id), texto))

    def chamar(self, metodo, **p):
        self.chamadas.append((metodo, p))
        return {}


def _update(texto, chat=555):
    return {"message": {"text": texto, "chat": {"id": chat, "type": "private"}}}


def test_bot_liga_pelo_link_substitui_cadastro_antigo_e_cancela(db):
    from app.db.models import Contato
    from app.notificacoes import tokens
    from app.notificacoes.bot import processar_update

    with db.sessao() as s:
        antigo = _contato(s, destino="555")
        novo = _contato(s, destino=None, cidades=["Belterra"])
        novo.status, novo.nome = "pendente", "Ana"
        ids = (antigo.id, novo.id)
    codigo = tokens.gerar(SEGREDO, tokens.TELEGRAM, ids[1], validade_s=3600)
    tg = TelegramFalso()
    with db.sessao() as s:
        processar_update(s, _update(f"/start {codigo}"), tg, _settings())
    assert "Pronto, Ana!" in tg.textos[0][1] and "Belterra" in tg.textos[0][1]
    with db.sessao() as s:
        assert s.get(Contato, ids[0]) is None
        c = s.get(Contato, ids[1])
        assert (c.destino, c.status) == ("555", "ativo")

    with db.sessao() as s:
        processar_update(s, _update(f"/start {codigo}x"), tg, _settings())
        processar_update(s, _update("/preferencias"), tg, _settings())
        processar_update(s, _update("/id"), tg, _settings())
        processar_update(s, _update("/parar"), tg, _settings())
        processar_update(s, _update("/parar"), tg, _settings())
    respostas = [t for _, t in tg.textos[1:]]
    assert "venceu ou já foi usado" in respostas[0]
    assert "https://boitata.exemplo/?gerir=" in respostas[1]
    assert "<code>555</code>" in respostas[2]
    assert "não vai mais receber" in respostas[3] and "não está recebendo" in respostas[4]


def test_bot_botoes_so_para_equipe(db):
    from app.notificacoes.bot import processar_update

    t = datetime.now(UTC) - timedelta(minutes=30)
    _detectar(db, [("goes19", t, -3.50, -55.00, 2000.0)])
    with db.sessao() as s:
        _contato(s, destino="555", equipe=True)
        _contato(s, destino="666")
        ev = s.execute(text("SELECT id FROM eventos")).scalar()

    def clique(chat):
        return {
            "callback_query": {
                "id": "cb",
                "data": f"ev:descartado:{ev}",
                "message": {"message_id": 1, "chat": {"id": chat}},
            }
        }

    tg = TelegramFalso()
    with db.sessao() as s:
        processar_update(s, clique(666), tg, _settings())
        assert s.execute(text("SELECT status FROM eventos")).scalar() == "preliminar"
        processar_update(s, clique(555), tg, _settings())
        assert s.execute(text("SELECT status FROM eventos")).scalar() == "descartado"
    respostas = [p["text"] for m, p in tg.chamadas if m == "answerCallbackQuery"]
    assert respostas == ["Só a equipe pode marcar focos.", "Foco marcado como descartado."]
    # A fusão respeita a marcação manual
    _detectar(db, [("viirs_snpp", t + timedelta(minutes=5), -3.501, -55.0, 375.0)])
    with db.sessao() as s:
        assert s.execute(text("SELECT status FROM eventos")).scalar() == "descartado"


# --- Rotas da API --------------------------------------------------------------------------


@pytest.fixture
def api(db, monkeypatch):
    from fastapi.testclient import TestClient

    from app.api import alertas
    from app.api.main import app

    alertas.limitador.limpar()
    monkeypatch.setenv("VAPID_PRIVADA", "x")
    monkeypatch.setenv("VAPID_PUBLICA", "BPub")
    monkeypatch.setenv("SMTP_USUARIO", "u")
    monkeypatch.setenv("SMTP_SENHA", "p")
    monkeypatch.setenv("EMAIL_REMETENTE", "a@b.com")
    from app.core.config import get_settings

    get_settings.cache_clear()
    emails = []

    class EmailFalso:
        def __init__(self, s):
            pass

        def enviar_bruto(self, para, assunto, texto, html, cancelar=None):
            emails.append({"para": para, "assunto": assunto, "texto": texto, "cancelar": cancelar})

    monkeypatch.setattr(alertas, "EmailCanal", EmailFalso)
    monkeypatch.setattr(alertas, "usuario_do_bot", lambda s: "BoitataTesteBot")
    return TestClient(app), emails


def _corpo_push(endpoint="https://push.exemplo/abc", **extra):
    return {"inscricao": {"endpoint": endpoint, "keys": {"p256dh": "p", "auth": "a"}}, **extra}


def test_api_config_e_estaticos(api):
    cliente, _ = api
    c = cliente.get("/api/v1/alertas/config").json()
    assert c["push"] == {"disponivel": True, "chave_publica": "BPub"}
    assert c["telegram"] == {"disponivel": True, "bot": "BoitataTesteBot"}
    assert c["email"]["disponivel"] and c["equipe"]
    assert c["cidades"] == ["Belterra", "Santarém"]
    sw = cliente.get("/sw.js")
    assert sw.status_code == 200 and "javascript" in sw.headers["content-type"]
    assert sw.headers["cache-control"] == "no-cache"
    assert cliente.get("/manifest.webmanifest").json()["short_name"] == "Boitatá"
    assert cliente.get("/icone-192.png").headers["content-type"] == "image/png"
    assert cliente.get("/health").json() == {"status": "ok"}
    assert cliente.get("/nada.js").status_code == 404


def test_api_inscricao_do_navegador(api):
    cliente, _ = api
    r = cliente.post("/api/v1/push/inscricoes", json=_corpo_push())
    assert r.status_code == 200 and r.json()["inscrito"] and not r.json()["equipe"]
    # Mesmo endpoint de novo atualiza em vez de duplicar; código de equipe certo marca equipe
    r = cliente.post(
        "/api/v1/push/inscricoes",
        json=_corpo_push(codigo_equipe="brigada-2027", preferencias={"tipos": ["ar"]}),
    )
    assert r.json()["equipe"] and r.json()["preferencias"]["tipos"] == ["ar"]
    errado = cliente.post("/api/v1/push/inscricoes", json=_corpo_push(codigo_equipe="chute"))
    assert errado.status_code == 400
    assert (
        cliente.post("/api/v1/push/inscricoes", json=_corpo_push("http://inseguro")).status_code
        == 422
    )

    ep = {"endpoint": "https://push.exemplo/abc"}
    r = cliente.patch(
        "/api/v1/push/inscricoes",
        json={**ep, "preferencias": {"cidades": ["Belterra"], "silencio": None}},
    )
    assert r.json()["preferencias"]["cidades"] == ["Belterra"]
    assert r.json()["preferencias"]["silencio"] is None
    assert cliente.post("/api/v1/push/inscricoes/consultar", json=ep).json()["inscrito"]
    assert cliente.post("/api/v1/push/inscricoes/cancelar", json=ep).json() == {"inscrito": False}
    assert not cliente.post("/api/v1/push/inscricoes/consultar", json=ep).json()["inscrito"]


def test_api_email_confirmacao_preferencias_e_cancelamento(api):
    cliente, emails = api
    pedido = {
        "canal": "email",
        "email": " Pessoa@Exemplo.com ",
        "nome": "Pessoa",
        "consentimento": True,
        "preferencias": {"tipos": ["ar", "resumo"], "cidades": ["Santarém"]},
    }
    assert (
        cliente.post("/api/v1/contatos", json={**pedido, "consentimento": False}).status_code == 422
    )
    assert (
        cliente.post("/api/v1/contatos", json={**pedido, "email": "sem-arroba"}).status_code == 422
    )
    r = cliente.post("/api/v1/contatos", json=pedido)
    assert r.status_code == 200 and "confirmar" in r.json()["mensagem"]
    assert emails[-1]["para"] == "pessoa@exemplo.com"
    link = emails[-1]["texto"].split("\n\n")[1]
    assert link.startswith("https://boitata.exemplo/api/v1/contatos/confirmar?token=")

    r = cliente.get(link.replace("https://boitata.exemplo", ""), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/?alertas=confirmado&gerir=")
    gerir = r.headers["location"].split("gerir=")[1]
    ruim = cliente.get("/api/v1/contatos/confirmar?token=1_0_abc", follow_redirects=False)
    assert ruim.headers["location"] == "/?alertas=link-invalido"

    # Já ativo: pedido repetido manda o link de gerir, sem revelar nada na resposta
    r2 = cliente.post("/api/v1/contatos", json=pedido)
    assert r2.json()["mensagem"].startswith("Se o endereço")
    assert emails[-1]["assunto"] == "Seus alertas do Boitatá" and emails[-1]["cancelar"]

    v = cliente.get(f"/api/v1/contatos/preferencias?token={gerir}").json()
    assert v["destino"] == "pe••••@exemplo.com" and v["status"] == "ativo"
    v = cliente.patch(
        f"/api/v1/contatos/preferencias?token={gerir}", json={"preferencias": {"tipos": ["fumaca"]}}
    ).json()
    assert v["preferencias"]["tipos"] == ["fumaca"]
    assert cliente.get("/api/v1/contatos/preferencias?token=1_0_x").status_code == 400

    # GET de cancelamento só leva à página; POST cancela e apaga
    r = cliente.get(f"/api/v1/contatos/cancelar?token={gerir}", follow_redirects=False)
    assert r.headers["location"] == f"/?gerir={gerir}"
    assert cliente.post(f"/api/v1/contatos/cancelar?token={gerir}").json() == {"cancelado": True}
    assert cliente.post(f"/api/v1/contatos/cancelar?token={gerir}").json() == {"cancelado": True}
    assert cliente.get(f"/api/v1/contatos/preferencias?token={gerir}").status_code == 404


def test_api_telegram_devolve_link_do_bot(api):
    from app.notificacoes import tokens

    cliente, _ = api
    r = cliente.post(
        "/api/v1/contatos",
        json={"canal": "telegram", "consentimento": True, "codigo_equipe": "brigada-2027"},
    )
    link = r.json()["link"]
    assert link.startswith("https://t.me/BoitataTesteBot?start=")
    contato_id = tokens.verificar(SEGREDO, tokens.TELEGRAM, link.split("start=")[1])
    from app.db.models import Contato

    with __import__("app.db.session", fromlist=["sessao"]).sessao() as s:
        c = s.get(Contato, contato_id)
        assert (c.status, c.destino, c.equipe) == ("pendente", None, True)


def test_api_limite_por_ip(api):
    cliente, _ = api
    pedido = {"canal": "telegram", "consentimento": True}
    codigos = [cliente.post("/api/v1/contatos", json=pedido).status_code for _ in range(6)]
    assert codigos == [200] * 5 + [429]


# --- App (celulares) -----------------------------------------------------------------------

TOKEN_APP = "fcm-token-de-teste-" + "x" * 40


def test_api_dispositivo_inscreve_atualiza_e_cancela(api):
    cliente, _ = api
    corpo = {"token": TOKEN_APP, "plataforma": "android", "versao_app": "1.0.0"}
    r = cliente.post("/api/v1/dispositivos", json=corpo)
    assert r.status_code == 200 and r.json()["inscrito"] and not r.json()["equipe"]
    r = cliente.post(
        "/api/v1/dispositivos",
        json={**corpo, "codigo_equipe": "brigada-2027", "preferencias": {"cidades": ["Belterra"]}},
    )
    assert r.json()["equipe"] and r.json()["preferencias"]["cidades"] == ["Belterra"]
    assert (
        cliente.post("/api/v1/dispositivos", json={**corpo, "plataforma": "web"}).status_code == 422
    )
    assert cliente.post("/api/v1/dispositivos", json={**corpo, "token": "curto"}).status_code == 422

    t = {"token": TOKEN_APP}
    r = cliente.patch("/api/v1/dispositivos", json={**t, "preferencias": {"tipos": ["ar"]}})
    assert r.json()["preferencias"]["tipos"] == ["ar"]
    assert cliente.post("/api/v1/dispositivos/consultar", json=t).json()["inscrito"]
    # Sem conta de serviço do Firebase, o teste de envio explica o que falta
    assert cliente.post("/api/v1/dispositivos/teste", json=t).status_code == 503
    assert cliente.post("/api/v1/dispositivos/cancelar", json=t).json() == {"inscrito": False}
    assert not cliente.post("/api/v1/dispositivos/consultar", json=t).json()["inscrito"]
    assert cliente.patch("/api/v1/dispositivos", json={**t, "preferencias": {}}).status_code == 404
    assert cliente.get("/api/v1/alertas/config").json()["app"] == {"disponivel": False}


def test_alerta_chega_ao_celular_e_token_morto_sai(db):
    from app.db.models import Dispositivo
    from app.notificacoes.canais import FalhaEnvio
    from app.notificacoes.preferencias import Preferencias

    with db.sessao() as s:
        s.add(
            Dispositivo(
                token=TOKEN_APP,
                plataforma="android",
                preferencias=Preferencias(silencio=None).model_dump(),
                equipe=False,
                falhas_seguidas=0,
            )
        )
        _alerta(s)
    _, b, canais = _rodar(db)
    assert b.enviados == 1
    destino, msg = canais["fcm"].enviados[0]
    assert destino == TOKEN_APP and msg.extra["caminho"] == "/"

    with db.sessao() as s:
        _alerta(s, chave="outro")
    _, b, _ = _rodar(db, fcm=FalhaEnvio("UNREGISTERED", permanente=True))
    assert b.removidos == 1
    with db.sessao() as s:
        assert s.execute(select(Dispositivo)).first() is None


def _celular(s, **prefs):
    from app.db.models import Dispositivo
    from app.notificacoes.preferencias import Preferencias

    s.add(
        Dispositivo(
            token=TOKEN_APP,
            plataforma="ios",
            preferencias=Preferencias(**prefs).model_dump(),
            equipe=False,
            falhas_seguidas=0,
        )
    )


def test_normalizacao_chega_ao_celular_que_recebeu_o_aviso(db):
    with db.sessao() as s:
        _celular(s, silencio=None)
        original = _alerta(s, chave="fumaca-1")
    _rodar(db)
    with db.sessao() as s:
        _alerta(s, tipo="fumaca_ok", chave="ok-1", relacionado_id=original, titulo="Se afastou")
    _, b, canais = _rodar(db)
    assert [m.titulo for _, m in canais["fcm"].enviados] == ["Se afastou"]


def test_aviso_retido_no_silencio_e_descartado_se_a_situacao_normaliza(db):
    noite = datetime(2026, 12, 30, 3, 0, tzinfo=UTC)  # meia-noite em Santarém
    with db.sessao() as s:
        _celular(s)  # silêncio padrão 22h às 6h
        original = _alerta(s, chave="fumaca-1", valido_ate=noite + timedelta(hours=8))
    a, b, _ = _rodar(db, agora=noite)
    assert (a.envios_criados, b.enviados) == (1, 0)  # retido até as 6h
    with db.sessao() as s:
        _alerta(
            s,
            tipo="fumaca_ok",
            chave="ok-1",
            relacionado_id=original,
            valido_ate=noite + timedelta(hours=12),
        )
    _, b, canais = _rodar(db, agora=datetime(2026, 12, 30, 9, 5, tzinfo=UTC))
    assert b.enviados == 0 and canais["fcm"].enviados == []
    with db.sessao() as s:
        assert s.execute(text("SELECT status FROM envios")).scalar() == "suprimido"


def test_api_evento_por_id(api):
    cliente, _ = api
    t = datetime.now(UTC) - timedelta(minutes=30)
    _detectar(
        __import__("app.db.session", fromlist=["sessao"]),
        [("viirs_snpp", t, -3.50, -55.00, 375.0)],
    )
    lista = cliente.get("/api/v1/eventos").json()["features"]
    um = cliente.get(f"/api/v1/eventos/{lista[0]['properties']['id']}").json()
    assert um == lista[0]
    assert um["properties"]["zona"] == "flona" and um["geometry"]["type"] == "Point"
    assert cliente.get("/api/v1/eventos/999999").status_code == 404
