"""Adaptadores de envio. Cada canal recebe uma Mensagem pronta e só sabe entregá-la.

Erros viram FalhaEnvio; `permanente=True` quer dizer que o destino não existe mais
(inscrição expirada, chat bloqueou o bot) e deve ser removido.
"""

from __future__ import annotations

import html
import json
import logging
import smtplib
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from typing import Any, Protocol

import httpx

from app.core.config import Settings

log = logging.getLogger(__name__)


@dataclass
class Mensagem:
    titulo: str
    corpo: str
    url: str  # absoluto
    tag: str  # notificações com a mesma tag se substituem no navegador
    prioridade: str = "normal"  # alta, normal
    ttl_s: int = 6 * 3600
    evento_id: int | None = None
    botoes_equipe: bool = False  # Em combate / Descartar no Telegram
    link_gerir: str | None = None  # mudar preferências ou cancelar (e-mail e Telegram)
    extra: dict[str, Any] = field(default_factory=dict)


class FalhaEnvio(Exception):
    def __init__(self, mensagem: str, permanente: bool = False) -> None:
        super().__init__(mensagem)
        self.permanente = permanente


class Canal(Protocol):
    nome: str

    def enviar(self, destino: Any, msg: Mensagem) -> None: ...


# --- Navegador -----------------------------------------------------------------------------


class WebPushCanal:
    nome = "push"

    def __init__(self, settings: Settings, sessao_http: Any = None) -> None:
        self.privada = settings.vapid_privada
        self.contato = settings.vapid_contato
        self.sessao_http = sessao_http  # requests.Session, injetável nos testes

    def enviar(self, destino: dict[str, Any], msg: Mensagem) -> None:
        from pywebpush import WebPushException, webpush

        dados = json.dumps(
            {
                "titulo": msg.titulo,
                "corpo": msg.corpo,
                "url": msg.url,
                "tag": msg.tag,
                "prioridade": msg.prioridade,
            },
            ensure_ascii=False,
        )
        try:
            webpush(
                subscription_info=destino,
                data=dados,
                vapid_private_key=self.privada,
                vapid_claims={"sub": self.contato},
                ttl=msg.ttl_s,
                headers={"Urgency": "high" if msg.prioridade == "alta" else "normal"},
                timeout=15,
                requests_session=self.sessao_http,
            )
        except WebPushException as exc:
            codigo = exc.response.status_code if exc.response is not None else None
            raise FalhaEnvio(
                f"push {codigo}: {exc.message}", permanente=codigo in (404, 410)
            ) from exc
        except Exception as exc:  # rede, chave malformada
            raise FalhaEnvio(f"push: {exc}") from exc


# --- Telegram ------------------------------------------------------------------------------


