"""API HTTP. Nesta fase: saúde, status das fontes, áreas e detecções brutas."""

import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from geoalchemy2.functions import ST_AsGeoJSON
from sqlalchemy import bindparam, func, select, text
from sqlalchemy.orm import Session

from app.clima import fumaca, qualidade_ar
from app.clima import vento as vento_mod
from app.core.config import get_settings
from app.core.logging import configurar_logging
from app.db.models import Area, Deteccao, Evento, ExecucaoColeta
from app.db.session import get_db

configurar_logging(get_settings().log_level)

app = FastAPI(
    title="Boitatá API",
    version="0.1.0",
    description="Monitoramento de focos de incêndio na FLONA do Tapajós.",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET"], allow_headers=["*"])

Db = Annotated[Session, Depends(get_db)]
PAGINA_MAPA = Path(__file__).parent / "static" / "index.html"


@app.get("/", include_in_schema=False)
def mapa() -> FileResponse:
    """Mapa de teste (até o dashboard da fase 3 existir)."""
    return FileResponse(PAGINA_MAPA)


@app.get("/api/v1/config", tags=["sistema"])
def config() -> dict[str, Any]:
    return {"regiao_bbox": list(get_settings().bbox)}


def _feature(geojson: str, props: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Feature", "geometry": json.loads(geojson), "properties": props}


@app.get("/health", tags=["sistema"])
def health(db: Db) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@app.get("/api/v1/status", tags=["sistema"])
def status(db: Db) -> dict[str, Any]:
    """Última rodada de cada fonte e há quanto tempo não chega dado novo."""
    sub = (
        select(ExecucaoColeta.fonte, func.max(ExecucaoColeta.inicio).label("ultima"))
        .group_by(ExecucaoColeta.fonte)
        .subquery()
    )
    ultimas = db.execute(
        select(ExecucaoColeta).join(
            sub, (ExecucaoColeta.fonte == sub.c.fonte) & (ExecucaoColeta.inicio == sub.c.ultima)
        )
    ).scalars()
    sucesso = dict(
        db.execute(
            select(ExecucaoColeta.fonte, func.max(ExecucaoColeta.inicio))
            .where(ExecucaoColeta.sucesso.is_(True))
            .group_by(ExecucaoColeta.fonte)
        ).all()
    )
    agora = datetime.now(UTC)
    fontes = []
    for e in ultimas:
        ok = sucesso.get(e.fonte)
        fontes.append(
            {
                "fonte": e.fonte,
                "ultima_execucao": e.inicio,
                "ultima_execucao_ok": e.sucesso,
                "erro": e.erro,
                "ultimo_sucesso": ok,
                "minutos_sem_sucesso": round((agora - ok).total_seconds() / 60) if ok else None,
                "cobertura_nuvem_pct": e.cobertura_nuvem_pct,
            }
        )
    return {"agora": agora, "fontes": sorted(fontes, key=lambda f: f["fonte"])}


@app.get("/api/v1/areas", tags=["mapa"])
def areas(db: Db) -> dict[str, Any]:
    linhas = db.execute(select(Area.id, Area.tipo, Area.nome, ST_AsGeoJSON(Area.geom))).all()
    return {
        "type": "FeatureCollection",
        "features": [_feature(g, {"id": i, "tipo": t, "nome": n}) for i, t, n, g in linhas],
    }


@app.get("/api/v1/deteccoes", tags=["mapa"])
def deteccoes(
    db: Db,
    horas: Annotated[int, Query(ge=1, le=24 * 366)] = 24,
    fonte: str | None = None,
    limite: Annotated[int, Query(ge=1, le=20000)] = 5000,
) -> dict[str, Any]:
    """Detecções brutas das últimas `horas`, como GeoJSON."""
    desde = datetime.now(UTC) - timedelta(hours=horas)
    consulta = (
        select(Deteccao, ST_AsGeoJSON(Deteccao.geom))
        .where(Deteccao.observado_em >= desde)
        .order_by(Deteccao.observado_em.desc())
        .limit(limite)
    )
    if fonte:
        consulta = consulta.where(Deteccao.fonte == fonte)
    return {
        "type": "FeatureCollection",
        "features": [
            _feature(
                g,
                {
                    "id": d.id,
                    "fonte": d.fonte,
                    "observado_em": d.observado_em.isoformat(),
                    "pixel_m": d.pixel_m,
                    "frp_mw": d.frp_mw,
                    "confianca_fonte": d.confianca_fonte,
                },
            )
            for d, g in db.execute(consulta).all()
        ],
    }


@app.get("/api/v1/eventos", tags=["mapa"])
def eventos(
    db: Db,
    horas: Annotated[int, Query(ge=1, le=24 * 366)] = 24,
    status: str | None = None,
    zona: str | None = None,
    limite: Annotated[int, Query(ge=1, le=20000)] = 5000,
) -> dict[str, Any]:
    """Eventos de fogo com detecção nas últimas `horas`, como GeoJSON (ponto central)."""
    desde = datetime.now(UTC) - timedelta(hours=horas)
    consulta = (
        select(Evento, ST_AsGeoJSON(Evento.geom_centro))
        .where(Evento.ultima_deteccao >= desde)
        .order_by(Evento.ultima_deteccao.desc())
        .limit(limite)
    )
    if status:
        consulta = consulta.where(Evento.status == status)
    if zona:
        consulta = consulta.where(Evento.zona == zona)
    return {
        "type": "FeatureCollection",
        "features": [
            _feature(
                g,
                {
                    "id": e.id,
                    "status": e.status,
                    "confianca": e.confianca,
                    "zona": e.zona,
                    "municipio": e.municipio,
                    "cidade_proxima": e.cidade_proxima,
                    "dist_cidade_km": round(e.dist_cidade_m / 1000, 1)
                    if e.dist_cidade_m is not None
                    else None,
                    "n_deteccoes": e.n_deteccoes,
                    "fontes": e.fontes or [],
                    "primeira_deteccao": e.primeira_deteccao.isoformat(),
                    "ultima_deteccao": e.ultima_deteccao.isoformat(),
                },
            )
            for e, g in db.execute(consulta).all()
        ],
    }


_cache_vento = vento_mod.CacheVento(validade_s=get_settings().vento_cache_min * 60)


def _carregar_vento() -> list[vento_mod.PontoVento]:
    s = get_settings()
    pontos = vento_mod.grade(s.bbox, s.vento_passo_graus)
    with httpx.Client(timeout=30) as cliente:
        return vento_mod.buscar(cliente, pontos, s.vento_horas_previsao)


def _leitura(lei: vento_mod.Leitura) -> dict[str, Any]:
    return {
        "hora": lei.hora,
        "velocidade_kmh": lei.velocidade_kmh,
        "direcao_graus": lei.direcao_graus,
        "de": vento_mod.cardinal(lei.direcao_graus),
        "para": vento_mod.cardinal(vento_mod.destino(lei.direcao_graus)),
        "rajada_kmh": lei.rajada_kmh,
    }


@app.get("/api/v1/vento", tags=["mapa"])
def vento() -> dict[str, Any]:
    """Vento a 10 m numa grade sobre a região: atual e previsão hora a hora (Open-Meteo)."""
    try:
        pontos, idade = _cache_vento.obter(_carregar_vento)
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=f"Falha ao consultar o vento: {exc}") from exc
    return {
        "type": "FeatureCollection",
        "fonte": "Open-Meteo (CC BY 4.0)",
        "idade_s": round(idade),
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [p.lon, p.lat]},
                "properties": {
                    "atual": _leitura(p.atual),
                    "previsao": [_leitura(x) for x in p.previsao],
                },
            }
            for p in pontos
        ],
    }


