"""Regras puras das notificações: links assinados, preferências, silêncio e canais."""

import base64
import json
import os
import smtplib
from datetime import UTC, datetime

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from app.core.config import Settings
from app.notificacoes import tokens
from app.notificacoes.canais import EmailCanal, FalhaEnvio, Mensagem, TelegramCanal, WebPushCanal
from app.notificacoes.preferencias import Preferencias, Silencio, fim_do_silencio, recebe

SEGREDO = "segredo-de-teste"


# --- Links assinados -----------------------------------------------------------------------


def test_token_ida_e_volta():
    t = tokens.gerar(SEGREDO, tokens.GERIR, 42)
    assert tokens.verificar(SEGREDO, tokens.GERIR, t) == 42


def test_token_nao_serve_para_outra_finalidade_nem_outro_segredo():
    t = tokens.gerar(SEGREDO, tokens.GERIR, 42)
    with pytest.raises(tokens.TokenInvalido):
        tokens.verificar(SEGREDO, tokens.CONFIRMAR, t)
    with pytest.raises(tokens.TokenInvalido):
        tokens.verificar("outro", tokens.GERIR, t)


def test_token_adulterado_e_vencido():
    t = tokens.gerar(SEGREDO, tokens.CONFIRMAR, 7, validade_s=60)
    id_, exp, ass = t.split("_")
    with pytest.raises(tokens.TokenInvalido):
        tokens.verificar(SEGREDO, tokens.CONFIRMAR, f"8_{exp}_{ass}")
    with pytest.raises(tokens.TokenInvalido, match="vencido"):
        tokens.verificar(SEGREDO, tokens.CONFIRMAR, t, agora=int(exp) + 1)
    with pytest.raises(tokens.TokenInvalido):
        tokens.verificar(SEGREDO, tokens.CONFIRMAR, "lixo")


def test_token_cabe_no_start_do_telegram():
    t = tokens.gerar(SEGREDO, tokens.TELEGRAM, 123456, validade_s=86400)
    assert len(t) <= 64 and all(c.isalnum() or c in "_-" for c in t)


def test_sem_segredo_nao_gera():
    with pytest.raises(tokens.TokenInvalido):
        tokens.gerar("", tokens.GERIR, 1)


# --- Preferências --------------------------------------------------------------------------


def test_preferencias_padrao():
    p = Preferencias()
    assert p.tipos == ["fogo_flona", "fumaca", "ar"]
    assert p.cidades == ["Santarém"]
    assert (p.silencio.inicio, p.silencio.fim) == (22, 6)


def test_preferencias_limpam_repeticoes_e_rejeitam_tipo_desconhecido():
    p = Preferencias(tipos=["ar", "fogo_flona", "ar"], cidades=[" Belterra ", "Belterra", ""])
    assert p.tipos == ["fogo_flona", "ar"] and p.cidades == ["Belterra"]
    with pytest.raises(ValueError):
        Preferencias(tipos=["tudo"])


@pytest.mark.parametrize(
    ("tipo", "cidade", "equipe", "canal", "esperado"),
    [
        ("fogo_flona", None, False, "push", True),
        ("fogo_buffer", None, False, "push", False),  # não escolheu
        ("fogo_preliminar", None, False, "telegram", False),  # só equipe
        ("fogo_preliminar", None, True, "telegram", True),
        ("fumaca", "Santarém", False, "push", True),
        ("fumaca", "Belterra", False, "push", False),  # outra cidade
        ("ar", "Santarém", False, "email", True),
        ("resumo", None, False, "email", False),  # não escolheu
        ("fonte_parada", None, True, "telegram", False),  # só administrador
        ("fumaca_ok", "Santarém", False, "push", False),  # só quem recebeu o original
        ("desconhecido", None, True, "push", False),
    ],
)
def test_quem_recebe(tipo, cidade, equipe, canal, esperado):
    assert recebe(tipo, cidade, Preferencias(), equipe, canal) is esperado


def test_resumo_so_por_email():
    p = Preferencias(tipos=["resumo"])
    assert recebe("resumo", None, p, False, "email")
    assert not recebe("resumo", None, p, False, "push")


def _utc(h, m=0, dia=29):
    # Santarém = UTC-3
    return datetime(2026, 12, dia, h, m, tzinfo=UTC)


def test_silencio_atravessando_a_meia_noite():
    s = Silencio(inicio=22, fim=6)
    fuso = "America/Santarem"
    assert fim_do_silencio(_utc(20), s, fuso) is None  # 17h local
    assert fim_do_silencio(_utc(2, dia=30), s, fuso) == _utc(9, dia=30)  # 23h local → 6h
    assert fim_do_silencio(_utc(6, dia=30), s, fuso) == _utc(9, dia=30)  # 3h local → 6h
    assert fim_do_silencio(_utc(9, dia=30), s, fuso) is None  # 6h local: acabou


def test_silencio_no_mesmo_dia_e_desligado():
    fuso = "America/Santarem"
    assert fim_do_silencio(_utc(16), Silencio(inicio=12, fim=14), fuso) == _utc(17)
    assert fim_do_silencio(_utc(16), None, fuso) is None
    assert fim_do_silencio(_utc(16), Silencio(inicio=5, fim=5), fuso) is None


