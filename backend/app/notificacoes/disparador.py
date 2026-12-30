"""Entrega dos alertas.

Duas etapas, cada uma idempotente:
1. expandir: cada alerta novo vira uma linha em `envios` por destinatário que deve recebê-lo,
   já com o horário de envio (agora, ou o fim do horário de silêncio da pessoa).
2. enviar_pendentes: entrega os envios vencidos, um por transação, com teto por hora,
   validade do alerta e novas tentativas em falhas passageiras.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

from pydantic import ValidationError
from sqlalchemy import CursorResult, delete, func, select, text, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Alerta, Contato, Dispositivo, Envio, InscricaoPush
from app.notificacoes import tokens
from app.notificacoes.canais import Canal, FalhaEnvio, Mensagem
from app.notificacoes.preferencias import REGRAS, Preferencias, fim_do_silencio, recebe

log = logging.getLogger(__name__)

MAX_TENTATIVAS = 3
MAX_FALHAS_PUSH = 10


@dataclass
class Totais:
    alertas: int = 0
    envios_criados: int = 0
    enviados: int = 0
    falhas: int = 0
    suprimidos: int = 0
    expirados: int = 0
    removidos: int = 0
    erros: list[str] = field(default_factory=list)


def _prefs(bruto: Any) -> Preferencias:
    try:
        return Preferencias.model_validate(bruto or {})
    except ValidationError:
        return Preferencias()


def _criar_envio(sessao: Session, **valores: Any) -> bool:
    """INSERT ... ON CONFLICT DO NOTHING; devolve se criou."""
    criado = sessao.execute(
        text(
            """
            INSERT INTO envios (alerta_id, contato_id, inscricao_id, dispositivo_id, admin,
                                canal, status, enviar_apos, tentativas)
            VALUES (:alerta_id, :contato_id, :inscricao_id, :dispositivo_id, :admin,
                    :canal, 'pendente', :enviar_apos, 0)
            ON CONFLICT DO NOTHING
            RETURNING id
            """
        ),
        {
            "contato_id": None,
            "inscricao_id": None,
            "dispositivo_id": None,
            "admin": False,
            **valores,
        },
    ).scalar()
    return criado is not None


def _horario(
    alerta: Alerta, prefs: Preferencias, agora: datetime, settings: Settings
) -> datetime | None:
    """Quando enviar a este destinatário, ou None se o alerta vence antes disso."""
    if alerta.prioridade == "alta":
        return agora
    fim = fim_do_silencio(agora, prefs.silencio, settings.fuso)
    quando = fim or agora
    return None if quando > alerta.valido_ate else quando


def expandir(sessao: Session, agora: datetime, settings: Settings, limite: int = 50) -> Totais:
    totais = Totais()
    alertas = (
        sessao.execute(
            select(Alerta)
            .where(Alerta.processado_em.is_(None))
            .order_by(Alerta.criado_em, Alerta.id)
            .limit(limite)
            .with_for_update(skip_locked=True)
        )
        .scalars()
        .all()
    )
    if not alertas:
        return totais
    contatos = (
        sessao.execute(
            select(Contato).where(Contato.status == "ativo", Contato.destino.is_not(None))
        )
        .scalars()
        .all()
    )
    inscricoes = sessao.execute(select(InscricaoPush)).scalars().all()
    dispositivos = sessao.execute(select(Dispositivo)).scalars().all()

    for alerta in alertas:
        totais.alertas += 1
        regra = REGRAS.get(alerta.tipo, {})
        if alerta.valido_ate < agora:
            pass
        elif regra.get("admin"):
            if settings.telegram_admin_chat_id:
                totais.envios_criados += _criar_envio(
                    sessao, alerta_id=alerta.id, admin=True, canal="telegram", enviar_apos=agora
                )
        elif regra.get("normaliza"):
            totais.envios_criados += _expandir_normalizacao(sessao, alerta, agora, settings)
        else:
            for c in contatos:
                prefs = _prefs(c.preferencias)
                if not recebe(alerta.tipo, alerta.cidade, prefs, c.equipe, c.canal):
                    continue
                quando = _horario(alerta, prefs, agora, settings)
                if quando:
                    totais.envios_criados += _criar_envio(
                        sessao,
                        alerta_id=alerta.id,
                        contato_id=c.id,
                        canal=c.canal,
                        enviar_apos=quando,
                    )
            for i in inscricoes:
                prefs = _prefs(i.preferencias)
                if not recebe(alerta.tipo, alerta.cidade, prefs, i.equipe, "push"):
                    continue
                quando = _horario(alerta, prefs, agora, settings)
                if quando:
                    totais.envios_criados += _criar_envio(
                        sessao,
                        alerta_id=alerta.id,
                        inscricao_id=i.id,
                        canal="push",
                        enviar_apos=quando,
                    )
            for d in dispositivos:
                prefs = _prefs(d.preferencias)
                if not recebe(alerta.tipo, alerta.cidade, prefs, d.equipe, "fcm"):
                    continue
                quando = _horario(alerta, prefs, agora, settings)
                if quando:
                    totais.envios_criados += _criar_envio(
                        sessao,
                        alerta_id=alerta.id,
                        dispositivo_id=d.id,
                        canal="fcm",
                        enviar_apos=quando,
                    )
        alerta.processado_em = agora
    sessao.commit()
    return totais


def _expandir_normalizacao(
    sessao: Session, alerta: Alerta, agora: datetime, settings: Settings
) -> int:
    """'Voltou ao normal' vai só a quem recebeu o aviso original.

    Quem ainda não recebeu o original (retido pelo horário de silêncio) não recebe nenhum
    dos dois: o aviso retido é descartado, porque a situação já passou.
    """
    if alerta.relacionado_id is None:
        return 0
    sessao.execute(
        update(Envio)
        .where(Envio.alerta_id == alerta.relacionado_id, Envio.status == "pendente")
        .values(status="suprimido", erro="situação normalizada antes do envio")
    )
    criados = 0
    linhas = sessao.execute(
        select(Envio.contato_id, Envio.inscricao_id, Envio.dispositivo_id, Envio.canal).where(
            Envio.alerta_id == alerta.relacionado_id, Envio.status == "enviado"
        )
    ).all()
    for contato_id, inscricao_id, dispositivo_id, canal in linhas:
        dono: Contato | InscricaoPush | Dispositivo | None
        if contato_id:
            dono = sessao.get(Contato, contato_id)
        elif inscricao_id:
            dono = sessao.get(InscricaoPush, inscricao_id)
        else:
            dono = sessao.get(Dispositivo, dispositivo_id)
        if dono is None:
            continue
        quando = _horario(alerta, _prefs(dono.preferencias), agora, settings)
        if quando:
            criados += _criar_envio(
                sessao,
                alerta_id=alerta.id,
                contato_id=contato_id,
                inscricao_id=inscricao_id,
                dispositivo_id=dispositivo_id,
                canal=canal,
                enviar_apos=quando,
            )
    return criados


# --- Entrega -------------------------------------------------------------------------------


def _enviados_na_ultima_hora(sessao: Session, envio: Envio, agora: datetime) -> int:
    if envio.contato_id:
        filtro = Envio.contato_id == envio.contato_id
    elif envio.inscricao_id:
        filtro = Envio.inscricao_id == envio.inscricao_id
    else:
        filtro = Envio.dispositivo_id == envio.dispositivo_id
    return sessao.execute(
        select(func.count())
        .select_from(Envio)
        .where(filtro, Envio.status == "enviado", Envio.enviado_em >= agora - timedelta(hours=1))
    ).scalar_one()


def links_contato(settings: Settings, contato_id: int) -> tuple[str | None, str | None]:
    """(link para gerir alertas, link de cancelamento em um clique) do contato."""
    if not settings.segredo_app:
        return None, None
    token = tokens.gerar(settings.segredo_app, tokens.GERIR, contato_id)
    base = settings.base_url.rstrip("/")
    return f"{base}/?gerir={token}", f"{base}/api/v1/contatos/cancelar?token={token}"


def montar_mensagem(
    alerta: Alerta,
    settings: Settings,
    agora: datetime,
    contato: Contato | None = None,
) -> Mensagem:
    base = settings.base_url.rstrip("/")
    msg = Mensagem(
        titulo=alerta.titulo,
        corpo=alerta.corpo,
        url=base + alerta.url,
        tag=f"{alerta.tipo.removesuffix('_ok')}:{alerta.cidade or alerta.evento_id or alerta.id}",
        prioridade=alerta.prioridade,
        ttl_s=max(60, int((alerta.valido_ate - agora).total_seconds())),
        evento_id=alerta.evento_id,
        extra={"caminho": alerta.url},
    )
    if contato is not None:
        msg.link_gerir, cancelar = links_contato(settings, contato.id)
        msg.extra["link_cancelar"] = cancelar
        msg.botoes_equipe = (
            contato.equipe and contato.canal == "telegram" and alerta.tipo == "fogo_preliminar"
        )
    return msg


def enviar_pendentes(
    sessao: Session,
    agora: datetime,
    settings: Settings,
    canais: dict[str, Canal],
    limite: int = 100,
) -> Totais:
    totais = Totais()
    for _ in range(limite):
        linha = sessao.execute(
            select(Envio, Alerta)
            .join(Alerta, Alerta.id == Envio.alerta_id)
            .where(Envio.status == "pendente", Envio.enviar_apos <= agora)
            .order_by(Alerta.prioridade, Envio.enviar_apos, Envio.id)  # "alta" antes de "normal"
            .limit(1)
            .with_for_update(of=Envio, skip_locked=True)
        ).first()
        if linha is None:
            break
        envio, alerta = linha
        _entregar(sessao, envio, alerta, agora, settings, canais, totais)
        sessao.commit()
    return totais


def _entregar(
    sessao: Session,
    envio: Envio,
    alerta: Alerta,
    agora: datetime,
    settings: Settings,
    canais: dict[str, Canal],
    totais: Totais,
) -> None:
    if alerta.valido_ate < agora:
        envio.status = "expirado"
        totais.expirados += 1
        return
    if (
        not envio.admin
        and alerta.prioridade != "alta"
        and _enviados_na_ultima_hora(sessao, envio, agora) >= settings.alertas_teto_hora
    ):
        envio.status, envio.erro = "suprimido", "limite de alertas por hora"
        totais.suprimidos += 1
        return
    canal = canais.get(envio.canal)
    if canal is None:
        envio.status, envio.erro = "falhou", f"canal {envio.canal} não configurado"
        totais.falhas += 1
        return

    contato = sessao.get(Contato, envio.contato_id) if envio.contato_id else None
    inscricao = sessao.get(InscricaoPush, envio.inscricao_id) if envio.inscricao_id else None
    aparelho = sessao.get(Dispositivo, envio.dispositivo_id) if envio.dispositivo_id else None
    destino: Any
    if envio.admin:
        destino = settings.telegram_admin_chat_id
    elif aparelho is not None:
        destino = aparelho.token
    elif inscricao is not None:
        destino = {
            "endpoint": inscricao.endpoint,
            "keys": {"p256dh": inscricao.p256dh, "auth": inscricao.auth},
        }
    elif contato is not None and contato.destino:
        destino = contato.destino
    else:
        envio.status, envio.erro = "falhou", "destinatário sem destino"
        totais.falhas += 1
        return

    msg = montar_mensagem(alerta, settings, agora, contato)
    envio.tentativas += 1
    try:
        canal.enviar(destino, msg)
    except FalhaEnvio as exc:
        envio.erro = str(exc)[:500]
        totais.erros.append(envio.erro)
        dono: Contato | InscricaoPush | Dispositivo | None = inscricao or aparelho or contato
        repetida = inscricao or aparelho
        morto = exc.permanente or (
            repetida is not None and repetida.falhas_seguidas + 1 >= MAX_FALHAS_PUSH
        )
        if morto and dono is not None:
            # Destino morto (inscrição expirada, bot bloqueado): remove. O banco apaga os
            # envios em cascata, então o envio sai da sessão antes.
            sessao.expunge(envio)
            sessao.execute(delete(type(dono)).where(type(dono).id == dono.id))
            totais.removidos += 1
            log.info("destino removido", extra={"dados": {"canal": envio.canal, "erro": str(exc)}})
            return
        if repetida is not None:
            repetida.falhas_seguidas += 1
        if envio.tentativas >= MAX_TENTATIVAS:
            envio.status = "falhou"
            totais.falhas += 1
        else:
            envio.enviar_apos = agora + timedelta(minutes=2**envio.tentativas)
        return

    envio.status, envio.enviado_em, envio.erro = "enviado", agora, None
    totais.enviados += 1
    for alvo in (inscricao, aparelho):
        if alvo is not None:
            alvo.ultimo_envio, alvo.falhas_seguidas = agora, 0


def limpar(sessao: Session, agora: datetime) -> int:
    """Apaga histórico antigo e contatos que nunca confirmaram."""
    antigos = cast(
        CursorResult[Any],
        sessao.execute(delete(Alerta).where(Alerta.criado_em < agora - timedelta(days=90))),
    )
    pendentes = cast(
        CursorResult[Any],
        sessao.execute(
            delete(Contato).where(
                Contato.status == "pendente", Contato.criado_em < agora - timedelta(days=3)
            )
        ),
    )
    sumidos = cast(
        CursorResult[Any],
        sessao.execute(
            delete(Dispositivo).where(Dispositivo.visto_em < agora - timedelta(days=90))
        ),
    )
    sessao.commit()
    return antigos.rowcount + pendentes.rowcount + sumidos.rowcount
