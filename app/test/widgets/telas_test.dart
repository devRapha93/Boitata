import 'dart:convert';

import 'package:boitata/app/rotas.dart';
import 'package:boitata/app/tema.dart';
import 'package:boitata/dados/push.dart';
import 'package:boitata/dominio/modelos.dart';
import 'package:boitata/telas/ar/tela_ar.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:intl/intl.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../apoio.dart';

Future<ApiFalsa> abrir(
  WidgetTester tester,
  String rota, {
  ApiFalsa? api,
  ServicoPush? push,
  Size tamanho = const Size(420, 900),
}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final servidor = api ?? ApiFalsa();
  await tester.binding.setSurfaceSize(tamanho);
  addTearDown(() => tester.binding.setSurfaceSize(null));
  await tester.pumpWidget(
    escopo(
      servidor,
      prefs,
      push: push,
      child: MaterialApp.router(
        theme: temaBoitata(),
        locale: const Locale('pt', 'BR'),
        supportedLocales: const [Locale('pt', 'BR')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        routerConfig: criarRoteador(inicial: rota),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return servidor;
}

ApiFalsa apiComEvento() => ApiFalsa({
  ...rotasPadrao(),
  '/api/v1/eventos/2': (_) => primeiroEvento(),
});

/// A lista da tela Ar; o campo de escolher cidade também tem uma área rolável.
Finder listaAr() =>
    find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)).first;

void main() {
  setUpAll(() async {
    Intl.defaultLocale = 'pt_BR';
    await initializeDateFormatting('pt_BR');
  });

  testWidgets('Fogo e fumaça: situação, cidades e focos', (tester) async {
    await abrir(tester, '/fogo');
    expect(find.text('Fogo dentro da FLONA'), findsOneWidget);
    expect(find.textContaining('Fumaça a caminho de Santarém'), findsOneWidget);
    expect(find.text('Santarém'), findsOneWidget);
    expect(find.textContaining('a caminho, de Belterra'), findsOneWidget); // origem da fumaça
    expect(find.text('3 ativos, 1 encerrados'), findsOneWidget);
    expect(find.text('FLONA'), findsOneWidget);
    expect(find.text('Amortecimento'), findsOneWidget);
    // Selo na aba Fogo com os focos ativos
    expect(find.descendant(of: find.byType(Badge), matching: find.text('3')), findsWidgets);
  });

  testWidgets('Período muda a consulta', (tester) async {
    final api = await abrir(tester, '/fogo');
    await tester.scrollUntilVisible(find.text('7 dias'), 200);
    await tester.tap(find.text('7 dias'));
    await tester.pumpAndSettle();
    expect(
      api.pedidos.where((p) => p.url.path == '/api/v1/eventos').map((p) => p.url.queryParameters['horas']),
      contains('168'),
    );
  });

  testWidgets('Tocar no foco abre os detalhes e voltar retorna', (tester) async {
    await abrir(tester, '/fogo', api: apiComEvento());
    final cartao = find.text('Confirmado').first;
    await tester.scrollUntilVisible(cartao, 200);
    await tester.tap(cartao);
    await tester.pumpAndSettle();
    expect(find.text('Foco 2'), findsOneWidget);
    expect(find.text('Dentro da FLONA'), findsOneWidget);
    expect(find.text('Ver no mapa'), findsOneWidget);
    // pageBack() procura o texto em inglês "Back"; aqui o app está em português.
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    expect(find.text('Fogo e fumaça'), findsOneWidget);
  });

  testWidgets('Qualidade do ar: cidade favorita, aviso de fumaça e troca de cidade', (tester) async {
    await abrir(tester, '/ar');
    expect(find.text('Qualidade moderada'), findsOneWidget); // Santarém, IQAr 60
    expect(find.textContaining('segue para Santarém'), findsOneWidget);
    expect(find.text('Recomendações do Ministério da Saúde'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.widgetWithText(ListTile, 'Belterra'),
      300,
      scrollable: listaAr(),
    );
    await tester.tap(find.widgetWithText(ListTile, 'Belterra'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(find.text('Qualidade ruim'), -300, scrollable: listaAr());
    expect(find.text('Qualidade ruim'), findsOneWidget);
  });

  testWidgets('Qualidade do ar: valor medido, fumaça agora e ajuste por sensor vizinho', (
    tester,
  ) async {
    await abrir(tester, '/ar');
    expect(find.textContaining('Medido às'), findsOneWidget);
    expect(find.textContaining('6,4× o limite diário da OMS'), findsOneWidget);
    expect(find.textContaining('Fumaça muito alta agora em Santarém'), findsOneWidget);
    expect(find.textContaining('(medido)'), findsOneWidget);
    expect(find.text('medido'), findsOneWidget); // rótulo do horizonte "Agora"
    expect(find.text('ajustado'), findsNWidgets(4));

    await tester.scrollUntilVisible(
      find.widgetWithText(ListTile, 'Belterra'),
      300,
      scrollable: listaAr(),
    );
    await tester.tap(find.widgetWithText(ListTile, 'Belterra'));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(
      find.textContaining('Sem sensor em Belterra'),
      -300,
      scrollable: listaAr(),
    );
    expect(find.textContaining('sensor de Santarém, a 34 km'), findsOneWidget);
    expect(find.textContaining('Fumaça muito alta agora'), findsNothing);
    expect(find.textContaining('Medido às'), findsNothing);
  });

  for (final rota in ['/fogo', '/ar']) {
    testWidgets('Tela estreita com letra grande não estoura a largura: $rota', (tester) async {
      tester.platformDispatcher.textScaleFactorTestValue = 1.5;
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      // Alta o bastante para montar a lista inteira; um estouro de layout falha o teste.
      await abrir(tester, rota, tamanho: const Size(320, 3000));
      expect(find.text(rota == '/fogo' ? 'Amortecimento' : 'Todas as cidades'), findsOneWidget);
    });
  }

  testWidgets('Cartão do sensor tocado no mapa', (tester) async {
    await initializeDateFormatting('pt_BR');
    Intl.defaultLocale = 'pt_BR';
    final sensores = SensorAr.daColecao(fixture('sensores'));
    var abriu = false;
    await tester.pumpWidget(
      MaterialApp(
        theme: temaBoitata(),
        home: Scaffold(
          body: Column(
            children: [
              CartaoSensor(sensores.last, aoVerCidade: () => abriu = true),
              CartaoSensor(sensores.first),
            ],
          ),
        ),
      ),
    );
    expect(find.textContaining('PM2.5: 96,0 µg/m³, 6,4× o limite diário da OMS'), findsOneWidget);
    expect(find.textContaining('Mede o ar de Santarém'), findsOneWidget);
    expect(find.text('Sem leitura nas últimas 2 horas.'), findsOneWidget);
    expect(find.textContaining('aparece só no mapa'), findsOneWidget);
    await tester.tap(find.text('Ver o ar em Santarém'));
    expect(abriu, isTrue);
  });

  testWidgets('Link de notificação abre a cidade pedida', (tester) async {
    await abrir(tester, '/ar?cidade=Belterra');
    expect(find.text('Qualidade ruim'), findsOneWidget);
  });

  testWidgets('Alertas sem Firebase no app explicam e oferecem o site', (tester) async {
    await abrir(tester, '/alertas');
    expect(find.text('Alertas no app chegam em breve'), findsOneWidget);
    expect(find.text('Abrir o site do Boitatá'), findsOneWidget);
    expect(find.text('Ativar alertas neste celular'), findsNothing);
  });

  testWidgets('Alertas: ativar neste celular', (tester) async {
    final api = ApiFalsa({
      ...rotasPadrao(),
      '/api/v1/alertas/config': (_) => {
        ...(fixture('config_alertas')! as Map<String, Object?>),
        'app': {'disponivel': true},
      },
      '/api/v1/dispositivos/consultar': (_) => {'inscrito': false},
      'POST /api/v1/dispositivos': (r) => {
        'inscrito': true,
        'equipe': false,
        'preferencias': (jsonDecode(r.body) as Map<String, Object?>)['preferencias'],
      },
    });
    await abrir(tester, '/alertas', api: api, push: PushFalso());
    expect(find.text('Inativo neste celular'), findsOneWidget);
    // Desmarca a qualidade do ar e ativa
    await tester.tap(find.text('Qualidade do ar Ruim ou pior'));
    await tester.pump();
    await tester.scrollUntilVisible(find.text('Ativar alertas neste celular'), 300);
    await tester.tap(find.text('Ativar alertas neste celular'));
    await tester.pumpAndSettle();
    expect(find.text('Pronto: os alertas vão chegar neste celular.'), findsOneWidget);
    final enviado = jsonDecode(api.pedidos.lastWhere((p) => p.method == 'POST' && p.url.path == '/api/v1/dispositivos').body) as Map;
    expect((enviado['preferencias'] as Map)['tipos'], ['fogo_flona', 'fumaca']);
    await tester.scrollUntilVisible(find.text('Ativo neste celular'), -300);
    expect(find.text('Ativo neste celular'), findsOneWidget);
  });

  testWidgets('Sem conexão: mostra o último dado e avisa', (tester) async {
    final api = await abrir(tester, '/fogo');
    api.semConexao = true;
    await tester.drag(find.byType(CustomScrollView), const Offset(0, 400));
    await tester.pumpAndSettle();
    expect(find.textContaining('Sem conexão: mostrando dados de'), findsWidgets);
    expect(find.text('Fogo dentro da FLONA'), findsOneWidget);
  });
}