# --- Canais --------------------------------------------------------------------------------


def _msg(**kw):
    base = {
        "titulo": "Fogo <confirmado>",
        "corpo": "A & B",
        "url": "http://x/?evento=1",
        "tag": "t",
    }
    return Mensagem(**{**base, **kw})


def test_telegram_escapa_html_e_poe_botoes_so_para_equipe():
    enviados = []

    class Cliente:
        def post(self, url, json):
            enviados.append((url, json))

            class R:
                def json(self):
                    return {"ok": True, "result": {}}

            return R()

    tg = TelegramCanal("TOKEN", Cliente())
    tg.enviar("99", _msg(link_gerir="http://x/?gerir=abc"))
    url, corpo = enviados[0]
    assert url.endswith("/botTOKEN/sendMessage")
    assert "Fogo &lt;confirmado&gt;" in corpo["text"] and "A &amp; B" in corpo["text"]
    assert "Mudar alertas" in corpo["text"] and "reply_markup" not in corpo

    tg.enviar("99", _msg(evento_id=5, botoes_equipe=True))
    botoes = enviados[1][1]["reply_markup"]["inline_keyboard"][0]
    assert [b["callback_data"] for b in botoes] == ["ev:em_combate:5", "ev:descartado:5"]


@pytest.mark.parametrize(
    ("resposta", "permanente"),
    [
        ({"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked"}, True),
        ({"ok": False, "error_code": 400, "description": "Bad Request: chat not found"}, True),
        ({"ok": False, "error_code": 429, "description": "Too Many Requests"}, False),
    ],
)
def test_telegram_erros(resposta, permanente):
    class Cliente:
        def post(self, url, json):
            class R:
                def json(self):
                    return resposta

            return R()

    with pytest.raises(FalhaEnvio) as exc:
        TelegramCanal("T", Cliente()).enviar("1", _msg())
    assert exc.value.permanente is permanente


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _chaves_vapid():
    k = ec.generate_private_key(ec.SECP256R1())
    priv = _b64(k.private_numbers().private_value.to_bytes(32, "big"))
    pub = _b64(
        k.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    return priv, pub


def _inscricao_navegador():
    k = ec.generate_private_key(ec.SECP256R1())
    p256 = _b64(
        k.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
    )
    return {
        "endpoint": "https://fcm.googleapis.com/fcm/send/abc",
        "keys": {"p256dh": p256, "auth": _b64(os.urandom(16))},
    }


class SessaoHttp:
    def __init__(self, status=201):
        self.status = status
        self.pedidos = []

    def post(self, url, data=None, headers=None, timeout=None):
        self.pedidos.append((url, data, headers))
        status = self.status

        class R:
            status_code = status
            text = ""
            headers = {}
            reason = "x"

        return R()


def test_web_push_criptografa_e_assina():
    priv, pub = _chaves_vapid()
    s = Settings(vapid_privada=priv, vapid_publica=pub, _env_file=None)
    http = SessaoHttp()
    WebPushCanal(s, http).enviar(_inscricao_navegador(), _msg(prioridade="alta", ttl_s=300))
    url, dados, cab = http.pedidos[0]
    assert url == "https://fcm.googleapis.com/fcm/send/abc"
    assert cab["urgency"] == "high" and cab["ttl"] == "300"
    assert cab["authorization"].startswith("vapid t=") and pub in cab["authorization"]
    assert b"Fogo" not in dados  # vai criptografado


@pytest.mark.parametrize(("status", "permanente"), [(410, True), (404, True), (500, False)])
def test_web_push_inscricao_expirada(status, permanente):
    priv, pub = _chaves_vapid()
    s = Settings(vapid_privada=priv, vapid_publica=pub, _env_file=None)
    with pytest.raises(FalhaEnvio) as exc:
        WebPushCanal(s, SessaoHttp(status)).enviar(_inscricao_navegador(), _msg())
    assert exc.value.permanente is permanente


class SmtpFalso:
    enviados: list = []

    def __init__(self, recusar=False):
        self.recusar = recusar

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        pass

    def login(self, u, s):
        self.credenciais = (u, s)

    def send_message(self, m):
        if self.recusar:
            raise smtplib.SMTPRecipientsRefused({})
        SmtpFalso.enviados.append(m)


def test_email_tem_texto_html_e_cancelamento_em_um_clique():
    SmtpFalso.enviados = []
    s = Settings(
        smtp_usuario="u", smtp_senha="p", email_remetente="Boitatá <a@b.com>", _env_file=None
    )
    msg = _msg(link_gerir="http://x/?gerir=t")
    msg.extra["link_cancelar"] = "http://x/api/v1/contatos/cancelar?token=t"
    EmailCanal(s, SmtpFalso).enviar("pessoa@exemplo.com", msg)
    m = SmtpFalso.enviados[0]
    assert m["To"] == "pessoa@exemplo.com" and m["Subject"] == "Fogo <confirmado>"
    assert m["List-Unsubscribe"] == "<http://x/api/v1/contatos/cancelar?token=t>"
    assert m["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    html = m.get_body(("html",)).get_content()
    assert "Fogo &lt;confirmado&gt;" in html and "Mudar ou cancelar" in html
    assert "Ver no mapa: http://x/?evento=1" in m.get_body(("plain",)).get_content()


def test_email_recusado_e_permanente():
    s = Settings(smtp_usuario="u", smtp_senha="p", email_remetente="a@b.com", _env_file=None)
    with pytest.raises(FalhaEnvio) as exc:
        EmailCanal(s, lambda: SmtpFalso(recusar=True)).enviar("x@y.com", _msg())
    assert exc.value.permanente


def test_payload_do_push_em_json():
    priv, pub = _chaves_vapid()
    s = Settings(vapid_privada=priv, vapid_publica=pub, _env_file=None)
    capturado = {}

    import pywebpush

    original = pywebpush.webpush

    def falso(**kw):
        capturado.update(kw)

    pywebpush.webpush = falso
    try:
        WebPushCanal(s).enviar({"endpoint": "https://x"}, _msg())
    finally:
        pywebpush.webpush = original
    assert json.loads(capturado["data"]) == {
        "titulo": "Fogo <confirmado>",
        "corpo": "A & B",
        "url": "http://x/?evento=1",
        "tag": "t",
        "prioridade": "normal",
    }


# --- App (FCM) -----------------------------------------------------------------------------


class CredencialFalsa:
    project_id = "boitata-teste"
    token = "tok-acesso"
    valid = True


class ClienteFcm:
    def __init__(self, status=200, resposta=None):
        self.status, self.resposta, self.pedidos = status, resposta or {}, []

    def post(self, url, json, headers):
        self.pedidos.append((url, json, headers))
        status, resposta = self.status, self.resposta

        class R:
            status_code = status

            def json(self):
                return resposta

        return R()


def test_fcm_monta_mensagem_para_android_e_iphone():
    from app.notificacoes.canais import FcmCanal

    cliente = ClienteFcm()
    canal = FcmCanal(Settings(_env_file=None), cliente, CredencialFalsa())
    msg = _msg(prioridade="alta", evento_id=12, ttl_s=900, tag="fogo_flona:12")
    msg.extra["caminho"] = "/?evento=12"
    canal.enviar("token-do-celular", msg)
    url, corpo, cab = cliente.pedidos[0]
    assert url == "https://fcm.googleapis.com/v1/projects/boitata-teste/messages:send"
    assert cab["Authorization"] == "Bearer tok-acesso"
    m = corpo["message"]
    assert m["token"] == "token-do-celular"
    assert m["notification"] == {"title": "Fogo <confirmado>", "body": "A & B"}
    assert m["data"] == {
        "caminho": "/?evento=12",
        "url": "http://x/?evento=1",
        "tag": "fogo_flona:12",
        "prioridade": "alta",
        "evento_id": "12",
    }
    assert all(isinstance(v, str) for v in m["data"].values())  # exigência do FCM
    assert m["android"]["priority"] == "high" and m["android"]["ttl"] == "900s"
    assert m["android"]["notification"]["channel_id"] == "alertas_urgentes"
    assert m["apns"]["headers"]["apns-priority"] == "10"
    assert m["apns"]["payload"]["aps"]["interruption-level"] == "time-sensitive"


def test_fcm_prioridade_normal():
    from app.notificacoes.canais import FcmCanal

    m = FcmCanal.corpo("t", _msg())["message"]
    assert m["android"]["priority"] == "normal"
    assert m["android"]["notification"]["channel_id"] == "alertas"
    assert m["apns"]["headers"]["apns-priority"] == "5"
    assert "evento_id" not in m["data"] and m["data"]["caminho"] == "/"


@pytest.mark.parametrize(
    ("status", "erro", "permanente"),
    [
        (404, {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}, True),
        (
            403,
            {"status": "PERMISSION_DENIED", "details": [{"errorCode": "SENDER_ID_MISMATCH"}]},
            True,
        ),
        (
            429,
            {"status": "RESOURCE_EXHAUSTED", "details": [{"errorCode": "QUOTA_EXCEEDED"}]},
            False,
        ),
        (503, {"status": "UNAVAILABLE"}, False),
    ],
)
def test_fcm_erros(status, erro, permanente):
    from app.notificacoes.canais import FcmCanal

    canal = FcmCanal(
        Settings(_env_file=None), ClienteFcm(status, {"error": erro}), CredencialFalsa()
    )
    with pytest.raises(FalhaEnvio) as exc:
        canal.enviar("t", _msg())
    assert exc.value.permanente is permanente


def test_fcm_renova_token_de_acesso_vencido(monkeypatch):
    from app.notificacoes.canais import FcmCanal

    class Vencida(CredencialFalsa):
        valid = False
        renovacoes = 0

        def refresh(self, req):
            Vencida.renovacoes += 1
            self.valid, self.token = True, "novo"

    cliente = ClienteFcm()
    FcmCanal(Settings(_env_file=None), cliente, Vencida()).enviar("t", _msg())
    assert Vencida.renovacoes == 1 and cliente.pedidos[0][2]["Authorization"] == "Bearer novo"
