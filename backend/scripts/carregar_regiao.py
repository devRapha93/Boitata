"""Carrega os municípios monitorados (limites do IBGE) e a sede de cada um (ponto da cidade).

Os municípios e o motivo de cada um estão em scripts/regiao_baixo_amazonas.json.
Precisa de internet: limites pela API de malhas do IBGE, sedes pela geocodificação do
Open-Meteo (gratuita, sem chave). Rode de dentro de backend/ ou pelo Docker:

   docker compose run --rm worker python -m scripts.carregar_regiao

Pode ser rodado de novo: substitui os municípios e cidades já gravados.
No fim, sugere um REGIAO_BBOX que cobre todos os municípios.
"""

from __future__ import annotations

import argparse
import json
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from sqlalchemy import delete, text

URL_MUNICIPIOS_PA = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/15/municipios"
URL_MALHA = "https://servicodados.ibge.gov.br/api/v3/malhas/municipios/{id}"
URL_GEOCODIFICACAO = "https://geocoding-api.open-meteo.com/v1/search"
ARQUIVO_PADRAO = Path(__file__).with_name("regiao_baixo_amazonas.json")


def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return " ".join(s.lower().split())


@dataclass
class Municipio:
    nome: str
    papel: str
    motivo: str
    ibge: int
    limite: BaseGeometry
    sede: tuple[float, float]  # (lat, lon)


def codigos_ibge(cliente: httpx.Client) -> dict[str, int]:
    r = cliente.get(URL_MUNICIPIOS_PA)
    r.raise_for_status()
    return {normalizar(m["nome"]): int(m["id"]) for m in r.json()}


def limite(cliente: httpx.Client, codigo: int) -> BaseGeometry:
    r = cliente.get(
        URL_MALHA.format(id=codigo),
        params={"formato": "application/vnd.geo+json", "qualidade": "intermediaria"},
    )
    r.raise_for_status()
    feicoes = r.json()["features"]
    if not feicoes:
        raise RuntimeError(f"IBGE não devolveu limite para o município {codigo}")
    return shape(feicoes[0]["geometry"])


def sede(cliente: httpx.Client, nome: str, limite_mun: BaseGeometry) -> tuple[float, float]:
    """Ponto da cidade no Pará. Prefere o resultado que cai dentro do próprio município."""
    from shapely.geometry import Point

    r = cliente.get(
        URL_GEOCODIFICACAO,
        params={"name": nome, "count": 10, "language": "pt", "countryCode": "BR"},
    )
    r.raise_for_status()
    candidatos = [
        c
        for c in r.json().get("results", [])
        if normalizar(c.get("admin1", "")) == "para" and normalizar(c["name"]) == normalizar(nome)
    ]
    dentro = [c for c in candidatos if limite_mun.contains(Point(c["longitude"], c["latitude"]))]
    escolhido = (dentro or candidatos or [None])[0]
    if escolhido is None:
        # Sem geocodificação: usa um ponto garantidamente dentro do município.
        p = limite_mun.representative_point()
        print(f"  aviso: sede de {nome} não encontrada; usando ponto interno do município")
        return p.y, p.x
    return float(escolhido["latitude"]), float(escolhido["longitude"])


def montar(cliente: httpx.Client, itens: list[dict[str, Any]]) -> list[Municipio]:
    codigos = codigos_ibge(cliente)
    saida: list[Municipio] = []
    for item in itens:
        codigo = codigos.get(normalizar(item["nome"]))
        if codigo is None:
            raise SystemExit(f"Município não encontrado no IBGE (Pará): {item['nome']}")
        lim = limite(cliente, codigo)
        lat, lon = sede(cliente, item["nome"], lim)
        saida.append(
            Municipio(item["nome"], item["papel"], item["motivo"], codigo, lim, (lat, lon))
        )
        print(f"  {item['nome']}: IBGE {codigo}, sede em {lat:.4f}, {lon:.4f}")
    return saida


def bbox_sugerido(municipios: list[Municipio], folga: float = 0.1) -> str:
    o = min(m.limite.bounds[0] for m in municipios) - folga
    s = min(m.limite.bounds[1] for m in municipios) - folga
    e = max(m.limite.bounds[2] for m in municipios) + folga
    n = max(m.limite.bounds[3] for m in municipios) + folga
    return f"{o:.2f},{s:.2f},{e:.2f},{n:.2f}"


def gravar(municipios: list[Municipio]) -> None:
    from app.db.models import Area
    from app.db.session import sessao

    with sessao() as s:
        s.execute(delete(Area).where(Area.tipo.in_(["municipio", "cidade"])))
        for m in municipios:
            s.execute(
                text(
                    "INSERT INTO areas (tipo, nome, geom) VALUES "
                    "('municipio', :nome, ST_Multi(ST_GeomFromText(:wkt, 4326)))"
                ),
                {"nome": m.nome, "wkt": m.limite.wkt},
            )
            s.execute(
                text(
                    "INSERT INTO areas (tipo, nome, geom) VALUES "
                    "('cidade', :nome, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))"
                ),
                {"nome": m.nome, "lat": m.sede[0], "lon": m.sede[1]},
            )


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--arquivo", type=Path, default=ARQUIVO_PADRAO)
    args = p.parse_args()
    itens = json.loads(args.arquivo.read_text(encoding="utf-8"))["municipios"]
    print(f"Buscando {len(itens)} municípios no IBGE e as sedes no Open-Meteo...")
    with httpx.Client(timeout=60) as cliente:
        municipios = montar(cliente, itens)
    gravar(municipios)
    print(f"{len(municipios)} municípios e cidades gravados.")
    print(f"Sugestão de REGIAO_BBOX para o .env: {bbox_sugerido(municipios)}")


if __name__ == "__main__":
    sys.exit(main())
