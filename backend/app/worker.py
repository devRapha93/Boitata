"""Processo worker: agenda e executa os coletores.

Uso:  python -m app.worker           (agenda contínua)
      python -m app.worker --uma-vez (roda cada coletor uma vez e sai; útil para testar)
"""

import argparse
import logging
from datetime import UTC, datetime

from apscheduler.schedulers.blocking import BlockingScheduler

from app.clima import consultas
from app.collectors.base import Coletor
from app.collectors.registry import coletores_ativos
from app.core.config import Settings, get_settings
from app.core.logging import configurar_logging
from app.db.session import sessao
from app.fusion.servico import processar_tudo
from app.sensores.purpleair import ClientePurpleAir
from app.sensores.servico import ColetorPurpleAir
from app.sensores.servico import limpar as limpar_medicoes

log = logging.getLogger("boitata.worker")


def rodar(coletor: Coletor) -> None:
    try:
        with sessao() as s:
            coletor.executar(s)
    except Exception:
        # Já registrado em execucoes_coleta e no log; a próxima rodada tenta de novo.
        pass


def fundir() -> None:
    try:
        with sessao() as s:
            r = processar_tudo(s)
        if r.deteccoes or r.inativados:
            log.info(
                "fusão concluída",
                extra={
                    "dados": {
                        "deteccoes": r.deteccoes,
                        "eventos_novos": r.eventos_novos,
                        "eventos_atualizados": r.eventos_atualizados,
                        "inativados": r.inativados,
                        "mudancas": [vars(m) for m in r.mudancas],
                    }
                },
            )
    except Exception:
        log.exception("fusão falhou")


def criar_coletor_sensores(settings: Settings) -> ColetorPurpleAir | None:
    if not settings.purpleair_chave:
        return None
    b = settings.bbox
    return ColetorPurpleAir(
        ClientePurpleAir(settings.purpleair_chave),
        (b.oeste, b.sul, b.leste, b.norte),
        settings.sensores_raio_cidade_km,
    )


def coletar_sensores(coletor: ColetorPurpleAir) -> None:
    try:
        with sessao() as s:
            coletor.executar(s, consultas.cidades(s))
    except Exception:
        pass  # já registrado em execucoes_coleta e no log


def limpar_sensores() -> None:
    try:
        with sessao() as s:
            limpar_medicoes(s, datetime.now(UTC))
    except Exception:
        log.exception("limpeza das medições falhou")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--uma-vez", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    configurar_logging(settings.log_level)
    coletores = coletores_ativos(settings)

    sensores = criar_coletor_sensores(settings)

    if args.uma_vez:
        for c in coletores:
            rodar(c)
        if sensores:
            coletar_sensores(sensores)
        fundir()
        return

    agenda = BlockingScheduler(timezone="UTC")
    for c in coletores:
        agenda.add_job(
            rodar,
            "interval",
            args=[c],
            minutes=c.intervalo_min,
            id=c.fonte,
            max_instances=1,  # nunca sobrepõe duas rodadas da mesma fonte
            coalesce=True,
            misfire_grace_time=60,
            next_run_time=datetime.now(UTC),
        )
        log.info("coletor agendado", extra={"dados": {"fonte": c.fonte, "min": c.intervalo_min}})
    if sensores:
        agenda.add_job(
            coletar_sensores,
            "interval",
            args=[sensores],
            minutes=settings.purpleair_intervalo_min,
            id="purpleair",
            max_instances=1,
            coalesce=True,
            next_run_time=datetime.now(UTC),
        )
        agenda.add_job(limpar_sensores, "cron", hour=4, minute=7, id="limpeza_sensores")
        log.info("sensores PurpleAir agendados")
    agenda.add_job(
        fundir,
        "interval",
        minutes=2,
        id="fusao",
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),
    )
    agenda.start()


if __name__ == "__main__":
    main()
