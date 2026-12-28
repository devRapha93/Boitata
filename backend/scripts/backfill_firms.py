"""Importa focos históricos do NASA FIRMS para um período (por exemplo, a última seca).

Serve para ver o sistema com dados reais fora da época de fogo e, na fase 5, para o
benchmark contra o INPE. Usa as fontes de processamento padrão (_SP) por padrão; para
os últimos dias, que ainda não têm _SP, use as _NRT.

   python -m scripts.backfill_firms --inicio 2026-08-01 --fim 2026-11-30
   python -m scripts.backfill_firms --inicio 2026-12-20 --fim 2026-12-27 --fontes VIIRS_SNPP_NRT

Rodar de novo o mesmo período não duplica nada (hash_origem).
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Iterator
from datetime import date, timedelta

import httpx

from app.collectors.firms import DIAS_MAX_POR_CONSULTA, parse_csv, url_area
from app.core.config import get_settings
from app.db import repositorio
from app.db.session import sessao

FONTES_PADRAO = "VIIRS_SNPP_SP,VIIRS_NOAA20_SP,VIIRS_NOAA21_SP,MODIS_SP"


def janelas(
    inicio: date, fim: date, passo: int = DIAS_MAX_POR_CONSULTA
) -> Iterator[tuple[date, int]]:
    """Divide [inicio, fim] em janelas de até `passo` dias: (data inicial, número de dias)."""
    atual = inicio
    while atual <= fim:
        dias = min(passo, (fim - atual).days + 1)
        yield atual, dias
        atual += timedelta(days=dias)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--inicio", type=date.fromisoformat, required=True)
    p.add_argument("--fim", type=date.fromisoformat, required=True)
    p.add_argument("--fontes", default=FONTES_PADRAO)
    args = p.parse_args()

    settings = get_settings()
    if not settings.firms_map_key:
        sys.exit("Defina FIRMS_MAP_KEY no .env")
    if args.fim < args.inicio:
        sys.exit("--fim antes de --inicio")

    total_novos = 0
    with httpx.Client(timeout=120) as cliente:
        for fonte in [f.strip() for f in args.fontes.split(",") if f.strip()]:
            for dia, n in janelas(args.inicio, args.fim):
                url = url_area(settings.firms_map_key, fonte, settings.bbox, n, dia.isoformat())
                resp = cliente.get(url)
                resp.raise_for_status()
                dets = parse_csv(resp.text, fonte, settings.bbox)
                with sessao() as s:
                    novos = repositorio.gravar_deteccoes(s, dets)
                total_novos += novos
                print(f"{fonte} {dia} +{n}d: {len(dets)} focos, {novos} novos")
                time.sleep(0.5)  # gentileza com o limite de transações do FIRMS
    print(f"Concluído: {total_novos} detecções novas.")


if __name__ == "__main__":
    main()
