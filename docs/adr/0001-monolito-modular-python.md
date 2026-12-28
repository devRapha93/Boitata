# ADR 0001 — Monólito modular em Python com PostGIS

- **Status:** aceita
- **Data:** 2026-12-28

## Contexto

O Boitatá precisa ler dados de satélite (NetCDF do GOES-19, CSV do FIRMS e do INPE),
fazer operações espaciais (recorte pela FLONA, distâncias, agrupamento) e expor uma API
para o dashboard e para o bot do Telegram. O projeto é mantido por uma pessoa e deve
rodar sem custo numa única VM.

## Decisão

- **Python** no back-end inteiro (coletores, fusão, API, bot). O ecossistema de dados
  de satélite (xarray, h5netcdf, numpy, shapely, geopandas) não tem equivalente em Node.
- **TypeScript/React** apenas no front-end.
- **Um repositório, um banco (PostgreSQL + PostGIS), processos separados**: `api`,
  `worker` e, a partir da fase 2, `notifier`. Todos usam o mesmo pacote `app`.
- O `notifier` não depende da `api`: um problema no site não para os alertas.

## Consequências

- Uma linguagem só no servidor, modelos de dados definidos uma vez.
- Escala vertical numa VM é suficiente para a região. Separar serviços fica para quando
  houver necessidade real (por exemplo, cobrir várias unidades de conservação).
