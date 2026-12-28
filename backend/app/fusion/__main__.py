"""Roda a fusão até não sobrar detecção sem evento:  python -m app.fusion"""

from app.core.config import get_settings
from app.core.logging import configurar_logging
from app.db.session import sessao
from app.fusion.servico import processar_tudo

if __name__ == "__main__":
    configurar_logging(get_settings().log_level)
    with sessao() as s:
        r = processar_tudo(s)
    print(
        f"{r.deteccoes} detecções processadas · {r.eventos_novos} eventos novos · "
        f"{r.eventos_atualizados} atualizados · {r.inativados} inativados · "
        f"{len(r.mudancas)} mudanças para alerta"
    )
