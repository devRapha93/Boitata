import 'package:boitata/dominio/modelos.dart';
import 'package:flutter_test/flutter_test.dart';

import '../apoio.dart';

void main() {
  group('Evento', () {
    final eventos = Evento.daColecao(fixture('eventos'));

    test('lê todos os focos da API', () {
      expect(eventos, hasLength(4));
      final flona = eventos.firstWhere((e) => e.zona == Zona.flona);
      expect(flona.status, StatusEvento.confirmado);
      expect(flona.status.ativo, isTrue);
      expect(flona.municipio, 'Belterra');
      expect(flona.nomesFontes, unorderedEquals(['GOES-19', 'VIIRS']));
      expect(flona.lat, closeTo(-3.5, 0.01));
      expect(flona.lon, closeTo(-55.0, 0.01));
      expect(flona.confianca, greaterThanOrEqualTo(75));
    });

    test('status e zonas', () {
      expect(eventos.map((e) => e.status), contains(StatusEvento.preliminar));
      expect(eventos.map((e) => e.zona), containsAll([Zona.flona, Zona.buffer, Zona.fora]));
      final inativo = eventos.firstWhere((e) => e.status == StatusEvento.inativo);
      expect(inativo.status.ativo, isFalse);
      expect(inativo.municipio, isNull);
    });

    test('feature malformada é ignorada, não derruba a lista', () {
      final lista = Evento.daColecao({
        'features': [
          {'properties': {'id': 1}},
          'lixo',
          {
            'geometry': {
              'type': 'Point',
              'coordinates': [-55.0, -3.5],
            },
            'properties': {
              'id': 2,
              'status': 'novo_status_do_futuro',
              'primeira_deteccao': '2026-12-29T10:00:00+00:00',
              'ultima_deteccao': '2026-12-29T11:00:00+00:00',
            },
          },
        ],
      });
      expect(lista, hasLength(1));
      expect(lista.single.status, StatusEvento.desconhecido);
      expect(lista.single.fontes, isEmpty);
    });
  });

  test('cidades e rotas de fumaça', () {
    final p = PainelCidades.daJson(fixture('cidades'));
    expect(p.ventoDisponivel, isTrue);
    final stm = p.cidades.firstWhere((c) => c.nome == 'Santarém');
    expect(stm.fumacaACaminho, isTrue);
    expect(stm.primeiraChegadaH, closeTo(2.7, 0.1));
    expect(stm.rotas.single.municipioOrigem, 'Belterra');
    expect(p.cidades.firstWhere((c) => c.nome == 'Belterra').fumacaACaminho, isFalse);
  });

  test('qualidade do ar com os cinco horizontes', () {
    final p = PainelAr.daJson(fixture('qualidade_ar'));
    expect(p.recomendacoesUrl, startsWith('https://www.gov.br/saude'));
    final belterra = p.cidades.firstWhere((c) => c.nome == 'Belterra');
    expect(belterra.previsoes.map((x) => x.horizonteH), [0, 3, 6, 12, 24]);
    expect(belterra.agora!.iqar!.categoria, CategoriaAr.ruim);
    expect(belterra.agora!.iqar!.indice, 97);
    final stm = p.cidades.firstWhere((c) => c.nome == 'Santarém');
    expect(stm.focosACaminho, 1);
    expect(stm.previsoes.where((x) => x.fumacaLocal), isNotEmpty);
    expect(stm.pior!.iqar!.categoria, CategoriaAr.moderada);
  });

  test('qualidade do ar: medição do sensor, ajuste e origem de cada horário', () {
    final p = PainelAr.daJson(fixture('qualidade_ar'));
    expect(p.limiteOms, 15);
    final stm = p.cidades.firstWhere((c) => c.nome == 'Santarém');
    final m = stm.medicao!;
    expect(m.pm25Hora, 96);
    expect(m.fumacaMuitoAlta, isTrue);
    expect(m.vezesLimiteOms, 6.4);
    expect(m.sensores, ['Santarém (IPAM)']);
    expect(m.iqarMedia24!.indice, 60);
    expect(stm.previsoes.map((x) => x.base), [
      BaseAr.medicao,
      ...List.filled(4, BaseAr.modeloAjustado),
    ]);
    final belterra = p.cidades.firstWhere((c) => c.nome == 'Belterra');
    expect(belterra.medicao, isNull);
    expect(belterra.ajuste!.referencia, 'Santarém');
    expect(belterra.ajuste!.distanciaKm, closeTo(33.9, 0.01));
    final ma = p.cidades.firstWhere((c) => c.nome == 'Monte Alegre');
    expect(ma.ajuste, isNull);
    expect(ma.agora!.base, BaseAr.modelo);
  });

  test('resposta antiga, sem os campos dos sensores, continua lendo', () {
    final c = CidadeAr.daJson({
      'nome': 'X',
      'lat': -2,
      'lon': -54,
      'previsoes': [
        {'horizonte_h': 0, 'hora': '2026-12-29T15:00:00+00:00', 'pm25': 10},
      ],
    });
    expect(c.medicao, isNull);
    expect(c.ajuste, isNull);
    expect(c.agora!.base, BaseAr.modelo);
    expect(MedicaoAr.daJson({'pm25_hora': null}), isNull);
    expect(PainelAr.daJson(<String, Object?>{}).limiteOms, 15);
  });

  test('sensores para o mapa', () {
    final s = SensorAr.daColecao(fixture('sensores'));
    expect(s.map((x) => x.idExterno), ['77', '128999']);
    final ipam = s.last;
    expect((ipam.lat, ipam.lon), (-2.43, -54.72));
    expect(ipam.cidade, 'Santarém');
    expect(ipam.pm25, 96);
    expect(ipam.momento, isNotNull);
    expect(s.first.pm25, isNull);
    expect(s.first.cidade, isNull);
    expect(SensorAr.daColecao({'features': 'lixo'}), isEmpty);
  });

  test('faixa pela concentração de uma hora', () {
    expect(CategoriaAr.pelaConcentracao(0), CategoriaAr.boa);
    expect(CategoriaAr.pelaConcentracao(15.4), CategoriaAr.boa);
    expect(CategoriaAr.pelaConcentracao(15.5), CategoriaAr.moderada);
    expect(CategoriaAr.pelaConcentracao(60), CategoriaAr.ruim);
    expect(CategoriaAr.pelaConcentracao(96), CategoriaAr.muitoRuim);
    expect(CategoriaAr.pelaConcentracao(300), CategoriaAr.pessima);
  });

  test('vento: rumo é para onde a fumaça vai', () {
    final v = PontoVento.daColecao(fixture('vento'));
    expect(v, hasLength(2));
    final sul = v.firstWhere((p) => p.atual.direcaoGraus == 180);
    expect(sul.atual.rumo, 0); // vento de sul leva a fumaça para o norte
    expect(sul.atual.de, 'S');
    expect(sul.atual.para, 'N');
  });

  test('status das fontes', () {
    final f = StatusFonte.daJson(fixture('status'));
    expect(f.map((x) => x.nome), ['GOES-19', 'INPE']);
    expect(f.firstWhere((x) => x.fonte == 'inpe').ok, isFalse);
  });

  test('config de alertas', () {
    final c = ConfigAlertas.daJson(fixture('config_alertas'));
    expect(c.appDisponivel, isFalse);
    expect(c.equipe, isTrue);
    expect(c.cidades, ['Belterra', 'Monte Alegre', 'Santarém']);
    expect(c.consentimento, contains('Boitatá'));
  });

  group('Preferências', () {
    test('ida e volta no formato do servidor', () {
      final p = Preferencias.padrao().copyWith(cidades: {'Santarém', 'Belterra'});
      expect(p.toJson(), {
        'tipos': ['fogo_flona', 'fumaca', 'ar'],
        'cidades': ['Belterra', 'Santarém'],
        'silencio': {'inicio': 22, 'fim': 6},
      });
      expect(Preferencias.daJson(p.toJson()), p);
    });

    test('sem silêncio e tipo desconhecido do servidor', () {
      final p = Preferencias.daJson({
        'tipos': ['ar', 'resumo'],
        'cidades': ['Belterra'],
        'silencio': null,
      });
      expect(p.tipos, {TipoAlerta.ar});
      expect(p.silencio, isFalse);
      expect(p.toJson()['silencio'], isNull);
    });
  });
}
