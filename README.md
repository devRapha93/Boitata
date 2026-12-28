# Boitatá

O Boitatá ajuda no **combate a incêndios florestais** e na **proteção da saúde** de quem
vive no Baixo Amazonas. Ele detecta focos de fogo por satélite e prevê para quais cidades
a fumaça deve ir, para que brigadas e moradores possam agir antes que a situação piore.

- **Combate ao fogo:** reúne os focos detectados por vários satélites, agrupa-os em
  eventos e indica a confiança de cada um, para apoiar a resposta das brigadas.
- **Saúde:** cruza os focos com a previsão do vento e da qualidade do ar para antecipar a
  chegada da fumaça às cidades e ajudar a prevenir problemas de saúde.

O nome vem do boitatá, a cobra de fogo do folclore brasileiro que protege as matas de
quem as incendeia.

## Visão geral

Monitoramento de focos de incêndio na **FLONA do Tapajós** (Santarém, baixo Amazonas).
O sistema junta dados gratuitos de satélite (GOES-19, NASA FIRMS e INPE), recorta pela
área da unidade e, a partir da fase 2, avisa a brigada pelo Telegram.

As decisões de arquitetura estão em [docs/adr](docs/adr/).

## Estado atual

| Fase | Conteúdo | Situação |
| --- | --- | --- |
| 0 · Fundação | Monorepo, Docker Compose, banco, migração inicial, script da FLONA | pronta |
| 1 · Coleta | Coletores INPE, FIRMS e GOES-19, worker agendado, API de status, mapa de teste, backfill do FIRMS | pronta, falta validar com dados reais |
| 2 · Fusão e alertas | Eventos com confiança e zona (pronto); bot do Telegram (próximo) | em andamento |
| 2B · Fumaça e saúde | Fumaça rumo às cidades e previsão do ar pelo IQAr (prontos); pluma do GOES-19 e alerta de saúde (próximos) | em andamento |

## Estrutura

```
backend/
  app/
    api/          API FastAPI + mapa de teste em static/index.html
    collectors/   base.py (interface comum), inpe.py, firms.py, goes19.py, registry.py
    fusion/       regras.py (agrupamento e confiança), servico.py (grava eventos)
    clima/        vento.py (grade de vento do Open-Meteo), fumaca.py (fumaça rumo às cidades)
    core/         configuração (.env) e logs em JSON
    db/           modelos SQLAlchemy/GeoAlchemy2, sessão, gravação idempotente
    worker.py     agenda os coletores (APScheduler)
  migrations/     Alembic
  scripts/        carregar_areas.py (polígono da FLONA + zona de amortecimento)
                  backfill_firms.py (importa focos históricos)
                  carregar_regiao.py (municípios do IBGE e sedes das cidades)
  tests/          unitários e de integração com PostGIS
infra/            docker-compose.yml, Caddyfile
docs/adr/         decisões de arquitetura
frontend/         dashboard (fase 3)
```

## Como rodar (Windows, com Docker Desktop)

