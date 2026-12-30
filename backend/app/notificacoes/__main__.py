"""Processo notificador: gera alertas de fumaça e ar, entrega tudo e atende o bot.

Uso:  python -m app.notificacoes            (contínuo)
      python -m app.notificacoes --uma-vez  (uma rodada de geração e entrega, e sai)

Separado da API e do worker de coleta: se o Telegram ou o e-mail ficarem fora do ar,
a coleta e o mapa continuam funcionando.
"""

from __future__ import annotations

import argparse
import logging
import time
from datetime import UTC, datetime

import httpx
from apscheduler.schedulers.background import BackgroundScheduler

from app.clima import ar_combinado, consultas, qualidade_ar
from app.clima import vento as vento_mod
from app.core.config import Settings, get_settings
from app.core.logging import configurar_logging
from app.db.session import sessao
from app.notificacoes import bot, disparador, gerador
from app.notificacoes.canais import (
    Canal,
    EmailCanal,
    FalhaEnvio,
    FcmCanal,
    TelegramCanal,
    WebPushCanal,
)
from app.sensores.servico import medicoes_por_cidade

log = logging.getLogger("boitata.notificador")


def montar_canais(settings: Settings) -> dict[str, Canal]:
    canais: dict[str, Canal] = {}
    if settings.push_ativo:
        canais["push"] = WebPushCanal(settings)
    if settings.telegram_ativo:
        canais["telegram"] = TelegramCanal(settings.telegram_bot_token)
    if settings.email_ativo:
        canais["email"] = EmailCanal(settings)
    if settings.fcm_ativo:
        try:
            canais["fcm"] = FcmCanal(settings)
        except (ValueError, OSError) as exc:
            log.error("credencial do Firebase inválida: %s", exc)
    return canais


class Notificador:
    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.canais = montar_canais(settings)
        self.cache_vento = vento_mod.CacheVento(validade_s=settings.vento_cache_min * 60)
        self.cache_ar = qualidade_ar.CacheSeries(validade_s=60 * 60)

    def disparar(self) -> None:
        try:
            agora = datetime.now(UTC)
            with sessao() as s:
                a = disparador.expandir(s, agora, self.s)
                b = disparador.enviar_pendentes(s, agora, self.s, self.canais)
            if a.alertas or b.enviados or b.falhas or b.removidos:
                log.info(
                    "disparo",
                    extra={
                        "dados": {
                            "alertas": a.alertas,
                            "envios_criados": a.envios_criados,
                            "enviados": b.enviados,
                            "falhas": b.falhas,
                            "suprimidos": b.suprimidos,
                            "expirados": b.expirados,
                            "removidos": b.removidos,
                            "erros": b.erros[:5],
                        }
                    },
                )
        except Exception:
            log.exception("disparo falhou")

    def clima(self) -> None:
        """Fumaça rumo às cidades, previsão do ar e fontes paradas."""
        agora = datetime.now(UTC)
        with sessao() as s:
            gravados = gerador.fontes_paradas(s, agora)
            cidades = consultas.cidades(s)
            if cidades:
                try:
                    ventos, _ = self.cache_vento.obter(consultas.carregar_vento)
                    gravados += gerador.fumaca_cidades(s, agora, ventos)
                except (httpx.HTTPError, ValueError, RuntimeError) as exc:
                    log.warning("vento indisponível: %s", exc)
                medicoes = medicoes_por_cidade(s, agora)
                gravados += gerador.ar_medido(s, agora, medicoes)
                try:
                    pontos = [(c.lat, c.lon) for c in cidades]
                    series = self.cache_ar.obter(pontos, consultas.carregar_ar)
                    combinadas = ar_combinado.combinar_cidades(
                        cidades, series, medicoes, agora, self.s.ajuste_raio_km
                    )
                    gravados += gerador.ar_cidades(
                        s, agora, [(a.cidade, a.previsoes) for a in combinadas]
                    )
                except (httpx.HTTPError, ValueError, RuntimeError) as exc:
                    log.warning("previsão do ar indisponível: %s", exc)
        if gravados:
            log.info("alertas de clima", extra={"dados": {"novos": gravados}})
            self.disparar()

    def resumo(self) -> None:
        with sessao() as s:
            gerador.resumo_diario(s, datetime.now(UTC))

    def limpar(self) -> None:
        with sessao() as s:
            disparador.limpar(s, datetime.now(UTC))


def _seguro(funcao):  # type: ignore[no-untyped-def]
    def rodar() -> None:
        try:
            funcao()
        except Exception:
            log.exception("tarefa %s falhou", funcao.__name__)

    return rodar


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uma-vez", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    configurar_logging(settings.log_level)
    n = Notificador(settings)
    log.info(
        "notificador iniciado",
        extra={
            "dados": {
                "canais": sorted(n.canais),
                "links_assinados": bool(settings.segredo_app),
                "admin_telegram": bool(settings.telegram_admin_chat_id),
            }
        },
    )
    if not n.canais:
        log.warning("nenhum canal configurado: veja a seção Alertas do README")

    if args.uma_vez:
        n.clima()
        n.disparar()
        return

    agenda = BackgroundScheduler(timezone="UTC")
    comum = {"max_instances": 1, "coalesce": True}
    agenda.add_job(_seguro(n.disparar), "interval", seconds=30, id="disparo", **comum)
    agenda.add_job(
        _seguro(n.clima),
        "interval",
        minutes=15,
        id="clima",
        next_run_time=datetime.now(UTC),
        **comum,
    )
    agenda.add_job(
        _seguro(n.resumo), "cron", hour=7, minute=0, timezone=settings.fuso, id="resumo", **comum
    )
    agenda.add_job(
        _seguro(n.limpar), "cron", hour=3, minute=17, timezone=settings.fuso, id="limpeza", **comum
    )
    agenda.start()

    tg = n.canais.get("telegram")
    if not isinstance(tg, TelegramCanal):
        while True:
            time.sleep(3600)
    try:
        tg.chamar("deleteWebhook")  # long polling não funciona com webhook ativo
    except FalhaEnvio as exc:
        log.error("token do Telegram recusado: %s", exc)
    offset = 0
    while True:
        try:
            offset = bot.ler_updates(sessao, tg, settings, offset)
        except FalhaEnvio as exc:
            log.warning("Telegram: %s", exc)
            time.sleep(10)


if __name__ == "__main__":
    main()
