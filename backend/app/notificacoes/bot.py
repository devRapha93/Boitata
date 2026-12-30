"""Bot do Telegram: liga a conta pelo link do mapa, responde comandos e botões da equipe.

O notificador lê as mensagens por long polling (getUpdates), então funciona no PC local
sem endereço público. Comandos: /start <código>, /parar, /preferencias, /id, /ajuda.
"""

from __future__ import annotations

import contextlib
import html
import logging
from datetime import UTC, datetime
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Contato
from app.notificacoes import tokens
from app.notificacoes.canais import FalhaEnvio, TelegramCanal
from app.notificacoes.disparador import _prefs, links_contato

log = logging.getLogger(__name__)

NOMES_TIPOS = {
    "fogo_flona": "fogo dentro da FLONA",
    "fogo_buffer": "fogo na zona de amortecimento",
    "fumaca": "fumaça a caminho da cidade",
    "ar": "qualidade do ar Ruim ou pior",
    "resumo": "resumo diário",
}
ACOES_EQUIPE = {"em_combate": "em combate", "descartado": "descartado"}


def link_start(usuario_bot: str, token: str) -> str:
    return f"https://t.me/{usuario_bot}?start={token}"


def _resumo_prefs(contato: Contato) -> str:
    p = _prefs(contato.preferencias)
    tipos = ", ".join(NOMES_TIPOS[t] for t in p.tipos if t in NOMES_TIPOS) or "nenhum tipo"
    cidades = ", ".join(p.cidades) or "nenhuma"
    silencio = (
        f"\nSilêncio das {p.silencio.inicio}h às {p.silencio.fim}h "
        "(fogo confirmado na FLONA chega mesmo assim)."
        if p.silencio
        else ""
    )
    return f"Alertas: {tipos}.\nCidades: {html.escape(cidades)}.{silencio}"


def _contato_do_chat(sessao: Session, chat_id: str) -> Contato | None:
    return sessao.execute(
        select(Contato).where(Contato.canal == "telegram", Contato.destino == chat_id)
    ).scalar_one_or_none()


def processar_update(
    sessao: Session, update: dict[str, Any], tg: TelegramCanal, settings: Settings
) -> None:
    if "callback_query" in update:
        _botao(sessao, update["callback_query"], tg)
        return
    mensagem = update.get("message") or {}
    texto = (mensagem.get("text") or "").strip()
    chat = mensagem.get("chat") or {}
    if not texto or chat.get("type") != "private":
        return
    chat_id = str(chat["id"])
    comando, _, argumento = texto.partition(" ")
    comando = comando.split("@")[0].lower()
    site = settings.base_url.rstrip("/")

    if comando == "/start" and argumento:
        _ligar(sessao, chat_id, argumento.strip(), tg, settings)
    elif comando == "/parar":
        removidos = cast(
            CursorResult[Any],
            sessao.execute(
                delete(Contato).where(Contato.canal == "telegram", Contato.destino == chat_id)
            ),
        ).rowcount
        sessao.commit()
        tg.texto(
            chat_id,
            "Pronto: você não vai mais receber alertas do Boitatá. Seu contato foi apagado."
            if removidos
            else "Este chat não está recebendo alertas.",
        )
    elif comando == "/preferencias":
        contato = _contato_do_chat(sessao, chat_id)
        if contato is None:
            tg.texto(chat_id, f"Este chat não recebe alertas. Ative pelo sino no mapa: {site}")
            return
        gerir, _ = links_contato(settings, contato.id)
        tg.texto(
            chat_id,
            f"{_resumo_prefs(contato)}\n\n"
            + (f'<a href="{html.escape(gerir)}">Mudar o que recebo</a>' if gerir else ""),
        )
    elif comando == "/id":
        tg.texto(chat_id, f"O id deste chat é <code>{chat_id}</code>.")
    else:
        tg.texto(
            chat_id,
            "Sou o Tatá, o bot de alertas do Boitatá: aviso de fogo na FLONA do Tapajós e "
            "de fumaça a caminho das cidades do Baixo Amazonas.\n\n"
            f"Para ativar, abra o mapa, toque no sino e escolha Telegram: {site}\n\n"
            "/preferencias mostra o que você recebe\n/parar cancela os alertas",
        )


