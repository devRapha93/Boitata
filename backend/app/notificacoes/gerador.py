"""Transforma o que o Boitatá sabe em alertas, cada um gravado uma vez só.

- de_mudancas: chamado pela fusão, na mesma transação, com os eventos novos ou confirmados.
- fumaca, ar, fontes_paradas, resumo_diario: chamados pelo notificador de tempos em tempos.

A chave de deduplicação decide o que é "o mesmo alerta": gravar de novo não faz nada.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from app.clima import consultas, fumaca, qualidade_ar
from app.clima.vento import PontoVento
from app.core.config import get_settings

if TYPE_CHECKING:
    from app.fusion.servico import Mudanca

log = logging.getLogger(__name__)

BLOCO_FUMACA = timedelta(hours=6)  # no máximo um aviso de fumaça por cidade a cada 6 h
CHEGADA_MAX_H = 6.0
IQAR_LIMITE = 80  # acima disso é Ruim ou pior
ESPERA_NORMALIZAR = timedelta(minutes=30)  # evita "voltou ao normal" logo depois do aviso
FONTE_PARADA_APOS = timedelta(hours=2)

NOMES_FONTES = {"goes19": "GOES-19", "inpe": "INPE", "modis": "MODIS", "purpleair": "PurpleAir"}
LIMITE_OMS_24H = 15.0
FUMACA_MEDIDA_ALTA = 75.0  # µg/m³ na hora: 5 vezes a diretriz diária da OMS

_SQL_INSERIR = text(
    """
    INSERT INTO alertas (tipo, chave_dedupe, evento_id, cidade, prioridade, titulo, corpo, url,
                         relacionado_id, valido_ate)
    VALUES (:tipo, :chave, :evento_id, :cidade, :prioridade, :titulo, :corpo, :url,
            :relacionado_id, :valido_ate)
    ON CONFLICT (chave_dedupe) DO NOTHING
    RETURNING id
    """
)


def inserir(
    sessao: Session,
    *,
    tipo: str,
    chave: str,
    titulo: str,
    corpo: str,
    url: str,
    valido_ate: datetime,
    evento_id: int | None = None,
    cidade: str | None = None,
    prioridade: str = "normal",
    relacionado_id: int | None = None,
) -> int | None:
    """Grava o alerta e devolve o id, ou None se a chave já existia."""
    return sessao.execute(
        _SQL_INSERIR,
        {
            "tipo": tipo,
            "chave": chave,
            "evento_id": evento_id,
            "cidade": cidade,
            "prioridade": prioridade,
            "titulo": titulo[:200],
            "corpo": corpo,
            "url": url[:300],
            "relacionado_id": relacionado_id,
            "valido_ate": valido_ate,
        },
    ).scalar()


def _hora_local(t: datetime) -> datetime:
    return t.astimezone(ZoneInfo(get_settings().fuso))


def _nomes_fontes(fontes: list[str] | None) -> str:
    nomes = []
    for f in fontes or []:
        nome = NOMES_FONTES.get(f, "VIIRS" if f.startswith("viirs") else f.upper())
        if nome not in nomes:
            nomes.append(nome)
    return ", ".join(nomes)


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


# --- Eventos de fogo (fusão) ---------------------------------------------------------------


def de_mudancas(sessao: Session, mudancas: list[Mudanca], agora: datetime) -> int:
    """Alertas de fogo a partir das mudanças de uma rodada da fusão. Devolve quantos gravou."""
    ids = sorted({m.evento_id for m in mudancas})
    if not ids:
        return 0
    linhas = sessao.execute(
        text(
            """
            SELECT id, status, zona, municipio, n_deteccoes, fontes, primeira_deteccao,
                   cidade_proxima, dist_cidade_m
            FROM eventos WHERE id IN :ids
            """
        ).bindparams(bindparam("ids", expanding=True)),
        {"ids": ids},
    ).all()
    gravados = 0
    for ev in linhas:
        if ev.zona not in ("flona", "buffer") or ev.status not in ("preliminar", "confirmado"):
            continue
        hora = _hora_local(ev.primeira_deteccao).strftime("%H:%M")
        fontes = _nomes_fontes(ev.fontes)
        deteccoes = _plural(ev.n_deteccoes, "detecção", "detecções")
        url = f"/?evento={ev.id}"
        onde = f" em {ev.municipio}" if ev.municipio else ""
        if ev.zona == "flona" and ev.status == "confirmado":
            novo = inserir(
                sessao,
                tipo="fogo_flona",
                chave=f"fogo_flona:{ev.id}",
                titulo="Fogo confirmado dentro da FLONA",
                corpo=(
                    f"Foco dentro da FLONA do Tapajós{onde}: {deteccoes} ({fontes}), "
                    f"primeira às {hora}."
                ),
                url=url,
                valido_ate=agora + timedelta(hours=12),
                evento_id=ev.id,
                prioridade="alta",
            )
        elif ev.zona == "flona":
            novo = inserir(
                sessao,
                tipo="fogo_preliminar",
                chave=f"fogo_preliminar:{ev.id}",
                titulo="Possível foco dentro da FLONA",
                corpo=(
                    f"Detecção só do satélite geoestacionário{onde}, às {hora}. "
                    "Aguardando confirmação por um satélite de órbita polar."
                ),
                url=url,
                valido_ate=agora + timedelta(hours=6),
                evento_id=ev.id,
                prioridade="alta",
            )
        elif ev.status == "confirmado":
            novo = inserir(
                sessao,
                tipo="fogo_buffer",
                chave=f"fogo_buffer:{ev.id}",
                titulo="Fogo confirmado perto da FLONA",
                corpo=(
                    f"Foco na zona de amortecimento da FLONA{onde}: {deteccoes} ({fontes}), "
                    f"primeira às {hora}."
                ),
                url=url,
                valido_ate=agora + timedelta(hours=12),
                evento_id=ev.id,
            )
        else:
            continue
        gravados += novo is not None
    return gravados


# --- Normalização --------------------------------------------------------------------------


def _ultimo_aberto(
    sessao: Session, tipo: str, tipo_ok: str, cidade: str, agora: datetime
) -> int | None:
    """Último alerta `tipo` da cidade ainda sem o "voltou ao normal" correspondente."""
    linha = sessao.execute(
        text(
            """
            SELECT a.id, a.criado_em FROM alertas a
            WHERE a.tipo = :tipo AND a.cidade = :cidade
            ORDER BY a.criado_em DESC, a.id DESC LIMIT 1
            """
        ),
        {"tipo": tipo, "cidade": cidade},
    ).first()
    if linha is None or linha.criado_em > agora - ESPERA_NORMALIZAR:
        return None
    fechado = sessao.execute(
        text("SELECT 1 FROM alertas WHERE tipo = :t AND relacionado_id = :id"),
        {"t": tipo_ok, "id": linha.id},
    ).first()
    return None if fechado else linha.id


def _quando(horas: float) -> str:
    if horas < 1:
        return "menos de 1 hora"
    h = round(horas)
    return _plural(h, "hora", "horas")


# --- Fumaça --------------------------------------------------------------------------------


def fumaca_cidades(sessao: Session, agora: datetime, ventos: list[PontoVento]) -> int:
    """Aviso quando a fumaça de focos ativos deve chegar a uma cidade em até 6 h."""
    if not ventos:
        return 0  # sem vento não dá para dizer nem que chega nem que se afastou
    focos = consultas.focos_ativos(sessao, agora)
    bloco = int(agora.timestamp() // BLOCO_FUMACA.total_seconds())
    gravados = 0
    for cidade in consultas.cidades(sessao):
        rotas = fumaca.rotas_para_cidade(cidade, focos, ventos)
        proximas = [r for r in rotas if r.horas_estimadas <= CHEGADA_MAX_H]
        url = f"/?cidade={quote(cidade.nome)}"
        if proximas:
            origens = sorted({r.municipio_origem for r in proximas if r.municipio_origem})
            de_onde = f" Origem: {', '.join(origens)}." if origens else ""
            focos_txt = _plural(len(proximas), "foco", "focos")
            novo = inserir(
                sessao,
                tipo="fumaca",
                chave=f"fumaca:{cidade.nome}:{bloco}",
                titulo=f"Fumaça a caminho de {cidade.nome}",
                corpo=(
                    f"Fumaça de {focos_txt} segue para {cidade.nome} com o vento atual; "
                    f"chegada estimada em cerca de {_quando(proximas[0].horas_estimadas)}."
                    f"{de_onde} Pessoas com asma, crianças e idosos devem evitar esforço "
                    "ao ar livre."
                ),
                url=url,
                valido_ate=agora + BLOCO_FUMACA,
                cidade=cidade.nome,
            )
            gravados += novo is not None
        elif not rotas:
            aberto = _ultimo_aberto(sessao, "fumaca", "fumaca_ok", cidade.nome, agora)
            if aberto:
                novo = inserir(
                    sessao,
                    tipo="fumaca_ok",
                    chave=f"fumaca_ok:{aberto}",
                    titulo=f"Fumaça se afastou de {cidade.nome}",
                    corpo=(
                        f"Com o vento atual, nenhum foco ativo tem fumaça seguindo para "
                        f"{cidade.nome}."
                    ),
                    url=url,
                    valido_ate=agora + timedelta(hours=12),
                    cidade=cidade.nome,
                    relacionado_id=aberto,
                )
                gravados += novo is not None
    return gravados


# --- Qualidade do ar -----------------------------------------------------------------------


def _quando_hora(p: qualidade_ar.Previsao, agora: datetime) -> str:
    if p.horizonte_h == 0:
        return "agora"
    local = _hora_local(p.hora)
    dia = "hoje" if local.date() == _hora_local(agora).date() else "amanhã"
    return f"{dia} às {local.hour}h"


def ar_cidades(
    sessao: Session,
    agora: datetime,
    pares: list[tuple[fumaca.Cidade, qualidade_ar.Serie]]
    | list[tuple[fumaca.Cidade, list[qualidade_ar.Previsao]]],
) -> int:
    """Aviso quando o IQAr das próximas 24 h for Ruim ou pior (1 por dia por cidade).

    Aceita a série do modelo (calcula a previsão) ou a previsão já combinada com sensores.
    """
    dia = _hora_local(agora).date().isoformat()
    gravados = 0
    for cidade, dado in pares:
        brutas = dado if isinstance(dado, list) else qualidade_ar.prever(dado, agora)
        previsoes = [p for p in brutas if p.iqar is not None]
        if not previsoes:
            continue
        url = f"/?cidade={quote(cidade.nome)}&aba=ar"
        ruins = [p for p in previsoes if p.iqar and p.iqar.indice > IQAR_LIMITE]
        if ruins:
            pior = max(ruins, key=lambda p: p.iqar.indice if p.iqar else 0)
            assert pior.iqar is not None
            medido = pior.horizonte_h == 0 and pior.base == "medicao"
            novo = inserir(
                sessao,
                tipo="ar",
                chave=f"ar:{cidade.nome}:{dia}",
                titulo=(
                    f"Ar {pior.iqar.nome.lower()} agora em {cidade.nome}"
                    if medido
                    else f"Ar previsto {pior.iqar.nome.lower()} em {cidade.nome}"
                ),
                corpo=(
                    f"Qualidade do ar {pior.iqar.nome.lower()} em {cidade.nome} "
                    f"{_quando_hora(pior, agora)} (IQAr {pior.iqar.indice}, PM2.5 médio de "
                    f"24 h {pior.media24_pm25:g} µg/m³). Veja no mapa as recomendações do "
                    "Ministério da Saúde."
                ),
                url=url,
                valido_ate=agora + timedelta(hours=24),
                cidade=cidade.nome,
            )
            gravados += novo is not None
        else:
            aberto = _ultimo_aberto(sessao, "ar", "ar_ok", cidade.nome, agora)
            if aberto:
                atual = previsoes[0].iqar
                assert atual is not None
                novo = inserir(
                    sessao,
                    tipo="ar_ok",
                    chave=f"ar_ok:{aberto}",
                    titulo=f"Ar volta a níveis aceitáveis em {cidade.nome}",
                    corpo=(
                        f"A previsão para as próximas 24 h em {cidade.nome} não passa de "
                        f"Moderada. Agora: {atual.nome} (IQAr {atual.indice})."
                    ),
                    url=url,
                    valido_ate=agora + timedelta(hours=12),
                    cidade=cidade.nome,
                    relacionado_id=aberto,
                )
                gravados += novo is not None
    return gravados


# --- Fontes paradas (só administrador) -----------------------------------------------------


def fontes_paradas(sessao: Session, agora: datetime) -> int:
    linhas = sessao.execute(
        text(
            """
            SELECT fonte,
                   max(inicio) AS ultima,
                   max(inicio) FILTER (WHERE sucesso) AS ultimo_ok,
                   (array_agg(erro ORDER BY inicio DESC))[1] AS erro
            FROM execucoes_coleta
            WHERE inicio >= :desde
            GROUP BY fonte
            """
        ),
        {"desde": agora - timedelta(days=2)},
    ).all()
    bloco = int(agora.timestamp() // BLOCO_FUMACA.total_seconds())
    gravados = 0
    for r in linhas:
        if r.ultima < agora - timedelta(minutes=30):
            continue  # o worker não está rodando: não é a fonte que parou
        if r.ultimo_ok and r.ultimo_ok >= agora - FONTE_PARADA_APOS:
            continue
        desde = (
            f"desde {_hora_local(r.ultimo_ok).strftime('%d/%m %H:%M')}"
            if r.ultimo_ok
            else "nos últimos 2 dias"
        )
        novo = inserir(
            sessao,
            tipo="fonte_parada",
            chave=f"fonte:{r.fonte}:{bloco}",
            titulo=f"{NOMES_FONTES.get(r.fonte, r.fonte)} sem dados",
            corpo=f"Nenhuma coleta com sucesso {desde}. Último erro: {(r.erro or '-')[:300]}",
            url="/",
            valido_ate=agora + BLOCO_FUMACA,
        )
        gravados += novo is not None
    return gravados


# --- Resumo diário (e-mail) ----------------------------------------------------------------


def resumo_diario(sessao: Session, agora: datetime) -> int:
    hoje = _hora_local(agora).date()
    c = sessao.execute(
        text(
            """
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE zona = 'flona') AS flona,
                   count(*) FILTER (WHERE status IN ('confirmado', 'em_combate', 'extinto')
                                    OR (status = 'inativo' AND confianca >= 75)) AS confirmados
            FROM eventos WHERE ultima_deteccao >= :desde AND status <> 'descartado'
            """
        ),
        {"desde": agora - timedelta(hours=24)},
    ).one()
    if c.total == 0:
        situacao = "Nenhum foco de fogo na região monitorada nas últimas 24 horas."
    else:
        situacao = (
            f"Nas últimas 24 horas: {_plural(c.total, 'foco', 'focos')} na região, "
            f"{c.confirmados} confirmados por mais de um satélite, "
            f"{c.flona} dentro da FLONA do Tapajós."
        )
    novo = inserir(
        sessao,
        tipo="resumo",
        chave=f"resumo:{hoje.isoformat()}",
        titulo=f"Boitatá: resumo de {hoje.strftime('%d/%m')}",
        corpo=situacao,
        url="/",
        valido_ate=agora + timedelta(hours=6),
    )
    return int(novo is not None)


# --- Fumaça medida agora (sensor) ----------------------------------------------------------


def ar_medido(sessao: Session, agora: datetime, medicoes: dict[str, Any]) -> int:
    """Aviso quando um sensor mede fumaça muito alta na hora, antes de a média de 24 h subir.

    O IQAr oficial usa a média de 24 h e demora a reagir; este aviso olha a hora atual.
    `medicoes` vem de app.sensores.servico.medicoes_por_cidade.
    """
    bloco = int(agora.timestamp() // BLOCO_FUMACA.total_seconds())
    gravados = 0
    for nome, m in medicoes.items():
        if m.pm25_hora is None or m.pm25_hora < FUMACA_MEDIDA_ALTA:
            continue
        vezes = m.pm25_hora / LIMITE_OMS_24H
        novo = inserir(
            sessao,
            tipo="ar_medido",
            chave=f"ar_medido:{nome}:{bloco}",
            titulo=f"Fumaça muito alta agora em {nome}",
            corpo=(
                f"Sensor em {nome} mede {m.pm25_hora:g} µg/m³ de PM2,5, cerca de "
                f"{vezes:.0f} vezes o limite diário recomendado pela OMS. Feche portas e "
                "janelas, evite sair e use máscara PFF2 se precisar. Crianças, idosos, "
                "gestantes e quem tem asma ou doença do coração devem ficar em casa."
            ),
            url=f"/?cidade={quote(nome)}&aba=ar",
            valido_ate=agora + timedelta(hours=3),
            cidade=nome,
        )
        gravados += novo is not None
    return gravados
