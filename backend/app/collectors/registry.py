"""Monta a lista de coletores ativos conforme a configuração."""

import logging

from app.collectors.base import Coletor
from app.collectors.firms import ColetorFirms
from app.collectors.goes19 import ColetorGoes19
from app.collectors.inpe import ColetorInpe
from app.core.config import Settings

log = logging.getLogger(__name__)


def coletores_ativos(settings: Settings) -> list[Coletor]:
    ativos: list[Coletor] = [ColetorInpe(settings), ColetorGoes19(settings)]
    if settings.firms_map_key:
        ativos.append(ColetorFirms(settings))
    else:
        log.warning("FIRMS desativado: defina FIRMS_MAP_KEY no .env")
    return ativos