STATUS_ATIVOS = ("preliminar", "confirmado", "em_combate")


def _cidades(db: Session) -> list[fumaca.Cidade]:
    return [
        fumaca.Cidade(nome, lat, lon)
        for nome, lat, lon in db.execute(
            text(
                "SELECT nome, ST_Y(geom), ST_X(geom) FROM areas WHERE tipo = 'cidade' ORDER BY nome"
            )
        )
    ]


def _focos_ativos(db: Session) -> list[fumaca.FocoAtivo]:
    desde = datetime.now(UTC) - timedelta(hours=6)
    return [
        fumaca.FocoAtivo(eid, lat, lon, status, municipio)
        for eid, lat, lon, status, municipio in db.execute(
            text(
                "SELECT id, ST_Y(geom_centro), ST_X(geom_centro), status, municipio "
                "FROM eventos WHERE status IN :st AND ultima_deteccao >= :desde"
            ).bindparams(bindparam("st", expanding=True)),
            {"st": list(STATUS_ATIVOS), "desde": desde},
        )
    ]


def _ventos() -> tuple[list[vento_mod.PontoVento], bool]:
    try:
        ventos, _ = _cache_vento.obter(_carregar_vento)
        return ventos, True
    except (httpx.HTTPError, ValueError, RuntimeError):
        return [], False


