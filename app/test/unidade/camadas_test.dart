import 'dart:convert';

import 'package:boitata/app/tema.dart';
import 'package:boitata/dominio/modelos.dart';
import 'package:boitata/telas/mapa/camadas.dart';
import 'package:flutter_test/flutter_test.dart';

import '../apoio.dart';

void main() {
  final eventos = Evento.daColecao(fixture('eventos'));
  final cidades = PainelCidades.daJson(fixture('cidades'));

  test('focos: ativos por cima, com cor do status', () {
    final g = eventosGeoJson(eventos);
    final props = [for (final f in g['features'] as List) (f as Map)['properties'] as Map];
    expect(props.first['ativo'], isFalse); // o inativo vai por baixo
    expect(props.last['ativo'], isTrue);
    final confirmado = props.firstWhere((p) => p['flona'] == true);
    expect(confirmado['cor'], '#f0522e');
  });

  test('rotas de fumaça ligam o foco à cidade', () {
    final g = rotasGeoJson(cidades, eventos);
    final linhas = g['features'] as List;
    expect(linhas, hasLength(1));
    final l = linhas.single as Map;
    expect((l['properties'] as Map)['cidade'], 'Santarém');
    final coords = (l['geometry'] as Map)['coordinates'] as List;
    expect(coords.last, [-54.71, -2.44]);
    expect(rotasGeoJson(null, eventos)['features'], isEmpty);
  });

  test('vento e cidades', () {
    final v = ventoGeoJson(PontoVento.daColecao(fixture('vento')));
    final rumos = [for (final f in v['features'] as List) ((f as Map)['properties'] as Map)['rumo']];
    expect(rumos, containsAll([0.0, 270.0]));
    final c = cidadesGeoJson(cidades);
    expect((c['features'] as List).length, 3);
  });

  test('áreas: só FLONA, amortecimento e municípios', () {
    final a = areasGeoJson(fixture('areas')! as Map<String, Object?>);
    final tipos = {for (final f in a['features'] as List) ((f as Map)['properties'] as Map)['tipo']};
    expect(tipos, {'flona', 'buffer', 'municipio'});
    expect(areasGeoJson(null)['features'], isEmpty);
  });

  test('estilo de satélite usa a imagem de ontem', () {
    final estilo = jsonDecode(estiloSatelite(DateTime.utc(2027, 1, 1, 12))) as Map;
    final url = (((estilo['sources'] as Map)['viirs'] as Map)['tiles'] as List).single as String;
    expect(url, contains('/default/2026-12-31/'));
    expect(estilo['glyphs'], contains('openfreemap'));
  });

  test('hex', () => expect(hex(0xFF0F2A2E), '#0f2a2e'));

  test('sensores: cor pela última hora, cinza sem leitura', () {
    final g = sensoresGeoJson(SensorAr.daColecao(fixture('sensores')));
    final props = [
      for (final f in g['features'] as List) (f as Map)['properties'] as Map,
    ];
    expect(props.map((p) => p['sensor']), [2, 1]);
    expect(props.first['cor'], hex(Cores.cinza.toARGB32()));
    expect(props.last['cor'], hex(Cores.iqar(CategoriaAr.muitoRuim).toARGB32()));
  });
}
