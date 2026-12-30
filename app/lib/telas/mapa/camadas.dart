import 'dart:convert';

import '../../app/tema.dart';
import '../../core/formatos.dart';
import '../../dominio/modelos.dart';

/// Funções puras que transformam os dados do Boitatá em GeoJSON e estilos para o MapLibre.
/// Ficam separadas da tela para poderem ser testadas sem o mapa nativo.

typedef GeoJson = Map<String, dynamic>;

const estiloMapa = 'https://tiles.openfreemap.org/styles/positron';
const fonteRotulos = ['Noto Sans Regular'];

GeoJson colecao(List<GeoJson> features) => {'type': 'FeatureCollection', 'features': features};

GeoJson _ponto(double lon, double lat, Map<String, dynamic> props) => {
  'type': 'Feature',
  'geometry': {
    'type': 'Point',
    'coordinates': [lon, lat],
  },
  'properties': props,
};

String hex(int argb) => '#${(argb & 0xFFFFFF).toRadixString(16).padLeft(6, '0')}';

/// Focos: cor pelo status, ativos maiores. Os encerrados vão por baixo dos ativos.
GeoJson eventosGeoJson(List<Evento> eventos) {
  final ordenados = [...eventos]
    ..sort((a, b) => (a.status.ativo ? 1 : 0).compareTo(b.status.ativo ? 1 : 0));
  return colecao([
    for (final e in ordenados)
      _ponto(e.lon, e.lat, {
        'id': e.id,
        'cor': hex(Cores.status(e.status).toARGB32()),
        'ativo': e.status.ativo,
        'flona': e.zona == Zona.flona,
      }),
  ]);
}

/// Linhas do foco até a cidade, para cada rota de fumaça.
GeoJson rotasGeoJson(PainelCidades? painel, List<Evento> eventos) {
  if (painel == null) return colecao(const []);
  final porId = {for (final e in eventos) e.id: e};
  return colecao([
    for (final c in painel.cidades)
      for (final r in c.rotas)
        if (porId[r.eventoId] case final e?)
          {
            'type': 'Feature',
            'geometry': {
              'type': 'LineString',
              'coordinates': [
                [e.lon, e.lat],
                [c.lon, c.lat],
              ],
            },
            'properties': {'cidade': c.nome, 'horas': r.horasEstimadas},
          },
  ]);
}

/// Setas de vento: `rumo` é para onde o vento leva a fumaça (a seta aponta para lá).
GeoJson ventoGeoJson(List<PontoVento> pontos) => colecao([
  for (final p in pontos)
    _ponto(p.lon, p.lat, {
      'rumo': p.atual.rumo,
      'kmh': p.atual.velocidadeKmh,
      'rotulo': Formatos.numero(p.atual.velocidadeKmh),
    }),
]);

/// Sensores de PM2.5: cor pela última hora; cinza quando o sensor está calado.
GeoJson sensoresGeoJson(List<SensorAr> sensores) => colecao([
  for (final s in sensores)
    _ponto(s.lon, s.lat, {
      'sensor': s.id,
      'cor': s.pm25 == null
          ? hex(Cores.cinza.toARGB32())
          : hex(Cores.iqar(CategoriaAr.pelaConcentracao(s.pm25!)).toARGB32()),
    }),
]);

GeoJson cidadesGeoJson(PainelCidades? painel) => colecao([
  for (final c in painel?.cidades ?? const <CidadeFumaca>[])
    _ponto(c.lon, c.lat, {'nome': c.nome, 'fumaca': c.fumacaACaminho}),
]);

/// Só as áreas que o mapa desenha (FLONA, amortecimento, municípios); as sedes das cidades
/// já vêm de /cidades.
GeoJson areasGeoJson(Map<String, Object?>? colecaoAreas) {
  final features = (colecaoAreas?['features'] as List?) ?? const [];
  return colecao([
    for (final f in features.whereType<Map<String, Object?>>())
      if ((f['properties'] as Map?)?['tipo'] case 'flona' || 'buffer' || 'municipio')
        Map<String, dynamic>.from(f),
  ]);
}

/// Imagem de satélite VIIRS (cor real) de ontem, pela NASA GIBS, com rótulos por cima.
String estiloSatelite(DateTime hoje) {
  final ontem = hoje.toUtc().subtract(const Duration(days: 1));
  final data =
      '${ontem.year}-${ontem.month.toString().padLeft(2, '0')}-${ontem.day.toString().padLeft(2, '0')}';
  return jsonEncode({
    'version': 8,
    'glyphs': 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
    'sources': {
      'viirs': {
        'type': 'raster',
        'tileSize': 256,
        'maxzoom': 9,
        'attribution': 'Imagem: NASA GIBS, VIIRS NOAA-20',
        'tiles': [
          'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/'
              'VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/$data/'
              'GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg',
        ],
      },
    },
    'layers': [
      {
        'id': 'fundo',
        'type': 'background',
        'paint': {'background-color': '#0b2124'},
      },
      {'id': 'viirs', 'type': 'raster', 'source': 'viirs'},
    ],
  });
}

/// Ponto inicial: FLONA do Tapajós com Santarém à vista.
const centroInicial = (lat: -3.2, lon: -54.95, zoom: 6.6);