Pré-requisito: [Docker Desktop](https://www.docker.com/products/docker-desktop/) com WSL 2.

1. Copie `.env.example` para `.env` e preencha ao menos `POSTGRES_PASSWORD` e,
   se já tiver, `FIRMS_MAP_KEY` ([pedir chave gratuita](https://firms.modaps.eosdis.nasa.gov/api/map_key/)).
   Sem a chave, o FIRMS fica desligado e o resto funciona.

2. Suba tudo:

   ```powershell
   cd D:\Projects\Boitata\infra
   docker compose up -d --build
   docker compose logs -f worker
   ```

   O serviço `migrate` cria as tabelas antes de a API e o worker subirem.

3. Abra **http://localhost:8000** para ver o mapa de teste: FLONA, zona de
   amortecimento, focos por fonte (clique num ponto para ver os detalhes) e a saúde de
   cada coletor, com atualização automática a cada minuto. A documentação da API fica
   em http://localhost:8000/docs.

### Ver dados reais fora da época de fogo

Em dezembro quase não há focos na região. Para ver o sistema com dados reais, importe a
última seca pelo FIRMS (precisa da `FIRMS_MAP_KEY`):

```powershell
cd D:\Projects\Boitata\infra
docker compose run --rm worker python -m scripts.backfill_firms --inicio 2026-08-01 --fim 2026-11-30
```

O worker agrupa as detecções em eventos a cada 2 minutos. Para fazer isso na hora,
depois do backfill:

```powershell
docker compose run --rm worker python -m app.fusion
```

Depois escolha "Últimos 120 dias" no mapa.

## Como os eventos funcionam

Detecções a até ~2 km (mais meio pixel) de um evento e dentro de 6 horas dele entram
nesse evento; senão, criam um novo. A confiança depende de quem viu o fogo:

| Situação | Status | Confiança |
| --- | --- | --- |
| Só GOES-19, uma imagem | preliminar | 30 |
| Só GOES-19, duas ou mais imagens | preliminar | 55 |
| VIIRS, MODIS ou INPE de satélite polar | confirmado | 75 |
| Polar + GOES-19 | confirmado | 90 |
| Duas ou mais passagens polares | confirmado | +5 (até 95) |

Sem detecção nova por 24 horas, o evento fica inativo. O INPE repassando o próprio
GOES-19 não conta como confirmação independente. A zona (FLONA, amortecimento ou fora)
só é calculada depois que o polígono oficial for carregado.

## Carregar os municípios e as cidades do Baixo Amazonas

O Boitatá monitora 14 municípios, escolhidos pela direção do vento: o vento na região
vem quase sempre de leste, então o que queima a leste de Santarém é o que mais traz
fumaça para a cidade. A lista e o motivo de cada um estão em
`backend/scripts/regiao_baixo_amazonas.json` e podem ser editados.

| Direção | Municípios |
| --- | --- |
| Alvo | Santarém |
| FLONA e BR-163 (sul) | Belterra, Aveiro, Placas, Rurópolis, Mojuí dos Campos |
| Leste (vento predominante) | Monte Alegre, Prainha, Almeirim, Porto de Moz, Uruará, Medicilândia |
| Norte (dias de vento norte) | Alenquer, Curuá |

Os limites vêm da API do IBGE e a posição de cada cidade da geocodificação do
Open-Meteo, as duas gratuitas. Com o Docker no ar:

```powershell
docker compose run --rm worker python -m scripts.carregar_regiao
```

O script mostra um `REGIAO_BBOX` que cobre todos os municípios. Coloque no `.env` e rode
`docker compose up -d` para os coletores usarem a área nova.

### Fumaça a caminho das cidades

Para cada foco ativo nas últimas 6 horas, o sistema pega o vento no local do fogo. Se a
cidade está na direção para onde o vento sopra (cone de 30°, até 250 km), a fumaça pode
chegar, e o tempo estimado é distância ÷ velocidade do vento. É uma estimativa de
primeira ordem, em linha reta e com vento constante: serve para priorizar a atenção,
não mede a concentração da fumaça.

### Previsão da qualidade do ar

A aba **Qualidade do ar** mostra, para cada cidade, a previsão de PM2.5 (partículas finas
da fumaça) para agora, +3 h, +6 h, +12 h e +24 h:

- **Fonte:** previsão global do modelo CAMS (Copernicus), entregue pela API de qualidade
  do ar do Open-Meteo, gratuita para uso não comercial. Grade de ~45 km, atualizada duas
  vezes por dia; o Boitatá guarda por 1 hora.
- **Categoria:** IQAr da Resolução Conama 506/2024, calculado pela média de 24 horas,
  como define a norma (Boa até 15 µg/m³, Moderada até 50, Ruim até 75, Muito ruim até
  125, Péssima acima).
- **Aviso local:** quando há focos com fumaça a caminho da cidade antes de um horário, o
  horário ganha o aviso "⚠ fumaça". O modelo pode não ter incluído focos das últimas
  horas, então o ar pode ficar pior do que a previsão.
- **Recomendações:** o painel aponta para a nota técnica do Ministério da Saúde com as
  orientações de cada nível. O Boitatá não cria orientação médica própria.

Rota da API: `GET /api/v1/qualidade-ar`.

## Carregar o polígono da FLONA

Baixe o limite da FLONA do Tapajós no ICMBio / Cadastro Nacional de Unidades de
Conservação (shapefile, GeoPackage ou GeoJSON) e salve em `dados/` (ignorada pelo Git).
Com o banco no ar:

```powershell
cd D:\Projects\Boitata\backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[scripts,dev]"
$env:DATABASE_URL="postgresql+psycopg://boitata:SUA_SENHA@localhost:5432/boitata"
python -m scripts.carregar_areas ..\dados\flona_tapajos.shp --buffer-km 10
```

Se o arquivo tiver todas as UCs federais, informe a coluna com o nome:
`--coluna-nome NOME_DA_COLUNA`. O script imprime uma sugestão de `REGIAO_BBOX`
para colocar no `.env`.

## Desenvolvimento

```powershell
cd backend
pip install -e ".[dev]"
pytest -q            # testes unitários
ruff check . ; ruff format . ; mypy app
```

Os testes de integração usam um PostGIS real e rodam quando `TEST_DATABASE_URL` está
definida (o banco do Docker serve, com `alembic upgrade head` aplicado):

```powershell
$env:TEST_DATABASE_URL="postgresql+psycopg://boitata:SUA_SENHA@localhost:5432/boitata"
pytest -q
```

Atenção: esses testes limpam as tabelas. Use um banco separado quando já houver dados.

Rodar uma coleta única, sem agendamento, para testar as fontes:

```powershell
docker compose run --rm worker python -m app.worker --uma-vez
```

## Fontes de dados

| Fonte | Onde | Frequência | Pixel |
| --- | --- | --- | --- |
| Vento a 10 m (atual + 24 h de previsão) | Open-Meteo, sem chave, uso não comercial, atribuição CC BY 4.0 | cache de 60 min | grade de 0,5° |
| Imagem GOES-19 GeoColor (mapa) | NASA GIBS, WMS, direto no navegador | 10 min, ~40 min de atraso | 1 km |
| Imagem VIIRS cor real (mapa) | NASA GIBS, WMTS, direto no navegador | diária | 250 m |
| GOES-19 FDC (disco completo) | Bucket público `noaa-goes19` na AWS, leitura anônima | 10 min | ~2 km |
| NASA FIRMS (VIIRS SNPP, NOAA-20, NOAA-21, MODIS) | API `/api/area/csv` com MAP_KEY | algumas passagens por dia | 375 m / 1 km |
| INPE Queimadas | Arquivos `focos_10min_AAAAMMDD_HHMM.csv` em dataserver-coids.inpe.br | 10 min | varia por satélite |

Cada detecção é guardada como veio (tabela `deteccoes`), com `hash_origem` único: rodar
o mesmo coletor duas vezes não duplica nada. Cada rodada fica em `execucoes_coleta`.

## Próximos passos

**Fase 1 · Coleta**
- Validar os coletores com dados reais.

**Fase 2 · Fusão e alertas**
- Criar o processo `notifier`, com o bot do Telegram que avisa a brigada.
- Carregar a localização das comunidades: o cálculo da distância de cada evento até a
  mais próxima já existe, mas ainda faltam esses dados.

**Fase 2B · Fumaça e saúde**
- Identificar a pluma de fumaça nas imagens do GOES-19.
- Enviar alertas de saúde quando a fumaça ameaçar uma cidade.

**Fase 3 · Dashboard**
- Criar o painel web definitivo, no lugar do mapa de teste.

## Licença

O código é distribuído sob a [licença MIT](LICENSE). Os dados de satélite, vento e
qualidade do ar seguem os termos de uso de cada fonte.
