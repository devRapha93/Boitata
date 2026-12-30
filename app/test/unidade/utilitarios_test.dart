import 'package:boitata/app/deep_link.dart';
import 'package:boitata/core/formatos.dart';
import 'package:boitata/core/geo.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:intl/intl.dart';

void main() {
  setUpAll(() async {
    Intl.defaultLocale = 'pt_BR';
    await initializeDateFormatting('pt_BR');
  });

  group('Formatos', () {
    final agora = DateTime(2026, 12, 29, 15, 30);

    test('tempo relativo', () {
      expect(Formatos.relativo(agora, agora: agora), 'agora mesmo');
      expect(Formatos.relativo(agora.subtract(const Duration(minutes: 7)), agora: agora), 'há 7 min');
      expect(Formatos.relativo(agora.subtract(const Duration(hours: 5)), agora: agora), 'há 5 h');
      expect(Formatos.relativo(agora.subtract(const Duration(days: 1)), agora: agora), 'há 1 dia');
      expect(Formatos.relativo(agora.subtract(const Duration(days: 3)), agora: agora), 'há 3 dias');
    });

    test('horizontes da previsão', () {
      expect(Formatos.horizonte(0, agora, agora: agora), 'agora');
      expect(Formatos.horizonte(3, DateTime(2026, 12, 29, 18), agora: agora), 'às 18h');
      expect(Formatos.horizonte(24, DateTime(2026, 12, 30, 15), agora: agora), 'amanhã às 15h');
    });

    test('chegada, números e plurais', () {
      expect(Formatos.chegada(0.4), 'menos de 1 hora');
      expect(Formatos.chegada(1.2), 'cerca de 1 hora');
      expect(Formatos.chegada(2.7), 'cerca de 3 horas');
      expect(Formatos.numero(1234.5, casas: 1), '1.234,5');
      expect(Formatos.km(5.25), '5,3 km');
      expect(Formatos.km(42.4), '42 km');
      expect(Formatos.plural(1, 'foco', 'focos'), '1 foco');
      expect(Formatos.plural(0, 'foco', 'focos'), '0 focos');
    });
  });

  group('Geo', () {
    test('distância Santarém–Belterra', () {
      expect(distanciaKm(-2.44, -54.71, -2.64, -54.94), closeTo(33.9, 0.5));
    });

    test('cidade mais próxima', () {
      final cidades = [('Santarém', -2.44, -54.71), ('Belterra', -2.64, -54.94)];
      final r = maisProximo(-2.6, -54.9, cidades, (c) => (lat: c.$2, lon: c.$3));
      expect(r!.item.$1, 'Belterra');
      expect(maisProximo(0, 0, <(String, double, double)>[], (c) => (lat: c.$2, lon: c.$3)), isNull);
    });

    test('pontos cardeais em português', () {
      expect([0.0, 45.0, 90.0, 180.0, 270.0, 350.0].map(cardinal), ['N', 'NE', 'L', 'S', 'O', 'N']);
    });
  });

  group('Links das notificações', () {
    test('mesmos caminhos da web viram rotas do app', () {
      expect(rotaDoCaminho('/?evento=12'), '/evento/12');
      expect(rotaDoCaminho('/?cidade=Santar%C3%A9m&aba=ar'), '/ar?cidade=Santar%C3%A9m');
      expect(rotaDoCaminho('/?cidade=Belterra'), '/fogo?cidade=Belterra');
      expect(rotaDoCaminho('/'), '/mapa');
      expect(rotaDoCaminho(null), '/mapa');
      expect(rotaDoCaminho('/?evento=abc'), '/mapa');
      expect(rotaDoCaminho('::nada::'), '/mapa');
    });
  });
}
