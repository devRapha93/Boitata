"""Rotas de inscrição em alertas: navegador (Web Push), Telegram e e-mail.

Ninguém faz login. O navegador se identifica pelo endpoint da inscrição; Telegram e e-mail
por links assinados (app.notificacoes.tokens).
"""

from __future__ import annotations

import hmac
import ipaddress
import re
import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clima import consultas
from app.core.config import Settings, get_settings
from app.db.models import Alerta, Contato, Dispositivo, InscricaoPush
from app.db.session import get_db
from app.notificacoes import tokens
from app.notificacoes.bot import link_start
from app.notificacoes.canais import (
    EmailCanal,
    FalhaEnvio,
    Mensagem,
    TelegramCanal,
    WebPushCanal,
    pagina_email,
)
from app.notificacoes.disparador import links_contato
from app.notificacoes.preferencias import (
    TEXTO_CONSENTIMENTO,
    VERSAO_CONSENTIMENTO,
    Preferencias,
)

router = APIRouter(tags=["alertas"])
Db = Annotated[Session, Depends(get_db)]

VALIDADE_CONFIRMACAO_S = 48 * 3600
VALIDADE_TELEGRAM_S = 24 * 3600
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")


# --- Limite por IP (memória do processo; a API roda num processo só) -----------------------


class Limitador:
    def __init__(self) -> None:
        self._acessos: dict[str, deque[float]] = defaultdict(deque)
        self._trava = threading.Lock()

    def verificar(self, chave: str, maximo: int, janela_s: int) -> None:
        agora = time.monotonic()
        with self._trava:
            fila = self._acessos[chave]
            while fila and fila[0] < agora - janela_s:
                fila.popleft()
            if len(fila) >= maximo:
                raise HTTPException(429, "Muitas tentativas. Tente de novo mais tarde.")
            fila.append(agora)

    def limpar(self) -> None:
        with self._trava:
            self._acessos.clear()


limitador = Limitador()


def ip_cliente(request: Request) -> str:
    """IP de quem chamou. Atrás do Caddy ou do Cloudflare Tunnel, usa o cabeçalho deles."""
    direto = request.client.host if request.client else "?"
    try:
        interno = (
            ipaddress.ip_address(direto).is_private or ipaddress.ip_address(direto).is_loopback
        )
    except ValueError:
        interno = False
    if interno:
        cf = request.headers.get("cf-connecting-ip")
        if cf:
            return cf.strip()
        xff = request.headers.get("x-forwarded-for")
        if xff:
            return xff.split(",")[-1].strip()
    return direto


def _limite(request: Request, nome: str, maximo: int, janela_s: int) -> None:
    limitador.verificar(f"{nome}:{ip_cliente(request)}", maximo, janela_s)


def _equipe(codigo: str | None, s: Settings) -> bool:
    if not codigo:
        return False
    if not s.equipe_codigo or not hmac.compare_digest(codigo.strip(), s.equipe_codigo):
        raise HTTPException(400, "Código de equipe não reconhecido.")
    return True


# --- Configuração para a página ------------------------------------------------------------

_bot_cache: dict[str, Any] = {"usuario": None, "quando": 0.0}


def usuario_do_bot(s: Settings) -> str | None:
    """Nome de usuário do bot (getMe), guardado por 1 h."""
    if not s.telegram_ativo:
        return None
    validade = 3600 if _bot_cache["usuario"] else 300  # falha também fica guardada
    if _bot_cache["quando"] and time.monotonic() - _bot_cache["quando"] < validade:
        return _bot_cache["usuario"]
    try:
        with httpx.Client(timeout=5) as cliente:
            tg = TelegramCanal(s.telegram_bot_token, cliente)
            _bot_cache["usuario"] = tg.chamar("getMe").get("username")
    except FalhaEnvio:
        pass
    _bot_cache["quando"] = time.monotonic()
    return _bot_cache["usuario"]


@router.get("/api/v1/alertas/config")
def config_alertas(db: Db) -> dict[str, Any]:
    s = get_settings()
    links = bool(s.segredo_app)
    bot = usuario_do_bot(s) if links else None
    return {
        "push": {"disponivel": s.push_ativo, "chave_publica": s.vapid_publica or None},
        "telegram": {"disponivel": bool(bot), "bot": bot},
        "email": {"disponivel": s.email_ativo and links},
        "app": {"disponivel": s.fcm_ativo},
        "equipe": bool(s.equipe_codigo),
        "cidades": [c.nome for c in consultas.cidades(db)],
        "consentimento": TEXTO_CONSENTIMENTO,
    }


