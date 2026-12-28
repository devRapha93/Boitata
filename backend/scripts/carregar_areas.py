"""Carrega o polígono oficial da FLONA do Tapajós e gera a zona de amortecimento.

1. Baixe o limite da unidade no ICMBio/CNUC (shapefile, GeoPackage ou GeoJSON).
   Pode vir um arquivo com todas as UCs federais: o script filtra pelo nome.
2. Rode, de dentro de backend/ (precisa das dependências do grupo "scripts"):

   python -m scripts.carregar_areas caminho/do/arquivo.shp
   python -m scripts.carregar_areas ucs.shp --coluna-nome NOME_UC1 --buffer-km 10

O script substitui as áreas "flona" e "buffer" existentes, então pode ser rodado de novo.
"""

from __future__ import annotations

import argparse
import sys
import unicodedata

from sqlalchemy import delete, text

from app.db.models import Area
from app.db.session import sessao

# SIRGAS 2000 / UTM zona 21S: projeção métrica adequada para a região de Santarém.
EPSG_METRICO = 31981
NOME_PADRAO = "tapajos"


def _normalizar(valor: object) -> str:
    s = unicodedata.normalize("NFKD", str(valor)).encode("ascii", "ignore").decode()
    return s.lower()


def main() -> None:
    import geopandas as gpd

    p = argparse.ArgumentParser()
    p.add_argument("arquivo")
    p.add_argument("--coluna-nome", help="coluna com o nome da UC, se o arquivo tiver várias")
    p.add_argument("--filtro", default=NOME_PADRAO, help="trecho do nome a procurar")
    p.add_argument("--buffer-km", type=float, default=10.0)
    args = p.parse_args()

    gdf = gpd.read_file(args.arquivo)
    if gdf.crs is None:
        sys.exit("O arquivo não informa o sistema de coordenadas (CRS).")

    if len(gdf) > 1:
        if not args.coluna_nome:
            sys.exit(
                f"O arquivo tem {len(gdf)} feições. Use --coluna-nome. "
                f"Colunas disponíveis: {', '.join(gdf.columns)}"
            )
        mascara = gdf[args.coluna_nome].map(_normalizar).str.contains(args.filtro)
        gdf = gdf[mascara & gdf[args.coluna_nome].map(_normalizar).str.contains("floresta|flona")]
        if gdf.empty:
            sys.exit(f"Nenhuma feição com '{args.filtro}' em {args.coluna_nome}.")
        print(f"Selecionadas {len(gdf)} feição(ões): {list(gdf[args.coluna_nome])}")

    metrico = gdf.to_crs(EPSG_METRICO)
    flona = metrico.union_all()
    buffer = flona.buffer(args.buffer_km * 1000)
    flona_wgs = gpd.GeoSeries([flona], crs=EPSG_METRICO).to_crs(4326).iloc[0]
    buffer_wgs = gpd.GeoSeries([buffer], crs=EPSG_METRICO).to_crs(4326).iloc[0]

    area_km2 = flona.area / 1e6
    print(f"Área da FLONA: {area_km2:,.0f} km²  |  buffer: {args.buffer_km} km")
    oeste, sul, leste, norte = buffer_wgs.bounds
    print(
        f"Sugestão de REGIAO_BBOX (buffer + folga): "
        f"{oeste - 0.1:.2f},{sul - 0.1:.2f},{leste + 0.1:.2f},{norte + 0.1:.2f}"
    )

    with sessao() as s:
        s.execute(delete(Area).where(Area.tipo.in_(["flona", "buffer"])))
        for tipo, nome, geom in (
            ("flona", "FLONA do Tapajós", flona_wgs),
            ("buffer", f"Zona de amortecimento {args.buffer_km:g} km", buffer_wgs),
        ):
            s.execute(
                text(
                    "INSERT INTO areas (tipo, nome, geom) "
                    "VALUES (:tipo, :nome, ST_Multi(ST_GeomFromText(:wkt, 4326)))"
                ),
                {"tipo": tipo, "nome": nome, "wkt": geom.wkt},
            )
    print("Áreas gravadas.")


if __name__ == "__main__":
    main()
