"""O que cada pessoa escolheu receber, e as regras puras de quem recebe cada alerta."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

# Tipos que a pessoa pode escolher no formulário.
TIPOS_ESCOLHA = ("fogo_flona", "fogo_buffer", "fumaca", "ar", "resumo")

# Tipos de alerta gerados e quem os recebe.
#   escolha: o tipo de preferência que dá direito ao alerta
#   por_cidade: só para quem escolheu a cidade do alerta
#   equipe: só para contatos e navegadores com código de equipe
#   admin: só para o chat de administrador do Telegram
REGRAS: dict[str, dict] = {
    "fogo_flona": {"escolha": "fogo_flona"},
    "fogo_preliminar": {"escolha": "fogo_flona", "equipe": True},
    "fogo_buffer": {"escolha": "fogo_buffer"},
    "fumaca": {"escolha": "fumaca", "por_cidade": True},
    "fumaca_ok": {"normaliza": True},
    "ar": {"escolha": "ar", "por_cidade": True},
    "ar_ok": {"normaliza": True},
    "ar_medido": {"escolha": "ar", "por_cidade": True},
    "resumo": {"escolha": "resumo", "canais": ("email",)},
    "fonte_parada": {"admin": True},
    "teste": {},
}

VERSAO_CONSENTIMENTO = "2026-12-v1"
TEXTO_CONSENTIMENTO = (
    "Autorizo o uso deste contato apenas para alertas do Boitatá. "
    "Posso cancelar a qualquer momento."
)


class Silencio(BaseModel):
    inicio: int = Field(22, ge=0, le=23)
    fim: int = Field(6, ge=0, le=23)


Tipo = Literal["fogo_flona", "fogo_buffer", "fumaca", "ar", "resumo"]


def _tipos_padrao() -> list[Tipo]:
    return ["fogo_flona", "fumaca", "ar"]


def _silencio_padrao() -> Silencio | None:
    return Silencio(inicio=22, fim=6)


class Preferencias(BaseModel):
    tipos: list[Tipo] = Field(default_factory=_tipos_padrao)
    cidades: list[str] = Field(default_factory=lambda: ["Santarém"], max_length=30)
    silencio: Silencio | None = Field(default_factory=_silencio_padrao)

    @field_validator("tipos")
    @classmethod
    def _sem_repetir(cls, v: list[Tipo]) -> list[Tipo]:
        return sorted(set(v), key=TIPOS_ESCOLHA.index)

    @field_validator("cidades")
    @classmethod
    def _limpa_cidades(cls, v: list[str]) -> list[str]:
        return sorted({c.strip()[:80] for c in v if c.strip()})


def recebe(
    tipo: str,
    cidade: str | None,
    prefs: Preferencias,
    equipe: bool,
    canal: str,
) -> bool:
    """O destinatário com essas preferências recebe um alerta deste tipo?

    Não trata "normaliza" (vai só a quem recebeu o original) nem "admin".
    """
    regra = REGRAS.get(tipo)
    if regra is None or regra.get("admin") or regra.get("normaliza"):
        return False
    if regra.get("equipe") and not equipe:
        return False
    if "canais" in regra and canal not in regra["canais"]:
        return False
    escolha = regra.get("escolha")
    if escolha and escolha not in prefs.tipos:
        return False
    return not (regra.get("por_cidade") and cidade not in prefs.cidades)


def fim_do_silencio(agora: datetime, silencio: Silencio | None, fuso: str) -> datetime | None:
    """Se `agora` cai no horário de silêncio, devolve quando ele acaba; senão None."""
    if silencio is None or silencio.inicio == silencio.fim:
        return None
    local = agora.astimezone(ZoneInfo(fuso))
    h = local.hour
    if silencio.inicio < silencio.fim:
        dentro = silencio.inicio <= h < silencio.fim
    else:  # atravessa a meia-noite, ex.: 22h às 6h
        dentro = h >= silencio.inicio or h < silencio.fim
    if not dentro:
        return None
    fim = datetime.combine(local.date(), time(silencio.fim), tzinfo=local.tzinfo)
    if fim <= local:
        fim += timedelta(days=1)
    return fim.astimezone(agora.tzinfo)
