"""Links assinados: confirmar e-mail, ligar o Telegram, gerir e cancelar alertas.

Nenhum token fica guardado no banco: o link leva o id do contato e uma assinatura HMAC
com SEGREDO_APP. Trocar o segredo invalida todos os links já enviados.
"""

from __future__ import annotations

import hashlib
import hmac
import time

# Finalidades: cada uma assina de um jeito, para um link de gerir não servir de confirmação.
CONFIRMAR = "confirmar"
TELEGRAM = "telegram"
GERIR = "gerir"

_TAM_ASSINATURA = 24  # caracteres hex; cabe no /start do Telegram (até 64, [A-Za-z0-9_-])


class TokenInvalido(ValueError):
    pass


def _assinar(segredo: str, *partes: str) -> str:
    if not segredo:
        raise TokenInvalido("SEGREDO_APP não configurado")
    msg = "|".join(partes).encode()
    return hmac.new(segredo.encode(), msg, hashlib.sha256).hexdigest()[:_TAM_ASSINATURA]


def gerar(segredo: str, finalidade: str, contato_id: int, validade_s: int | None = None) -> str:
    """Token no formato id_expira_assinatura (expira = 0 quando não vence)."""
    expira = int(time.time()) + validade_s if validade_s else 0
    assinatura = _assinar(segredo, finalidade, str(contato_id), str(expira))
    return f"{contato_id}_{expira}_{assinatura}"


def verificar(segredo: str, finalidade: str, token: str, agora: float | None = None) -> int:
    """Devolve o id do contato ou levanta TokenInvalido."""
    try:
        id_txt, expira_txt, assinatura = token.split("_")
        contato_id, expira = int(id_txt), int(expira_txt)
    except ValueError as exc:
        raise TokenInvalido("formato inválido") from exc
    esperado = _assinar(segredo, finalidade, str(contato_id), str(expira))
    if not hmac.compare_digest(esperado, assinatura):
        raise TokenInvalido("assinatura inválida")
    if expira and (agora if agora is not None else time.time()) > expira:
        raise TokenInvalido("link vencido")
    return contato_id
