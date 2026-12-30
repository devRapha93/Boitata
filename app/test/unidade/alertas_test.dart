import 'dart:convert';

import 'package:boitata/dados/push.dart';
import 'package:boitata/dominio/modelos.dart';
import 'package:boitata/estado/provedores.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;

import '../apoio.dart';

/// Servidor falso com o estado de um celular inscrito.
ApiFalsa servidorComDispositivos({bool appDisponivel = true}) {
  Map<String, Object?>? inscrito;
  Map<String, Object?> visao() => inscrito == null
      ? {'inscrito': false}
      : {'inscrito': true, 'equipe': inscrito!['equipe'], 'preferencias': inscrito!['preferencias']};
  Map<String, Object?> corpo(http.Request r) => Map<String, Object?>.from(
    (r.body.isEmpty ? <String, Object?>{} : jsonDecode(r.body)) as Map,
  );
  return ApiFalsa({
    ...rotasPadrao(),
    '/api/v1/alertas/config': (_) {
      final c = Map<String, Object?>.from(fixture('config_alertas')! as Map);
      c['app'] = {'disponivel': appDisponivel};
      return c;
    },
    'POST /api/v1/dispositivos': (r) {
      final b = corpo(r);
      if (b['codigo_equipe'] case final c? when c != 'brigada') {
        return const RespostaErro(400, {'detail': 'Código de equipe não reconhecido.'});
      }
      inscrito = {'equipe': b['codigo_equipe'] == 'brigada', 'preferencias': b['preferencias']};
      return visao();
    },
    'PATCH /api/v1/dispositivos': (r) {
      inscrito = {...?inscrito, 'preferencias': corpo(r)['preferencias']};
      return visao();
    },
    '/api/v1/dispositivos/consultar': (_) => visao(),
    '/api/v1/dispositivos/cancelar': (_) {
      inscrito = null;
      return visao();
    },
    '/api/v1/dispositivos/teste': (_) => {'enviado': true},
  });
}

void main() {
  test('sem Firebase no app: estado explica, sem pedir permissão', () async {
    final c = await criarContainer(servidorComDispositivos());
    final s = await c.read(alertasProvider.future);
    expect(s.pushNoApp, isFalse);
    expect(s.ativo, isFalse);
  });

  test('ativar pede permissão, inscreve e salva mudanças', () async {
    final api = servidorComDispositivos();
    final push = PushFalso();
    final c = await criarContainer(api, push: push);
    final controle = c.read(alertasProvider.notifier);
    expect((await c.read(alertasProvider.future)).ativo, isFalse);

    final prefs = Preferencias.padrao().copyWith(cidades: {'Belterra'});
    await controle.ativar(prefs);
    var s = c.read(alertasProvider).value!;
    expect(s.ativo, isTrue);
    expect(s.inscricao.preferencias, prefs);
    final post = api.pedidos.lastWhere((p) => p.url.path == '/api/v1/dispositivos');
    expect(post.body, contains('"plataforma":"android"'));
    expect(post.body, contains('token-fcm-de-teste'));

    await controle.salvar(prefs.copyWith(silencio: false));
    s = c.read(alertasProvider).value!;
    expect(s.inscricao.preferencias!.silencio, isFalse);
    expect(api.pedidos.last.method, 'PATCH');

    await controle.salvar(prefs, codigoEquipe: 'brigada');
    expect(c.read(alertasProvider).value!.inscricao.equipe, isTrue);

    await controle.testar();
    expect(api.pedidos.last.url.path, '/api/v1/dispositivos/teste');

    await controle.desativar();
    expect(c.read(alertasProvider).value!.ativo, isFalse);
    expect(push.apagados, 1);
  });

  test('permissão negada não inscreve e fica registrada', () async {
    final api = servidorComDispositivos();
    final c = await criarContainer(api, push: PushFalso(respostaPermissao: PermissaoPush.negada));
    await c.read(alertasProvider.future);
    await expectLater(
      c.read(alertasProvider.notifier).ativar(Preferencias.padrao()),
      throwsA(isA<FalhaAlertas>()),
    );
    expect(c.read(alertasProvider).value!.permissao, PermissaoPush.negada);
    expect(api.pedidos.where((p) => p.url.path == '/api/v1/dispositivos'), isEmpty);
  });

  test('ao abrir o app já inscrito, recupera as escolhas do servidor', () async {
    final api = servidorComDispositivos();
    final push = PushFalso();
    final c1 = await criarContainer(api, push: push);
    await c1.read(alertasProvider.future);
    await c1.read(alertasProvider.notifier).ativar(Preferencias.padrao().copyWith(silencio: false));

    final c2 = await criarContainer(api, push: push); // "reabre" o app
    final s = await c2.read(alertasProvider.future);
    expect(s.ativo, isTrue);
    expect(s.inscricao.preferencias!.silencio, isFalse);
  });
}
