# Boitatá · app (Flutter)

App Android e iOS do Boitatá: mapa dos focos de fogo na FLONA do Tapajós, fumaça a caminho
das cidades do Baixo Amazonas, qualidade do ar (IQAr) e alertas por notificação.

Usa a mesma API do site (`backend/`). Não tem login e não envia nome, telefone nem
localização para o servidor: só o código de notificação do celular e as escolhas de alerta.

## Telas

| Aba | O que mostra |
| --- | --- |
| Mapa | Focos (cor pelo status), FLONA e zona de amortecimento, cidades, setas de vento e o caminho estimado da fumaça. Alterna para a imagem de satélite VIIRS de ontem. |
| Fogo | A situação agora, cidades com fumaça a caminho, lista de focos por período (6 h a 7 dias) e a saúde das fontes de satélite. |
| Ar | IQAr da cidade agora e em +3, +6, +12 e +24 h, aviso quando há fumaça de foco próximo, o que fazer, e todas as cidades. |
| Alertas | Ativar notificações neste celular, escolher tipos, cidades (ou a mais perto pelo GPS), horário de silêncio e código de equipe. |

O foco abre em tela própria, também a partir da notificação, com status, confiança,
satélites, município, cidade mais próxima, "Como chegar" e cópia das coordenadas.

Sem internet, o app mostra o último dado recebido com a hora, e avisa que está sem conexão.

## Arquitetura

```
lib/
  main.dart            inicia Intl, Firebase (opcional), Riverpod e as notificações
  app/                 tema (paleta da web), rotas (go_router), links das notificações
  core/                cliente HTTP, cache local, formatos pt-BR, geodésia
  dominio/             modelos da API, frase de situação, textos de saúde do IQAr
  dados/               repositório (rede + cache), push (Firebase), notificações locais
  estado/              provedores Riverpod e o controle dos alertas
  componentes/         cartões, selos e estados de erro, vazio e carregando
  telas/               mapa, fogo, evento, ar, alertas, sobre
test/
  fixtures/            respostas reais da API (contrato entre app e servidor)
  unidade/             modelos, situação, formatos, links, camadas do mapa, repositório, alertas
  widgets/             telas de ponta a ponta com a API falsa
tool/configurar_plataformas.dart   ajusta android/ e ios/ depois do flutter create
plataformas/          ícones do app e silhueta da notificação
```

Decisões:

- **Riverpod 3** sem geração de código; **go_router** com uma pilha por aba.
- **Firebase opcional**: as chaves entram por `--dart-define-from-file`, sem
  `google-services.json`. Sem elas o app funciona inteiro, menos os alertas.
- **Cache local** da última resposta boa de cada rota (SharedPreferences): o app abre no
  meio do rio, sem sinal, com a hora do dado à vista.
- **Mapa MapLibre**, o mesmo motor do site, com o mapa base OpenFreeMap (gratuito, sem chave).

## Rodar no seu PC (Windows)

Pré-requisitos: Flutter 3.32 ou mais novo (`flutter --version`), Android Studio com um
emulador ou um celular com depuração USB, e a API rodando (`docker compose up`).

```powershell
cd D:\Projects\Boitata\app

# 1. Gera as pastas android/ e ios/ e aplica os ajustes do Boitatá
flutter create --org br.com.raodevlab --project-name boitata --platforms android,ios .
dart run tool/configurar_plataformas.dart

# 2. Dependências e checagens
flutter pub get
flutter analyze
flutter test

# 3. Rodar no emulador (a API do PC aparece como 10.0.2.2 dentro do emulador)
flutter run
```

O `flutter create` não apaga o `lib/` nem o `pubspec.yaml` que já existem; ele só cria o que
falta.

### Testar num celular de verdade

1. Crie `infra/.env` com `API_ENDERECO=0.0.0.0` e rode `docker compose up -d api` em `infra/`
   (o Compose não lê o `.env` da raiz para isso). A API fica exposta na rede local: use só em
   Wi-Fi de casa ou do trabalho.
2. Descubra o IP do PC (`ipconfig`, algo como `192.168.0.10`).
3. Rode com o endereço:
   `flutter run --dart-define=API_URL=http://192.168.0.10:8000`
   ou troque depois em Sobre → Trocar servidor.

## Ligar os alertas (Firebase)

1. Crie um projeto em https://console.firebase.google.com (plano gratuito Spark).
2. Adicione um app Android com o pacote `br.com.raodevlab.boitata` (e um iOS com o mesmo
   bundle, se for publicar no iPhone).
3. Copie `config/firebase.exemplo.json` para `config/firebase.json` e preencha com os dados
   de Configurações do projeto → Seus apps (chave da API, ID do projeto, ID do remetente e
   ID do app). Esse arquivo fica fora do Git.
4. Rode com: `flutter run --dart-define-from-file=config/firebase.json`
5. No servidor: Configurações do projeto → Contas de serviço → Gerar nova chave privada.
   Salve o JSON em `segredos/firebase-conta-servico.json` (na raiz do projeto, fora do Git)
   e reinicie o Docker. A aba Alertas do app passa a mostrar "Ativar".

No iPhone, além disso: conta Apple Developer, a chave APNs enviada ao Firebase, e as
capacidades Push Notifications e Background Modes no Xcode.

## Testes

`flutter test` roda os testes de unidade e de tela com uma API falsa que responde com os
arquivos de `test/fixtures/`. Esses arquivos foram gerados chamando a API real; se o
formato de uma rota mudar no servidor, gere de novo (ver `test/fixtures/LEIA-ME.md`).