class TelegramCanal:
    nome = "telegram"

    def __init__(self, token: str, cliente: httpx.Client | None = None) -> None:
        self.base = f"https://api.telegram.org/bot{token}"
        self.cliente = cliente or httpx.Client(timeout=40)

    def chamar(self, metodo: str, **params: Any) -> Any:
        try:
            r = self.cliente.post(f"{self.base}/{metodo}", json=params)
            dados = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise FalhaEnvio(f"telegram {metodo}: {type(exc).__name__}") from exc
        if not dados.get("ok"):
            codigo = dados.get("error_code")
            descricao = dados.get("description", "")
            # 403: a pessoa bloqueou o bot; 400 chat not found: o chat não existe mais
            permanente = codigo == 403 or (codigo == 400 and "chat not found" in descricao)
            raise FalhaEnvio(f"telegram {codigo}: {descricao}", permanente=permanente)
        return dados["result"]

    @staticmethod
    def formatar(msg: Mensagem) -> str:
        e = html.escape
        linhas = [
            f"<b>{e(msg.titulo)}</b>",
            e(msg.corpo),
            f'<a href="{e(msg.url)}">Ver no mapa</a>',
        ]
        if msg.link_gerir:
            linhas.append(f'<i><a href="{e(msg.link_gerir)}">Mudar alertas</a> · /parar</i>')
        return "\n\n".join(linhas)

    def enviar(self, destino: str, msg: Mensagem) -> None:
        params: dict[str, Any] = {
            "chat_id": destino,
            "text": self.formatar(msg),
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if msg.botoes_equipe and msg.evento_id is not None:
            params["reply_markup"] = {
                "inline_keyboard": [
                    [
                        {"text": "Em combate", "callback_data": f"ev:em_combate:{msg.evento_id}"},
                        {"text": "Descartar", "callback_data": f"ev:descartado:{msg.evento_id}"},
                    ]
                ]
            }
        self.chamar("sendMessage", **params)

    def texto(self, chat_id: str | int, texto: str) -> None:
        self.chamar(
            "sendMessage",
            chat_id=chat_id,
            text=texto,
            parse_mode="HTML",
            link_preview_options={"is_disabled": True},
        )


# --- E-mail --------------------------------------------------------------------------------


class EmailCanal:
    nome = "email"

    def __init__(self, settings: Settings, smtp_fabrica: Any = None) -> None:
        self.s = settings
        self.smtp_fabrica = smtp_fabrica or (
            lambda: smtplib.SMTP(settings.smtp_host, settings.smtp_porta, timeout=20)
        )

    def _montar(
        self, para: str, assunto: str, texto: str, html_corpo: str, cancelar: str | None
    ) -> EmailMessage:
        m = EmailMessage()
        nome, endereco = parseaddr(self.s.email_remetente)
        m["From"] = formataddr((nome or "Boitatá", endereco))
        m["To"] = para
        m["Subject"] = assunto
        if cancelar:
            m["List-Unsubscribe"] = f"<{cancelar}>"
            m["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        m.set_content(texto)
        m.add_alternative(html_corpo, subtype="html")
        return m

    def enviar_bruto(
        self,
        para: str,
        assunto: str,
        texto: str,
        html_corpo: str,
        cancelar: str | None = None,
    ) -> None:
        m = self._montar(para, assunto, texto, html_corpo, cancelar)
        try:
            with self.smtp_fabrica() as smtp:
                smtp.starttls()
                smtp.login(self.s.smtp_usuario, self.s.smtp_senha)
                smtp.send_message(m)
        except smtplib.SMTPRecipientsRefused as exc:
            raise FalhaEnvio("e-mail recusado pelo servidor", permanente=True) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise FalhaEnvio(f"e-mail: {type(exc).__name__}: {exc}") from exc

    def enviar(self, destino: str, msg: Mensagem) -> None:
        e = html.escape
        cancelar = msg.extra.get("link_cancelar")
        texto = f"{msg.corpo}\n\nVer no mapa: {msg.url}\n"
        if msg.link_gerir:
            texto += f"\nMudar ou cancelar alertas: {msg.link_gerir}\n"
        corpo_html = pagina_email(
            msg.titulo,
            f"<p>{e(msg.corpo)}</p>",
            ("Ver no mapa", msg.url),
            msg.link_gerir,
        )
        self.enviar_bruto(destino, msg.titulo, texto, corpo_html, cancelar)


def pagina_email(
    titulo: str, corpo_html: str, botao: tuple[str, str] | None, link_gerir: str | None
) -> str:
    """HTML simples, com estilos em linha (os clientes de e-mail ignoram <style>)."""
    e = html.escape
    btn = ""
    if botao:
        btn = (
            f'<p><a href="{e(botao[1])}" style="display:inline-block;background:#0f5c5a;'
            f'color:#fff;padding:10px 16px;border-radius:4px;text-decoration:none">'
            f"{e(botao[0])}</a></p>"
        )
    rodape = ""
    if link_gerir:
        rodape = (
            f'<p style="color:#5b6b6a;font-size:12px">Você recebe este e-mail porque pediu '
            f'alertas do Boitatá. <a href="{e(link_gerir)}" style="color:#5b6b6a">'
            f"Mudar ou cancelar alertas</a>.</p>"
        )
    return (
        '<div style="font-family:Arial,sans-serif;max-width:520px;color:#14211f;'
        'line-height:1.5">'
        f'<h2 style="font-size:18px;margin:0 0 12px">{e(titulo)}</h2>'
        f"{corpo_html}{btn}{rodape}</div>"
    )


# --- App (Firebase Cloud Messaging) --------------------------------------------------------

_ESCOPO_FCM = "https://www.googleapis.com/auth/firebase.messaging"
# Erros do FCM que querem dizer "este token não existe mais".
_FCM_TOKEN_MORTO = {"UNREGISTERED", "SENDER_ID_MISMATCH"}


class FcmCanal:
    """Envia pelo FCM HTTP v1 com uma conta de serviço do projeto Firebase."""

    nome = "fcm"

    def __init__(
        self,
        settings: Settings,
        cliente: httpx.Client | None = None,
        credenciais: Any = None,
    ) -> None:
        if credenciais is None:
            from google.oauth2 import service_account

            credenciais = service_account.Credentials.from_service_account_file(
                settings.fcm_credenciais, scopes=[_ESCOPO_FCM]
            )
        self.credenciais = credenciais
        self.projeto = credenciais.project_id
        self.cliente = cliente or httpx.Client(timeout=20)

    def _token_acesso(self) -> str:
        if not self.credenciais.valid:
            from google.auth.transport.requests import Request

            self.credenciais.refresh(Request())
        return str(self.credenciais.token)

    @staticmethod
    def corpo(token: str, msg: Mensagem) -> dict[str, Any]:
        """Mensagem do FCM. `data` só aceita textos; o app usa `caminho` para abrir a tela."""
        alta = msg.prioridade == "alta"
        dados = {
            "caminho": str(msg.extra.get("caminho", "/")),
            "url": msg.url,
            "tag": msg.tag,
            "prioridade": msg.prioridade,
        }
        if msg.evento_id is not None:
            dados["evento_id"] = str(msg.evento_id)
        return {
            "message": {
                "token": token,
                "notification": {"title": msg.titulo, "body": msg.corpo},
                "data": dados,
                "android": {
                    "priority": "high" if alta else "normal",
                    "ttl": f"{msg.ttl_s}s",
                    "notification": {
                        "tag": msg.tag,
                        "channel_id": "alertas_urgentes" if alta else "alertas",
                        "icon": "ic_notificacao",
                        "color": "#F0522E",
                    },
                },
                "apns": {
                    "headers": {
                        "apns-priority": "10" if alta else "5",
                        "apns-collapse-id": msg.tag[:64],
                    },
                    "payload": {
                        "aps": {
                            "sound": "default",
                            "thread-id": msg.tag.split(":")[0],
                            "interruption-level": "time-sensitive" if alta else "active",
                        }
                    },
                },
            }
        }

    def enviar(self, destino: str, msg: Mensagem) -> None:
        try:
            r = self.cliente.post(
                f"https://fcm.googleapis.com/v1/projects/{self.projeto}/messages:send",
                json=self.corpo(destino, msg),
                headers={"Authorization": f"Bearer {self._token_acesso()}"},
            )
        except httpx.HTTPError as exc:
            raise FalhaEnvio(f"fcm: {type(exc).__name__}") from exc
        except Exception as exc:  # credencial inválida, relógio errado
            raise FalhaEnvio(f"fcm: credencial: {exc}") from exc
        if r.status_code == 200:
            return
        try:
            erro = r.json().get("error", {})
        except ValueError:
            erro = {}
        codigos = {erro.get("status", "")} | {
            d.get("errorCode", "") for d in erro.get("details", []) if isinstance(d, dict)
        }
        raise FalhaEnvio(
            f"fcm {r.status_code}: {erro.get('message', '')[:200]}",
            permanente=bool(codigos & _FCM_TOKEN_MORTO),
        )
