import 'dart:async';
import 'dart:math' show Point;
import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:maplibre_gl/maplibre_gl.dart';

import '../../app/tema.dart';
import '../ar/tela_ar.dart' show CartaoSensor;
import '../../componentes/componentes.dart';
import '../../dominio/modelos.dart';
import '../../estado/provedores.dart';
import '../fogo/tela_fogo.dart' show CartaoFoco;
import 'camadas.dart';

class TelaMapa extends ConsumerStatefulWidget {
  const TelaMapa({super.key, this.eventoInicial});

  /// Foco a mostrar ao abrir ("/mapa?evento=12").
  final int? eventoInicial;

  @override
  ConsumerState<TelaMapa> createState() => _TelaMapaState();
}

class _TelaMapaState extends ConsumerState<TelaMapa> {
  MapLibreMapController? _mapa;
  bool _pronto = false;
  bool _satelite = false;
  int? _focar;

  @override
  void initState() {
    super.initState();
    _focar = widget.eventoInicial;
  }

  @override
  void didUpdateWidget(TelaMapa antigo) {
    super.didUpdateWidget(antigo);
    if (widget.eventoInicial != null && widget.eventoInicial != antigo.eventoInicial) {
      _focar = widget.eventoInicial;
      unawaited(_focarPendente());
    }
  }

