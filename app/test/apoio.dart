import 'dart:convert';
import 'dart:io';

import 'package:boitata/core/api.dart';
import 'package:boitata/dados/push.dart';
import 'package:boitata/estado/provedores.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// JSON de exemplo gerado a partir da API real do Boitatá (ver test/fixtures/LEIA-ME.md).
Object? fixture(String nome) => jsonDecode(File('test/fixtures/$nome.json').readAsStringSync());

/// Rotas padrão da API falsa: cada caminho devolve o seu fixture.
Map<String, Object? Function(http.Request)> rotasPadrao() => {
  '/api/v1/eventos': (_) => fixture('eventos'),
  '/api/v1/cidades': (_) => fixture('cidades'),
  '/api/v1/qualidade-ar': (_) => fixture('qualidade_ar'),
  '/api/v1/vento': (_) => fixture('vento'),
  '/api/v1/sensores': (_) => fixture('sensores'),
  '/api/v1/status': (_) => fixture('status'),
  '/api/v1/areas': (_) => fixture('areas'),
  '/api/v1/alertas/config': (_) => fixture('config_alertas'),
};

/// Resposta com status diferente de 200.
class RespostaErro {
  const RespostaErro(this.status, [this.corpo]);
  final int status;
  final Object? corpo;
}

/// Servidor falso que registra os pedidos recebidos.
class ApiFalsa {
  ApiFalsa([Map<String, Object? Function(http.Request)>? rotas]) : rotas = rotas ?? rotasPadrao();

  final Map<String, Object? Function(http.Request)> rotas;
  final pedidos = <http.Request>[];
  bool semConexao = false;

  late final cliente = MockClient((req) async {
    pedidos.add(req);
    if (semConexao) throw http.ClientException('sem rede');
    final rota = rotas['${req.method} ${req.url.path}'] ?? rotas[req.url.path];
    if (rota == null) return http.Response('{"detail": "Not Found"}', 404);
    final r = rota(req);
    if (r is RespostaErro) {
      return http.Response.bytes(
        utf8.encode(jsonEncode(r.corpo ?? {'detail': 'erro'})),
        r.status,
        headers: {'content-type': 'application/json; charset=utf-8'},
      );
    }
    return http.Response.bytes(
      utf8.encode(jsonEncode(r)),
      200,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  });

  Map<String, Object?> corpo(int i) => jsonDecode(pedidos[i].body) as Map<String, Object?>;
}

/// Push falso: a permissão e o token são controlados pelo teste.
class PushFalso implements ServicoPush {
  PushFalso({this.respostaPermissao = PermissaoPush.concedida, this.tokenAtual});

  PermissaoPush respostaPermissao;
  PermissaoPush estado = PermissaoPush.naoPerguntada;
  String? tokenAtual;
  int apagados = 0;

  @override
  bool get disponivel => true;

  @override
  String get plataforma => 'android';

  @override
  Future<PermissaoPush> permissao() async => estado;

  @override
  Future<PermissaoPush> pedirPermissao() async {
    estado = respostaPermissao;
    if (estado == PermissaoPush.concedida) tokenAtual ??= 'token-fcm-de-teste-0123456789';
    return estado;
  }

  @override
  Future<String?> token() async => estado == PermissaoPush.concedida ? tokenAtual : null;

  @override
  Stream<String> get tokenRenovado => const Stream.empty();

  @override
  Future<void> apagarToken() async {
    apagados++;
    tokenAtual = null;
  }
}

/// Container com API e push falsos.
Future<ProviderContainer> criarContainer(ApiFalsa api, {ServicoPush? push}) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final c = ProviderContainer(
    overrides: [
      prefsProvider.overrideWithValue(prefs),
      servicoPushProvider.overrideWithValue(push ?? const ServicoPushIndisponivel()),
      clienteApiProvider.overrideWithValue(ClienteApi('http://teste', cliente: api.cliente)),
    ],
    retry: (_, _) => null,
  );
  addTearDown(c.dispose);
  return c;
}

/// Escopo do Riverpod com API e push falsos, para os testes de tela.
ProviderScope escopo(
  ApiFalsa api,
  SharedPreferences prefs, {
  required Widget child,
  ServicoPush? push,
}) => ProviderScope(
  overrides: [
    prefsProvider.overrideWithValue(prefs),
    servicoPushProvider.overrideWithValue(push ?? const ServicoPushIndisponivel()),
    clienteApiProvider.overrideWithValue(ClienteApi('http://teste', cliente: api.cliente)),
  ],
  retry: (_, _) => null,
  child: child,
);

/// Primeiro foco do exemplo (o confirmado dentro da FLONA), como Feature GeoJSON.
Object? primeiroEvento() =>
    ((fixture('eventos')! as Map<String, Object?>)['features']! as List<Object?>).first;