@app.get("/api/v1/cidades", tags=["saude"])
def cidades(db: Db) -> dict[str, Any]:
    """Para cada cidade, os focos ativos cuja fumaça segue na direção dela com o vento atual.

    Estimativa de primeira ordem (linha reta, vento constante): serve para priorizar,
    não substitui a previsão de qualidade do ar.
    """
    lista = _cidades(db)
    focos = _focos_ativos(db)
    ventos, vento_ok = _ventos()
    saida = []
    for c in lista:
        rotas = fumaca.rotas_para_cidade(c, focos, ventos)
        saida.append(
            {
                "nome": c.nome,
                "lat": c.lat,
                "lon": c.lon,
                "focos_a_caminho": len(rotas),
                "primeira_chegada_h": rotas[0].horas_estimadas if rotas else None,
                "rotas": [asdict(r) for r in rotas[:10]],
            }
        )
    return {
        "vento_disponivel": vento_ok,
        "focos_ativos_considerados": len(focos),
        "metodo": "linha reta com o vento atual no local do foco; cone de "
        f"{fumaca.CONE_GRAUS:g}°, até {fumaca.ALCANCE_MAX_KM:g} km",
        "cidades": saida,
    }


_cache_ar = qualidade_ar.CacheSeries(validade_s=60 * 60)
URL_RECOMENDACOES = (
    "https://www.gov.br/saude/pt-br/composicao/svsa/saude-ambiental/vigiar/notas-tecnicas/"
    "nota-tecnica-no-103-2026-cgvam-dvsat-svsa-ms"
)


def _carregar_ar(pontos: list[tuple[float, float]]) -> list[qualidade_ar.Serie]:
    with httpx.Client(timeout=30) as cliente:
        return qualidade_ar.buscar(cliente, pontos)


@app.get("/api/v1/qualidade-ar", tags=["saude"])
def qualidade_do_ar(db: Db) -> dict[str, Any]:
    """Previsão de PM2.5 e IQAr por cidade: agora, +3 h, +6 h, +12 h e +24 h.

    O PM2.5 vem do modelo CAMS. A categoria do IQAr usa a média de 24 h, como define a
    Resolução Conama 506/2024. Quando o Boitatá vê focos cuja fumaça deve chegar à cidade
    antes de um horizonte, o horizonte ganha um aviso: o modelo pode não ter incluído
    focos das últimas horas.
    """
    lista = _cidades(db)
    if not lista:
        return {"cidades": [], "fonte": None, "aviso": "Nenhuma cidade carregada."}
    pontos = [(c.lat, c.lon) for c in lista]
    try:
        series = _cache_ar.obter(pontos, _carregar_ar)
    except (httpx.HTTPError, ValueError, RuntimeError) as exc:
        raise HTTPException(
            status_code=502, detail=f"Falha ao consultar a previsão do ar: {exc}"
        ) from exc
    focos = _focos_ativos(db)
    ventos, vento_ok = _ventos()
    agora = datetime.now(UTC)

    saida = []
    for c, serie in zip(lista, series, strict=True):
        rotas = fumaca.rotas_para_cidade(c, focos, ventos)
        chegada = rotas[0].horas_estimadas if rotas else None
        previsoes = []
        for p in qualidade_ar.prever(serie, agora):
            previsoes.append(
                {
                    "horizonte_h": p.horizonte_h,
                    "hora": p.hora.isoformat(),
                    "pm25": p.pm25,
                    "media24_pm25": p.media24_pm25,
                    "iqar": asdict(p.iqar) if p.iqar else None,
                    "fumaca_local_ate_aqui": chegada is not None
                    and chegada <= max(p.horizonte_h, 1),
                }
            )
        saida.append(
            {
                "nome": c.nome,
                "lat": c.lat,
                "lon": c.lon,
                "previsoes": previsoes,
                "focos_a_caminho": len(rotas),
                "primeira_chegada_h": chegada,
            }
        )
    return {
        "fonte": "CAMS (Copernicus) via Open-Meteo",
        "resolucao_km": 45,
        "vento_disponivel": vento_ok,
        "recomendacoes_url": URL_RECOMENDACOES,
        "cidades": saida,
    }