  @override
  Widget build(BuildContext context) {
    // Quando um dado chega, só a fonte daquela camada é trocada: o mapa não recarrega.
    ref.listen(eventosRecentesProvider, (_, _) => unawaited(_sincronizar()));
    ref.listen(cidadesProvider, (_, _) => unawaited(_sincronizar()));
    ref.listen(ventoProvider, (_, _) => unawaited(_sincronizar()));
    ref.listen(areasProvider, (_, _) => unawaited(_sincronizar()));
    ref.listen(sensoresProvider, (_, _) => unawaited(_sincronizar()));
    final situacao = ref.watch(situacaoProvider);
    final eventos = ref.watch(eventosRecentesProvider);

    return Scaffold(
      body: Stack(
        children: [
          Semantics(
            label: 'Mapa dos focos de fogo, da FLONA do Tapajós e das cidades',
            child: MapLibreMap(
              styleString: _satelite ? estiloSatelite(DateTime.now()) : estiloMapa,
              initialCameraPosition: const CameraPosition(
                target: LatLng(-3.2, -54.95),
                zoom: 6.6,
              ),
              minMaxZoomPreference: const MinMaxZoomPreference(4, 14),
              rotateGesturesEnabled: false,
              tiltGesturesEnabled: false,
              compassEnabled: false,
              attributionButtonPosition: AttributionButtonPosition.bottomLeft,
              onMapCreated: (c) => _mapa = c,
              onStyleLoadedCallback: _aoCarregarEstilo,
              onMapClick: _aoTocar,
            ),
          ),
          SafeArea(
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  GestureDetector(
                    onTap: () => context.go('/fogo'),
                    child: situacao.when(
                      data: (s) => CartaoSituacao(s, compacto: true),
                      loading: () => const SizedBox.shrink(),
                      error: (_, _) => const SizedBox.shrink(),
                    ),
                  ),
                  if (eventos.value?.doCache ?? false)
                    Padding(
                      padding: const EdgeInsets.only(top: 6),
                      child: Card(
                        child: Padding(
                          padding: const EdgeInsets.all(8),
                          child: LinhaAtualizacao(eventos.value),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
          Positioned(
            right: 12,
            bottom: 24,
            child: Column(
              children: [
                _BotaoMapa(
                  icone: _satelite ? Icons.map_outlined : Icons.satellite_alt_outlined,
                  dica: _satelite ? 'Mostrar mapa' : 'Mostrar imagem de satélite de ontem',
                  aoTocar: () => setState(() {
                    _satelite = !_satelite;
                    _pronto = false; // o novo estilo chama _aoCarregarEstilo de novo
                  }),
                ),
                const SizedBox(height: 8),
                _BotaoMapa(
                  icone: Icons.layers_outlined,
                  dica: 'Legenda',
                  aoTocar: () => _legenda(context),
                ),
                const SizedBox(height: 8),
                _BotaoMapa(
                  icone: Icons.center_focus_strong,
                  dica: 'Voltar para a FLONA',
                  aoTocar: () => _mapa?.animateCamera(
                    CameraUpdate.newLatLngZoom(
                      LatLng(centroInicial.lat, centroInicial.lon),
                      centroInicial.zoom,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _aoCarregarEstilo() async {
    final m = _mapa;
    if (m == null) return;
    await m.addImage('seta', await _imagemSeta());
    for (final fonte in ['areas', 'rotas', 'vento', 'eventos', 'sensores', 'cidades']) {
      await m.addGeoJsonSource(fonte, colecao(const []));
    }
    await m.addFillLayer(
      'areas',
      'areas-preenchimento',
      FillLayerProperties(
        fillColor: [
          'match',
          ['get', 'tipo'],
          'flona',
          '#4fae6a',
          'buffer',
          '#f5b83d',
          'transparent',
        ],
        fillOpacity: [
          'match',
          ['get', 'tipo'],
          'flona',
          0.16,
          'buffer',
          0.07,
          0.0,
        ],
      ),
      enableInteraction: false,
    );
    await m.addLineLayer(
      'areas',
      'areas-contorno',
      LineLayerProperties(
        lineColor: [
          'match',
          ['get', 'tipo'],
          'flona',
          '#2e7d46',
          'buffer',
          '#c98f1c',
          '#8a9a97',
        ],
        lineWidth: [
          'match',
          ['get', 'tipo'],
          'flona',
          2.0,
          'buffer',
          1.2,
          0.6,
        ],
        lineOpacity: 0.85,
      ),
      enableInteraction: false,
    );
    await m.addLineLayer(
      'rotas',
      'rotas',
      const LineLayerProperties(
        lineColor: '#f5b83d',
        lineWidth: 2.0,
        lineDasharray: [2, 2],
        lineOpacity: 0.9,
      ),
      enableInteraction: false,
    );
    await m.addSymbolLayer(
      'vento',
      'vento',
      const SymbolLayerProperties(
        iconImage: 'seta',
        iconRotate: ['get', 'rumo'],
        iconRotationAlignment: 'map',
        iconSize: [
          'interpolate',
          ['linear'],
          ['get', 'kmh'],
          0,
          0.35,
          30,
          0.7,
        ],
        iconAllowOverlap: true,
        iconOpacity: 0.75,
      ),
      enableInteraction: false,
    );
    await m.addCircleLayer(
      'eventos',
      'eventos-halo',
      const CircleLayerProperties(
        circleColor: ['get', 'cor'],
        circleRadius: 16,
        circleOpacity: 0.25,
        circleBlur: 0.6,
      ),
      filter: ['==', ['get', 'ativo'], true],
      enableInteraction: false,
    );
    await m.addCircleLayer(
      'eventos',
      'eventos',
      const CircleLayerProperties(
        circleColor: ['get', 'cor'],
        circleRadius: [
          'interpolate',
          ['linear'],
          ['zoom'],
          5,
          ['case', ['get', 'ativo'], 6, 3.5],
          11,
          ['case', ['get', 'ativo'], 11, 6],
        ],
        circleStrokeColor: '#ffffff',
        circleStrokeWidth: ['case', ['get', 'ativo'], 1.5, 0.5],
      ),
    );
    await m.addCircleLayer(
      'sensores',
      'sensores',
      const CircleLayerProperties(
        circleColor: ['get', 'cor'],
        circleRadius: [
          'interpolate',
          ['linear'],
          ['zoom'],
          5,
          6,
          11,
          10,
        ],
        circleStrokeColor: '#ffffff',
        circleStrokeWidth: 2.5,
      ),
    );
    await m.addCircleLayer(
      'cidades',
      'cidades',
      const CircleLayerProperties(
        circleColor: ['case', ['get', 'fumaca'], '#f5b83d', '#0f2a2e'],
        circleRadius: 5,
        circleStrokeColor: '#ffffff',
        circleStrokeWidth: 1.5,
      ),
    );
    await m.addSymbolLayer(
      'cidades',
      'cidades-rotulo',
      SymbolLayerProperties(
        textField: ['get', 'nome'],
        textFont: fonteRotulos,
        textSize: 12.5,
        textOffset: const [0, 1.1],
        textAnchor: 'top',
        textColor: _satelite ? '#ffffff' : '#0f2a2e',
        textHaloColor: _satelite ? '#0b2124' : '#ffffff',
        textHaloWidth: 1.4,
      ),
      enableInteraction: false,
    );
    _pronto = true;
    await _sincronizar();
    await _focarPendente();
  }

  Future<void> _sincronizar() async {
    final m = _mapa;
    if (m == null || !_pronto) return;
    final eventos = ref.read(eventosRecentesProvider).value?.valor ?? const <Evento>[];
    final cidades = ref.read(cidadesProvider).value?.valor;
    await m.setGeoJsonSource('areas', areasGeoJson(ref.read(areasProvider).value?.valor));
    await m.setGeoJsonSource('eventos', eventosGeoJson(eventos));
    await m.setGeoJsonSource('cidades', cidadesGeoJson(cidades));
    await m.setGeoJsonSource('rotas', rotasGeoJson(cidades, eventos));
    await m.setGeoJsonSource(
      'sensores',
      sensoresGeoJson(ref.read(sensoresProvider).value?.valor ?? const []),
    );
    await m.setGeoJsonSource(
      'vento',
      ventoGeoJson(ref.read(ventoProvider).value?.valor ?? const []),
    );
  }

  /// Leva o mapa ao foco pedido no link e abre o cartão dele.
  Future<void> _focarPendente() async {
    final id = _focar;
    if (id == null || !_pronto || _mapa == null) return;
    _focar = null;
    final noCache = ref
        .read(eventosRecentesProvider)
        .value
        ?.valor
        .where((e) => e.id == id)
        .firstOrNull;
    final evento = noCache ?? await ref.read(eventoProvider(id).future).catchError((_) => null);
    if (evento == null || !mounted) return;
    await _mapa!.animateCamera(CameraUpdate.newLatLngZoom(LatLng(evento.lat, evento.lon), 10));
    if (mounted) _mostrarFoco(evento);
  }

  Future<void> _aoTocar(Point<double> ponto, LatLng _) async {
    final m = _mapa;
    if (m == null || !_pronto) return;
    final achados = await m.queryRenderedFeatures(
      ponto,
      ['eventos', 'sensores', 'cidades'],
      null,
    );
    for (final f in achados.whereType<Map<Object?, Object?>>()) {
      final props = f['properties'];
      if (props is! Map) continue;
      final sensor = props['sensor'];
      if (sensor is num) {
        final s = ref
            .read(sensoresProvider)
            .value
            ?.valor
            .where((x) => x.id == sensor.toInt())
            .firstOrNull;
        if (s != null && mounted) _mostrarSensor(s);
        return;
      }
      final id = props['id'];
      if (id is num) {
        final evento = ref
            .read(eventosRecentesProvider)
            .value
            ?.valor
            .where((e) => e.id == id.toInt())
            .firstOrNull;
        if (evento != null && mounted) _mostrarFoco(evento);
        return;
      }
      final nome = props['nome'];
      if (nome is String && mounted) {
        context.go(Uri(path: '/ar', queryParameters: {'cidade': nome}).toString());
        return;
      }
    }
  }

  void _mostrarFoco(Evento e) => showModalBottomSheet<void>(
    context: context,
    builder: (contexto) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            CartaoFoco(e),
            const SizedBox(height: 12),
            FilledButton(
              onPressed: () {
                Navigator.of(contexto).pop();
                context.push('/evento/${e.id}');
              },
              child: const Text('Ver detalhes do foco'),
            ),
          ],
        ),
      ),
    ),
  );

  void _mostrarSensor(SensorAr s) => showModalBottomSheet<void>(
    context: context,
    builder: (contexto) => SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        child: CartaoSensor(
          s,
          aoVerCidade: s.cidade == null
              ? null
              : () {
                  Navigator.of(contexto).pop();
                  context.go(Uri(path: '/ar', queryParameters: {'cidade': s.cidade}).toString());
                },
        ),
      ),
    ),
  );

  void _legenda(BuildContext context) => showModalBottomSheet<void>(
    context: context,
    builder: (_) => const SafeArea(child: _Legenda()),
  );

  /// Seta de vento desenhada em código (sem arquivo de imagem).
  static Future<Uint8List> _imagemSeta() async {
    const n = 48.0;
    final gravador = ui.PictureRecorder();
    final tela = Canvas(gravador);
    final seta = Path()
      ..moveTo(n / 2, 3)
      ..lineTo(n - 11, 21)
      ..lineTo(n / 2 + 4, 19)
      ..lineTo(n / 2 + 4, n - 3)
      ..lineTo(n / 2 - 4, n - 3)
      ..lineTo(n / 2 - 4, 19)
      ..lineTo(11, 21)
      ..close();
    tela
      ..drawPath(seta, Paint()..color = Cores.rio700)
      ..drawPath(
        seta,
        Paint()
          ..color = Colors.white
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2,
      );
    final imagem = await gravador.endRecording().toImage(n.toInt(), n.toInt());
    final bytes = await imagem.toByteData(format: ui.ImageByteFormat.png);
    return bytes!.buffer.asUint8List();
  }
}

class _BotaoMapa extends StatelessWidget {
  const _BotaoMapa({required this.icone, required this.dica, required this.aoTocar});

  final IconData icone;
  final String dica;
  final VoidCallback aoTocar;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: dica,
    child: Material(
      color: Cores.rio900,
      borderRadius: BorderRadius.circular(6),
      elevation: 3,
      child: InkWell(
        borderRadius: BorderRadius.circular(6),
        onTap: aoTocar,
        child: SizedBox(
          width: 48,
          height: 48,
          child: Icon(icone, color: Cores.texto, semanticLabel: dica),
        ),
      ),
    ),
  );
}

class _Legenda extends StatelessWidget {
  const _Legenda();

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    Widget item(Widget simbolo, String texto) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        children: [
          SizedBox(width: 28, child: Center(child: simbolo)),
          const SizedBox(width: 12),
          Expanded(child: Text(texto, style: t.bodyMedium)),
        ],
      ),
    );
    Widget ponto(Color c, [double r = 12]) => Container(
      width: r,
      height: r,
      decoration: BoxDecoration(
        color: c,
        shape: BoxShape.circle,
        border: Border.all(color: Colors.white, width: 1.5),
      ),
    );
    Widget area(Color c) => Container(
      width: 22,
      height: 14,
      decoration: BoxDecoration(
        color: c.withValues(alpha: 0.25),
        border: Border.all(color: c, width: 2),
      ),
    );
    return Padding(
      padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text('Legenda', style: t.titleLarge),
          const SizedBox(height: 8),
          item(ponto(Cores.brasa), 'Foco confirmado por satélite de órbita polar'),
          item(ponto(Cores.ambar), 'Foco preliminar (só o GOES-19 viu)'),
          item(ponto(const Color(0xFFFF7A00)), 'Em combate'),
          item(ponto(Cores.cinza, 8), 'Sem foco há mais de 24 horas'),
          item(
            ponto(Cores.iqar(CategoriaAr.ruim), 14),
            'Sensor de PM2.5, cor pela última hora (cinza: sem leitura)',
          ),
          item(area(Cores.floresta), 'FLONA do Tapajós'),
          item(area(Cores.ambar), 'Zona de amortecimento (10 km)'),
          item(
            Container(width: 24, height: 2, color: Cores.ambar),
            'Caminho estimado da fumaça até a cidade',
          ),
          item(
            const Icon(Icons.navigation, size: 18, color: Cores.agua),
            'Vento a 10 m: a seta aponta para onde ele leva a fumaça',
          ),
          const SizedBox(height: 8),
          Text(
            'Satélite: imagem VIIRS de ontem, da NASA. Mapa: OpenFreeMap, OpenStreetMap. '
            'Sensores: PurpleAir, valores corrigidos pela fórmula da EPA.',
            style: t.labelSmall,
          ),
        ],
      ),
    );
  }
}