# --- Navegador -----------------------------------------------------------------------------


class ChavesPush(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class DadosInscricao(BaseModel):
    endpoint: str = Field(max_length=1000, pattern=r"^https://")
    keys: ChavesPush


class NovaInscricao(BaseModel):
    inscricao: DadosInscricao
    preferencias: Preferencias = Field(default_factory=Preferencias)
    codigo_equipe: str | None = Field(None, max_length=80)


class Endpoint(BaseModel):
    endpoint: str = Field(max_length=1000)


class MudarInscricao(Endpoint):
    preferencias: Preferencias


def _inscricao(db: Session, endpoint: str) -> InscricaoPush:
    i = db.execute(
        select(InscricaoPush).where(InscricaoPush.endpoint == endpoint)
    ).scalar_one_or_none()
    if i is None:
        raise HTTPException(404, "Este navegador não está inscrito.")
    return i


def _visao_push(i: InscricaoPush) -> dict[str, Any]:
    return {"inscrito": True, "equipe": i.equipe, "preferencias": i.preferencias}


@router.post("/api/v1/push/inscricoes")
def inscrever_push(dados: NovaInscricao, request: Request, db: Db) -> dict[str, Any]:
    s = get_settings()
    if not s.push_ativo:
        raise HTTPException(503, "Notificações no navegador ainda não configuradas no servidor.")
    _limite(request, "push", 20, 3600)
    equipe = _equipe(dados.codigo_equipe, s)
    i = db.execute(
        select(InscricaoPush).where(InscricaoPush.endpoint == dados.inscricao.endpoint)
    ).scalar_one_or_none()
    if i is None:
        i = InscricaoPush(endpoint=dados.inscricao.endpoint, falhas_seguidas=0, equipe=False)
        db.add(i)
    i.p256dh = dados.inscricao.keys.p256dh
    i.auth = dados.inscricao.keys.auth
    i.preferencias = dados.preferencias.model_dump()
    i.equipe = equipe or i.equipe
    i.user_agent = (request.headers.get("user-agent") or "")[:200]
    db.flush()
    return _visao_push(i)


@router.post("/api/v1/push/inscricoes/consultar")
def consultar_push(dados: Endpoint, db: Db) -> dict[str, Any]:
    i = db.execute(
        select(InscricaoPush).where(InscricaoPush.endpoint == dados.endpoint)
    ).scalar_one_or_none()
    return _visao_push(i) if i else {"inscrito": False}


@router.patch("/api/v1/push/inscricoes")
def mudar_push(dados: MudarInscricao, db: Db) -> dict[str, Any]:
    i = _inscricao(db, dados.endpoint)
    i.preferencias = dados.preferencias.model_dump()
    return _visao_push(i)


@router.post("/api/v1/push/inscricoes/cancelar")
def cancelar_push(dados: Endpoint, db: Db) -> dict[str, Any]:
    i = db.execute(
        select(InscricaoPush).where(InscricaoPush.endpoint == dados.endpoint)
    ).scalar_one_or_none()
    if i:
        db.delete(i)
    return {"inscrito": False}


@router.post("/api/v1/push/teste")
def testar_push(dados: Endpoint, request: Request, db: Db) -> dict[str, Any]:
    _limite(request, "push-teste", 5, 600)
    i = _inscricao(db, dados.endpoint)
    s = get_settings()
    msg = Mensagem(
        titulo="Alertas do Boitatá ativados",
        corpo="Este é um teste. Os alertas de verdade chegam assim, mesmo com o site fechado.",
        url=s.base_url.rstrip("/") + "/",
        tag="teste",
        ttl_s=600,
    )
    try:
        WebPushCanal(s).enviar(
            {"endpoint": i.endpoint, "keys": {"p256dh": i.p256dh, "auth": i.auth}}, msg
        )
    except FalhaEnvio as exc:
        if exc.permanente:
            db.delete(i)
        raise HTTPException(502, f"O serviço de notificações recusou o envio: {exc}") from exc
    return {"enviado": True}


# --- Telegram e e-mail ---------------------------------------------------------------------


class NovoContato(BaseModel):
    canal: Literal["telegram", "email"]
    email: str | None = Field(None, max_length=254)
    nome: str | None = Field(None, max_length=80)
    preferencias: Preferencias = Field(default_factory=Preferencias)
    consentimento: bool
    codigo_equipe: str | None = Field(None, max_length=80)


RESPOSTA_EMAIL = (
    "Se o endereço for válido, enviamos um e-mail para confirmar. O link vale por 48 horas; "
    "confira também a caixa de spam."
)


def _email_canal(s: Settings) -> EmailCanal:
    return EmailCanal(s)


def _enviar_confirmacao(s: Settings, contato: Contato) -> None:
    token = tokens.gerar(
        s.segredo_app, tokens.CONFIRMAR, contato.id, validade_s=VALIDADE_CONFIRMACAO_S
    )
    link = f"{s.base_url.rstrip('/')}/api/v1/contatos/confirmar?token={token}"
    texto = (
        "Para começar a receber os alertas do Boitatá neste e-mail, confirme pelo link "
        f"(vale por 48 horas):\n\n{link}\n\nSe não foi você que pediu, ignore esta mensagem: "
        "sem confirmação, o endereço é apagado em 3 dias."
    )
    html_corpo = pagina_email(
        "Confirme seus alertas do Boitatá",
        "<p>Para começar a receber alertas de fogo e fumaça neste e-mail, confirme pelo botão. "
        "O link vale por 48 horas.</p><p>Se não foi você que pediu, ignore esta mensagem: sem "
        "confirmação, o endereço é apagado em 3 dias.</p>",
        ("Confirmar alertas", link),
        None,
    )
    _email_canal(s).enviar_bruto(
        contato.destino or "", "Confirme seus alertas do Boitatá", texto, html_corpo
    )


def _enviar_ja_inscrito(s: Settings, contato: Contato) -> None:
    gerir, cancelar = links_contato(s, contato.id)
    texto = (
        f"Este e-mail já recebe os alertas do Boitatá. Para mudar o que recebe ou cancelar: {gerir}"
    )
    html_corpo = pagina_email(
        "Você já recebe os alertas do Boitatá",
        "<p>Alguém (provavelmente você) pediu alertas para este e-mail, que já está inscrito. "
        "Nada mudou.</p>",
        ("Mudar ou cancelar alertas", gerir or s.base_url),
        None,
    )
    _email_canal(s).enviar_bruto(
        contato.destino or "", "Seus alertas do Boitatá", texto, html_corpo, cancelar
    )


@router.post("/api/v1/contatos")
def novo_contato(dados: NovoContato, request: Request, db: Db) -> dict[str, Any]:
    s = get_settings()
    if not dados.consentimento:
        raise HTTPException(422, "É preciso autorizar o uso do contato para receber alertas.")
    if not s.segredo_app:
        raise HTTPException(503, "Alertas por Telegram e e-mail ainda não configurados.")
    _limite(request, "contato", 5, 3600)
    equipe = _equipe(dados.codigo_equipe, s)
    agora = datetime.now(UTC)
    nome = (dados.nome or "").strip() or None

    if dados.canal == "telegram":
        bot = usuario_do_bot(s)
        if not bot:
            raise HTTPException(503, "O bot do Telegram ainda não está configurado.")
        contato = Contato(
            canal="telegram",
            destino=None,
            nome=nome,
            status="pendente",
            equipe=equipe,
            preferencias=dados.preferencias.model_dump(),
            consentimento_em=agora,
            versao_consentimento=VERSAO_CONSENTIMENTO,
        )
        db.add(contato)
        db.flush()
        token = tokens.gerar(
            s.segredo_app, tokens.TELEGRAM, contato.id, validade_s=VALIDADE_TELEGRAM_S
        )
        return {"link": link_start(bot, token)}

    if not s.email_ativo:
        raise HTTPException(503, "Alertas por e-mail ainda não configurados.")
    email = (dados.email or "").strip().lower()
    if not _EMAIL.match(email):
        raise HTTPException(422, "Confira o endereço de e-mail.")
    existente = db.execute(
        select(Contato).where(Contato.canal == "email", Contato.destino == email)
    ).scalar_one_or_none()
    try:
        if existente is not None and existente.status == "ativo":
            _enviar_ja_inscrito(s, existente)
        else:
            if existente is None:
                existente = Contato(canal="email", destino=email, status="pendente")
                db.add(existente)
            contato = existente
            contato.nome = nome
            contato.equipe = equipe
            contato.preferencias = dados.preferencias.model_dump()
            contato.consentimento_em = agora
            contato.versao_consentimento = VERSAO_CONSENTIMENTO
            db.flush()
            _enviar_confirmacao(s, contato)
    except FalhaEnvio as exc:
        raise HTTPException(
            502, "Não foi possível enviar o e-mail agora. Tente mais tarde."
        ) from exc
    return {"mensagem": RESPOSTA_EMAIL}


def _contato_por_token(db: Session, token: str, finalidade: str) -> Contato:
    try:
        contato_id = tokens.verificar(get_settings().segredo_app, finalidade, token)
    except tokens.TokenInvalido as exc:
        raise HTTPException(400, "Link inválido ou vencido.") from exc
    contato = db.get(Contato, contato_id)
    if contato is None:
        raise HTTPException(404, "Estes alertas já foram cancelados.")
    return contato


@router.get("/api/v1/contatos/confirmar", include_in_schema=False)
def confirmar_email(token: str, db: Db) -> RedirectResponse:
    try:
        contato = _contato_por_token(db, token, tokens.CONFIRMAR)
    except HTTPException:
        return RedirectResponse("/?alertas=link-invalido", status_code=303)
    if contato.status != "ativo":
        contato.status = "ativo"
        contato.confirmado_em = datetime.now(UTC)
    gerir = tokens.gerar(get_settings().segredo_app, tokens.GERIR, contato.id)
    return RedirectResponse(f"/?alertas=confirmado&gerir={gerir}", status_code=303)


def _mascarar(contato: Contato) -> str:
    if contato.canal == "telegram":
        return "Telegram"
    usuario, _, dominio = (contato.destino or "").partition("@")
    return f"{usuario[:2]}{'•' * max(1, len(usuario) - 2)}@{dominio}"


class MudarContato(BaseModel):
    preferencias: Preferencias


def _visao_contato(c: Contato) -> dict[str, Any]:
    return {
        "canal": c.canal,
        "destino": _mascarar(c),
        "nome": c.nome,
        "status": c.status,
        "equipe": c.equipe,
        "preferencias": c.preferencias,
    }


@router.get("/api/v1/contatos/preferencias")
def ver_contato(token: str, db: Db) -> dict[str, Any]:
    return _visao_contato(_contato_por_token(db, token, tokens.GERIR))


@router.patch("/api/v1/contatos/preferencias")
def mudar_contato(token: str, dados: MudarContato, db: Db) -> dict[str, Any]:
    contato = _contato_por_token(db, token, tokens.GERIR)
    contato.preferencias = dados.preferencias.model_dump()
    return _visao_contato(contato)


@router.get("/api/v1/contatos/cancelar", include_in_schema=False)
def cancelar_pelo_link(token: str) -> RedirectResponse:
    """Links em e-mail são abertos por antivírus e prévias: GET só mostra a página."""
    return RedirectResponse(f"/?gerir={token}", status_code=303)


@router.post("/api/v1/contatos/cancelar")
def cancelar_contato(token: str, db: Db) -> dict[str, Any]:
    """Cancela e apaga o contato. Também serve ao botão de cancelar do Gmail (RFC 8058)."""
    try:
        contato = _contato_por_token(db, token, tokens.GERIR)
    except HTTPException as exc:
        if exc.status_code == 404:
            return {"cancelado": True}
        raise
    db.delete(contato)
    return {"cancelado": True}


@router.get("/api/v1/alertas/recentes")
def alertas_recentes(db: Db, limite: int = 20) -> list[dict[str, Any]]:
    """Últimos alertas gerados (sem os de administrador), para conferir o que saiu."""
    linhas = db.execute(
        select(Alerta)
        .where(Alerta.tipo.not_in(["fonte_parada", "teste"]))
        .order_by(Alerta.criado_em.desc())
        .limit(min(max(limite, 1), 100))
    ).scalars()
    return [
        {
            "tipo": a.tipo,
            "titulo": a.titulo,
            "corpo": a.corpo,
            "url": a.url,
            "cidade": a.cidade,
            "criado_em": a.criado_em,
        }
        for a in linhas
    ]


# --- App (celulares com Firebase Cloud Messaging) ------------------------------------------


class NovoDispositivo(BaseModel):
    token: str = Field(min_length=20, max_length=4096)
    plataforma: Literal["android", "ios"]
    preferencias: Preferencias = Field(default_factory=Preferencias)
    codigo_equipe: str | None = Field(None, max_length=80)
    versao_app: str | None = Field(None, max_length=20)


class TokenDispositivo(BaseModel):
    token: str = Field(max_length=4096)


class MudarDispositivo(TokenDispositivo):
    preferencias: Preferencias


def _visao_dispositivo(d: Dispositivo) -> dict[str, Any]:
    return {"inscrito": True, "equipe": d.equipe, "preferencias": d.preferencias}


def _dispositivo(db: Session, token: str) -> Dispositivo | None:
    return db.execute(select(Dispositivo).where(Dispositivo.token == token)).scalar_one_or_none()


@router.post("/api/v1/dispositivos")
def inscrever_dispositivo(dados: NovoDispositivo, request: Request, db: Db) -> dict[str, Any]:
    """Inscreve ou atualiza o celular. O app chama a cada abertura (renova `visto_em`)."""
    _limite(request, "dispositivo", 30, 3600)
    equipe = _equipe(dados.codigo_equipe, get_settings())
    d = _dispositivo(db, dados.token)
    if d is None:
        d = Dispositivo(token=dados.token, falhas_seguidas=0, equipe=False)
        db.add(d)
    d.plataforma = dados.plataforma
    d.preferencias = dados.preferencias.model_dump()
    d.equipe = equipe or d.equipe
    d.versao_app = dados.versao_app
    d.visto_em = datetime.now(UTC)
    db.flush()
    return _visao_dispositivo(d)


@router.post("/api/v1/dispositivos/consultar")
def consultar_dispositivo(dados: TokenDispositivo, db: Db) -> dict[str, Any]:
    d = _dispositivo(db, dados.token)
    if d is None:
        return {"inscrito": False}
    d.visto_em = datetime.now(UTC)
    return _visao_dispositivo(d)


@router.patch("/api/v1/dispositivos")
def mudar_dispositivo(dados: MudarDispositivo, db: Db) -> dict[str, Any]:
    d = _dispositivo(db, dados.token)
    if d is None:
        raise HTTPException(404, "Este celular não está inscrito.")
    d.preferencias = dados.preferencias.model_dump()
    d.visto_em = datetime.now(UTC)
    return _visao_dispositivo(d)


@router.post("/api/v1/dispositivos/cancelar")
def cancelar_dispositivo(dados: TokenDispositivo, db: Db) -> dict[str, Any]:
    d = _dispositivo(db, dados.token)
    if d is not None:
        db.delete(d)
    return {"inscrito": False}


def _fcm_canal(s: Settings) -> Any:
    from app.notificacoes.canais import FcmCanal

    return FcmCanal(s)


@router.post("/api/v1/dispositivos/teste")
def testar_dispositivo(dados: TokenDispositivo, request: Request, db: Db) -> dict[str, Any]:
    s = get_settings()
    if not s.fcm_ativo:
        raise HTTPException(503, "O envio para o app ainda não foi configurado no servidor.")
    _limite(request, "dispositivo-teste", 5, 600)
    d = _dispositivo(db, dados.token)
    if d is None:
        raise HTTPException(404, "Este celular não está inscrito.")
    msg = Mensagem(
        titulo="Alertas do Boitatá ativados",
        corpo="Este é um teste. Os alertas de verdade chegam assim, mesmo com o app fechado.",
        url=s.base_url.rstrip("/") + "/",
        tag="teste",
        ttl_s=600,
        extra={"caminho": "/"},
    )
    try:
        _fcm_canal(s).enviar(d.token, msg)
    except FalhaEnvio as exc:
        if exc.permanente:
            db.delete(d)
        raise HTTPException(502, f"O Firebase recusou o envio: {exc}") from exc
    return {"enviado": True}
