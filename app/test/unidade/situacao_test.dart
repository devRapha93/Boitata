import 'package:boitata/dominio/modelos.dart';
import 'package:boitata/dominio/situacao.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';

import '../apoio.dart';

Evento ev(int id, StatusEvento s, Zona z) => Evento(
  id: id,
  status: s,
  confianca: 50,
  zona: z,
  nDeteccoes: 1,
  fontes: const ['goes19'],
  primeira: DateTime(2026, 12, 29, 10),
  ultima: DateTime(2026, 12, 29, 11),
  lat: -3.5,
  lon: -55,
);

void main() {
  setUpAll(() => initializeDateFormatting('pt_BR'));

  test('fogo confirmado na FLONA é alerta, com a fumaça da cidade favorita', () {
    final s = Situacao.calcular(
      eventos: Evento.daColecao(fixture('eventos')),
      cidades: PainelCidades.daJson(fixture('cidades')),
      cidadeFavorita: 'Santarém',
    );
    expect(s.titulo, 'Fogo dentro da FLONA');
    expect(s.gravidade, Gravidade.alerta);
    expect(s.detalhe, 'Confirmado por satélite de órbita polar.');
    expect(s.fumaca, 'Fumaça a caminho de Santarém, chegada em cerca de 3 horas');
  });

  test('vários na FLONA, parte preliminar', () {
    final s = Situacao.calcular(
      eventos: [
        ev(1, StatusEvento.confirmado, Zona.flona),
        ev(2, StatusEvento.preliminar, Zona.flona),
      ],
    );
    expect(s.titulo, '2 focos dentro da FLONA');
    expect(s.detalhe, contains('1 confirmado'));
  });

  test('só preliminar na FLONA', () {
    final s = Situacao.calcular(eventos: [ev(1, StatusEvento.preliminar, Zona.flona)]);
    expect(s.detalhe, startsWith('Ainda preliminar'));
  });

  test('perto da FLONA é atenção', () {
    final s = Situacao.calcular(
      eventos: [ev(1, StatusEvento.confirmado, Zona.buffer), ev(2, StatusEvento.inativo, Zona.flona)],
    );
    expect(s.titulo, 'Fogo perto da FLONA');
    expect(s.gravidade, Gravidade.atencao);
  });

  test('só fora da FLONA, com e sem o limite carregado', () {
    final eventos = [ev(1, StatusEvento.confirmado, Zona.fora), ev(2, StatusEvento.emCombate, Zona.fora)];
    expect(Situacao.calcular(eventos: eventos).titulo, '2 focos ativos na região');
    expect(
      Situacao.calcular(eventos: eventos, flonaCarregada: false).detalhe,
      contains('ainda não foi carregado'),
    );
  });

  test('nada ativo é calma; encerrados não contam', () {
    final s = Situacao.calcular(
      eventos: [ev(1, StatusEvento.extinto, Zona.flona), ev(2, StatusEvento.descartado, Zona.flona)],
    );
    expect(s.titulo, 'Nenhum foco ativo na região');
    expect(s.gravidade, Gravidade.calma);
    expect(s.fumaca, isNull);
  });

  test('fumaça em outra cidade quando a favorita está livre', () {
    final s = Situacao.calcular(
      eventos: const [],
      cidades: PainelCidades.daJson(fixture('cidades')),
      cidadeFavorita: 'Belterra',
    );
    expect(s.fumaca, startsWith('Fumaça a caminho de Santarém'));
  });
}
