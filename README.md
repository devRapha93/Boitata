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
| 2 · Fusão e alertas | Eventos com confiança e zona; alertas por navegador, Telegram e e-mail | pronta, falta validar com dados reais |
| 2B · Fumaça e saúde | Fumaça rumo às cidades, previsão do ar pelo IQAr, sensores PurpleAir ajustando o modelo e alerta de fumaça medida (prontos); pluma do GOES-19 (próxima) | em andamento |

## Estrutura

```
backend/
  app/
    api/          API FastAPI + mapa de teste em static/index.html
    collectors/   base.py (interface comum), inpe.py, firms.py, goes19.py, registry.py
    fusion/       regras.py (agrupamento e confiança), servico.py (grava eventos)
    clima/        vento.py (grade de vento do Open-Meteo), fumaca.py (fumaça rumo às cidades),
                  qualidade_ar.py (IQAr), consultas.py (cidades, focos ativos, vento e ar)
    notificacoes/ gerador.py (alertas), disparador.py (quem recebe e entrega), canais.py
                  (Web Push, Telegram, e-mail), bot.py (comandos do Telegram), __main__.py
    core/         configuração (.env) e logs em JSON
    db/           modelos SQLAlchemy/GeoAlchemy2, sessão, gravação idempotente
    worker.py     agenda os coletores (APScheduler)
                  (o processo notificador roda com python -m app.notificacoes)
  migrations/     Alembic
  scripts/        carregar_areas.py (polígono da FLONA + zona de amortecimento)
                  backfill_firms.py (importa focos históricos)
                  carregar_regiao.py (municípios do IBGE e sedes das cidades)
                  gerar_chaves.py (chaves do navegador e segredo dos links)
  tests/          unitários e de integração com PostGIS
app/              app Android e iOS em Flutter (ver app/README.md)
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

### Medições de sensores (PurpleAir)

O modelo CAMS enxerga a região em quadrados de ~45 km e atualiza duas vezes por dia: uma
fumaça que acabou de chegar à cidade aparece com atraso, e baixa. Por isso o Boitatá usa
também os sensores PurpleAir públicos da região (o do IPAM em Santarém é um deles).

- **Coleta:** o worker procura uma vez por dia os sensores externos dentro da região e lê
  os ativos a cada `PURPLEAIR_INTERVALO_MIN` (15 min). Cada sensor é ligado à sede mais
  próxima num raio de 20 km; os mais longe aparecem só no mapa. Medições ficam 15 dias.
- **Correção:** o PurpleAir mede alto em fumaça e umidade. O valor bruto passa pela
  correção estendida da EPA (Barkjohn et al., 2021, com a extensão para fumaça de 2023),
  e leituras em que os dois canais do sensor discordam (mais de 5 µg/m³ e mais de 70%)
  são descartadas, como faz a EPA.
- **Hora atual:** onde há sensor, o "agora" é o valor medido (média da hora, de todos os
  sensores da cidade) e a média de 24 h usa as horas medidas, com pelo menos 18 horas
  válidas.
- **Ajuste do modelo:** o CAMS é multiplicado pela mediana da razão medido/previsto nas
  últimas 12 h (mínimo 3 horas, fator entre 0,3 e 8). Nas primeiras horas pesa também a
  razão da hora atual, para um pico de fumaça não sumir da previsão de +3 h. O ajuste
  perde força com o tempo (some em ~1 dia) e com a distância: cidades sem sensor a até
  80 km usam o fator do sensor mais próximo, enfraquecido. Cada horário diz a origem:
  `medicao`, `modelo_ajustado` ou `modelo`.
- **Alerta de fumaça agora:** quando um sensor mede 75 µg/m³ ou mais numa hora (5 vezes
  o limite diário da OMS), sai o aviso "Fumaça muito alta agora em …", no máximo uma vez
  a cada 6 horas por cidade. O IQAr oficial usa a média de 24 h e demoraria a reagir.
- **Sem chave:** com `PURPLEAIR_CHAVE` vazia nada muda; o Boitatá segue só com o CAMS.

Para ligar: crie uma conta em [develop.purpleair.com](https://develop.purpleair.com),
gere uma chave de **leitura** e coloque em `PURPLEAIR_CHAVE` no `.env`. A conta vem com
pontos gratuitos; as leituras gastam pontos, então não diminua muito o intervalo.

Rota da API: `GET /api/v1/sensores` (GeoJSON com a última leitura de cada sensor).

Por que não outras redes:

- **LAMBDA/UFOPA (UFOPAr):** sensores Aurassure em Santarém, Monte Alegre, Itaituba e
  Juruti, sem API pública. O caminho é pedir acesso ao laboratório
  (lambdaufopa@gmail.com); usar a API interna do site sem autorização não é uma opção.
- **Rede FioAres (Fiocruz e MMA) / MonitorAr:** há estação em Santarém, mas o MonitorAr
  não publica API documentada. Contato: monitorar@mma.gov.br.
- **WAQI (aqicn.org):** só entrega o índice americano, não a concentração, e os termos
  proíbem guardar os dados.
- **AERONET (NASA) na UFOPA:** mede a fumaça na coluna de ar (AOD), não no nível da
  rua; pode servir para validar o modelo no futuro.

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

## Alertas

O processo `notificador` (já no `docker compose up`) gera e entrega os alertas por quatro
canais gratuitos: navegador, app (Firebase), Telegram e e-mail. Cada canal só liga quando
a configuração dele existe; sem nenhuma, o sino não aparece no mapa e nada é enviado.

| Alerta | Quando | Quem recebe |
| --- | --- | --- |
| Fogo confirmado na FLONA | evento confirmado dentro da FLONA | quem marcou; chega mesmo no horário de silêncio |
| Possível foco na FLONA | só o GOES-19 viu | só a equipe, com botões "Em combate" e "Descartar" no Telegram |
| Fogo perto da FLONA | confirmado na zona de amortecimento | quem marcou |
| Fumaça a caminho | chegada estimada em até 6 h numa cidade escolhida; no máximo 1 a cada 6 h | quem escolheu a cidade; depois vem "a fumaça se afastou" |
| Qualidade do ar | IQAr Ruim ou pior nas próximas 24 h; 1 por dia por cidade | quem escolheu a cidade; depois vem "voltou a níveis aceitáveis" |
| Resumo diário | 7h, horário de Santarém | só e-mail, para quem marcou |
| Fonte parada | coletor 2 h sem sucesso | só o chat de administrador do Telegram |

Regras: um alerta nunca sai duas vezes para a mesma pessoa; no máximo 6 por hora por
pessoa (fogo na FLONA fura o limite); fora do horário de silêncio (padrão 22h às 6h) o
aviso sai na hora, dentro dele espera até 6h, e é descartado se vencer antes.

### Configurar

1. Gere as chaves e cole as três linhas no `.env`:

   ```powershell
   docker compose -f infra/docker-compose.yml run --rm api python scripts/gerar_chaves.py
   ```

   Guarde essas chaves: trocar `VAPID_*` desfaz as inscrições de navegador, e trocar
   `SEGREDO_APP` invalida os links de confirmação e de cancelamento já enviados.

2. **Telegram:** no Telegram, fale com `@BotFather`, mande `/newbot` e cole o token em
   `TELEGRAM_BOT_TOKEN`. O notificador lê as mensagens por consulta contínua (long
   polling), então funciona no seu PC sem endereço público. Para receber "fonte parada",
   mande `/id` ao bot e cole o número em `TELEGRAM_ADMIN_CHAT_ID`.

3. **App (opcional):** com o projeto Firebase criado, salve a conta de serviço em
   `segredos/firebase-conta-servico.json`. O passo a passo completo está em `app/README.md`.

4. **E-mail (opcional):** crie uma conta gratuita na Brevo (300 e-mails por dia), valide o
   remetente e copie usuário e chave SMTP para `SMTP_USUARIO` e `SMTP_SENHA`. Preencha
   `EMAIL_REMETENTE` com o endereço validado.

5. **Equipe (opcional):** defina `EQUIPE_CODIGO` e passe o código só para brigada, ICMBio
   e Secretaria de Saúde. Quem informar o código recebe também os focos preliminares.

6. Reinicie: `docker compose -f infra/docker-compose.yml up -d --build`. O log do
   notificador mostra os canais ligados:
   `docker compose -f infra/docker-compose.yml logs -f notificador`.

### Testar

- **Navegador:** abra http://localhost:8000, toque em "Ativar alertas" no rodapé do painel
  (ou no sino) e depois em "Enviar um teste". O navegador aceita `localhost` sem HTTPS;
  para outras pessoas receberem pelo navegador, o site precisa estar publicado com HTTPS.
  No iPhone, só funciona com o site adicionado à Tela de Início (iOS 16.4 ou mais novo).
- **Telegram:** sino → Telegram → "Abrir no Telegram" → Iniciar. O bot confirma na hora.
- **Ver o que saiu:** http://localhost:8000/api/v1/alertas/recentes lista os últimos
  alertas gerados; a tabela `envios` mostra cada entrega e o erro, se houve.

### Privacidade

Contato só com consentimento marcado (data e versão do texto ficam gravadas), e-mail só
depois de confirmado pelo link (pendentes são apagados em 3 dias), cancelamento em um
clique em toda mensagem, e o contato é apagado ao cancelar. Inscrições de navegador
mortas e chats que bloquearam o bot são removidos sozinhos. O formulário aceita até 5
cadastros por hora por endereço IP.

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
| Qualidade do ar (previsão) | CAMS (Copernicus) via Open-Meteo, sem chave, uso não comercial | cache de 60 min | grade de ~45 km |
| PM2.5 medido | Sensores PurpleAir, API v1 com chave de leitura | 15 min | ponto |

Cada detecção é guardada como veio (tabela `deteccoes`), com `hash_origem` único: rodar
o mesmo coletor duas vezes não duplica nada. Cada rodada fica em `execucoes_coleta`.

## Próximos passos

**Fase 1 · Coleta**
- Validar os coletores com dados reais.

**Fase 2 · Fusão e alertas**
- Validar os alertas com dados reais (o processo `notificador` e o bot já existem).
- Carregar a localização das comunidades: o cálculo da distância de cada evento até a
  mais próxima já existe, mas ainda faltam esses dados.

**Fase 2B · Fumaça e saúde**
- Identificar a pluma de fumaça nas imagens do GOES-19.
- Alertas de fumaça e de qualidade do ar já saem; falta validar com dados reais.
- Pedir ao LAMBDA/UFOPA e ao MMA (MonitorAr) acesso aos dados das estações de
  Santarém, para somar aos sensores PurpleAir.

**Fase 3 · Dashboard**
- Criar o painel web definitivo, no lugar do mapa de teste.

## Licença

O código é distribuído sob a [licença MIT](LICENSE). Os dados de satélite, vento e
qualidade do ar seguem os termos de uso de cada fonte.