def _ligar(
    sessao: Session, chat_id: str, codigo: str, tg: TelegramCanal, settings: Settings
) -> None:
    try:
        contato_id = tokens.verificar(settings.segredo_app, tokens.TELEGRAM, codigo)
    except tokens.TokenInvalido:
        contato_id = None
    contato = sessao.get(Contato, contato_id) if contato_id else None
    if contato is None or contato.canal != "telegram":
        tg.texto(
            chat_id,
            "Este link venceu ou já foi usado. Gere outro no mapa, pelo sino, na aba Telegram.",
        )
        return
    # Um chat, um contato: o cadastro novo substitui o antigo.
    sessao.execute(
        delete(Contato).where(
            Contato.canal == "telegram", Contato.destino == chat_id, Contato.id != contato.id
        )
    )
    contato.destino = chat_id
    contato.status = "ativo"
    contato.confirmado_em = datetime.now(UTC)
    sessao.commit()
    nome = f", {html.escape(contato.nome)}" if contato.nome else ""
    equipe = (
        "\nVocê está como equipe: recebe também os focos preliminares." if contato.equipe else ""
    )
    tg.texto(
        chat_id,
        f"Pronto{nome}! Este chat vai receber os alertas do Boitatá.\n\n"
        f"{_resumo_prefs(contato)}{equipe}\n\n/preferencias para mudar · /parar para cancelar",
    )


def _botao(sessao: Session, cb: dict[str, Any], tg: TelegramCanal) -> None:
    dados = cb.get("data") or ""
    chat_id = str(((cb.get("message") or {}).get("chat") or {}).get("id", ""))
    resposta = "Ação não reconhecida."
    partes = dados.split(":")
    contato = _contato_do_chat(sessao, chat_id) if chat_id else None
    if len(partes) == 3 and partes[0] == "ev" and partes[1] in ACOES_EQUIPE:
        if contato is None or not contato.equipe or contato.status != "ativo":
            resposta = "Só a equipe pode marcar focos."
        else:
            alterado = sessao.execute(
                text(
                    "UPDATE eventos SET status = :s, atualizado_em = now() "
                    "WHERE id = :id RETURNING id"
                ),
                {"s": partes[1], "id": int(partes[2])},
            ).scalar()
            sessao.commit()
            if alterado:
                resposta = f"Foco marcado como {ACOES_EQUIPE[partes[1]]}."
                log.info(
                    "evento marcado pela equipe",
                    extra={"dados": {"evento": alterado, "status": partes[1], "por": contato.id}},
                )
                with contextlib.suppress(FalhaEnvio):  # a mensagem pode ser antiga demais
                    tg.chamar(
                        "editMessageReplyMarkup",
                        chat_id=chat_id,
                        message_id=cb["message"]["message_id"],
                        reply_markup={"inline_keyboard": []},
                    )
            else:
                resposta = "Esse foco não existe mais."
    tg.chamar("answerCallbackQuery", callback_query_id=cb["id"], text=resposta)


def ler_updates(
    sessao_fabrica: Any, tg: TelegramCanal, settings: Settings, offset: int, espera_s: int = 25
) -> int:
    """Uma chamada de long polling. Devolve o próximo offset."""
    updates = tg.chamar(
        "getUpdates",
        offset=offset,
        timeout=espera_s,
        allowed_updates=["message", "callback_query"],
    )
    for u in updates:
        offset = max(offset, u["update_id"] + 1)
        try:
            with sessao_fabrica() as s:
                processar_update(s, u, tg, settings)
        except Exception:
            log.exception("falha ao tratar mensagem do Telegram")
    return offset
