import 'package:boitata/core/api.dart';
import 'package:boitata/core/cache.dart';
import 'package:boitata/dados/repositorio.dart';
import 'package:boitata/dominio/modelos.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../apoio.dart';

Future<(Repositorio, ApiFalsa)> criar([ApiFalsa? api]) async {
  SharedPreferences.setMockInitialValues({});
  final prefs = await SharedPreferences.getInstance();
  final a = api ?? ApiFalsa();
  return (Repositorio(ClienteApi('http://teste:8000/', cliente: a.cliente), CacheLocal(prefs)), a);
}

void main() {
  test('lê da rede, manda o período e guarda no cache', () async {
    final (repo, api) = await criar();
    final d = await repo.eventos(horas: 72);
    expect(d.doCache, isFalse);
    expect(d.valor, hasLength(4));
    expect(api.pedidos.single.url.toString(), 'http://teste:8000/api/v1/eventos?horas=72');
  });

  test('sem conexão: devolve o último dado bom marcado como cache', () async {
    final (repo, api) = await criar();
    await repo.cidades();
    api.semConexao = true;
    final d = await repo.cidades();
    expect(d.doCache, isTrue);
    expect(d.valor.cidades, hasLength(3));
  });

  test('sem conexão e sem cache: erro com mensagem para a tela', () async {
    final (repo, api) = await criar();
    api.semConexao = true;
    await expectLater(
      repo.vento(),
      throwsA(isA<ErroApi>().having((e) => e.semConexao, 'semConexao', isTrue)),
    );
  });

  test('erro 502 do servidor também cai para o cache', () async {
    final rotas = rotasPadrao();
    var falhar = false;
    final original = rotas['/api/v1/qualidade-ar']!;
    rotas['/api/v1/qualidade-ar'] = (r) => falhar
        ? const RespostaErro(502, {'detail': 'Falha ao consultar a previsão do ar'})
        : original(r);
    final (repo, _) = await criar(ApiFalsa(rotas));
    await repo.qualidadeAr();
    falhar = true;
    expect((await repo.qualidadeAr()).doCache, isTrue);
  });

  test('erro 4xx não usa cache e traz a mensagem do servidor', () async {
    final rotas = rotasPadrao()
      ..['/api/v1/dispositivos'] = (_) =>
          const RespostaErro(400, {'detail': 'Código de equipe não reconhecido.'});
    final (repo, _) = await criar(ApiFalsa(rotas));
    await expectLater(
      repo.inscrever(token: 't' * 30, plataforma: 'android', preferencias: Preferencias.padrao()),
      throwsA(isA<ErroApi>().having((e) => e.mensagem, 'mensagem', 'Código de equipe não reconhecido.')),
    );
  });

  test('foco por id; 404 vira null', () async {
    final rotas = rotasPadrao()
      ..['/api/v1/eventos/2'] = ((_) => primeiroEvento())
      ..['/api/v1/eventos/9'] = (_) => const RespostaErro(404, {'detail': 'Foco não encontrado.'});
    final (repo, _) = await criar(ApiFalsa(rotas));
    expect((await repo.evento(2))!.zona, Zona.flona);
    expect(await repo.evento(9), isNull);
  });

  test('inscrição manda o formato que o servidor valida', () async {
    final rotas = rotasPadrao()
      ..['/api/v1/dispositivos'] = (r) => {'inscrito': true, 'equipe': false, 'preferencias': {}};
    final (repo, api) = await criar(ApiFalsa(rotas));
    await repo.inscrever(
      token: 'abc' * 10,
      plataforma: 'ios',
      preferencias: Preferencias.padrao(),
      codigoEquipe: '',
      versaoApp: '1.0.0',
    );
    expect(api.pedidos.single.method, 'POST');
    expect(api.corpo(0), {
      'token': 'abc' * 10,
      'plataforma': 'ios',
      'preferencias': Preferencias.padrao().toJson(),
      'versao_app': '1.0.0',
    });
  });
}
