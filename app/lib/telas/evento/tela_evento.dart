import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/tema.dart';
import '../../componentes/componentes.dart';
import '../../core/formatos.dart';
import '../../dominio/modelos.dart';
import '../../estado/provedores.dart';

class TelaEvento extends ConsumerWidget {
  const TelaEvento(this.id, {super.key});

  final int id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final evento = ref.watch(eventoProvider(id));
    return Scaffold(
      appBar: AppBar(title: Text('Foco $id')),
      body: evento.when(
        loading: () => const Carregando(altura: 240),
        error: (e, _) => EstadoErro(e, aoTentar: () => ref.invalidate(eventoProvider(id))),
        data: (e) => e == null
            ? const EstadoVazio(
                'Este foco não existe mais no servidor. Ele pode ter sido juntado a outro foco '
                'próximo.',
                icone: Icons.search_off,
              )
            : RefreshIndicator(
                onRefresh: () => ref.refresh(eventoProvider(id).future),
                child: _Detalhes(e),
              ),
      ),
    );
  }
}

class _Detalhes extends StatelessWidget {
  const _Detalhes(this.e);

  final Evento e;

  String get _coordenadas => '${e.lat.toStringAsFixed(5)}, ${e.lon.toStringAsFixed(5)}';

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        CartaoFaixa(
          cor: Cores.status(e.status),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              RotuloStatus(e.status),
              const SizedBox(height: 6),
              Text(e.local.isEmpty ? 'Local sem município' : e.local, style: t.headlineSmall),
              const SizedBox(height: 4),
              Text(e.zona.rotulo, style: t.bodyMedium?.copyWith(color: _corZona(e.zona))),
              const SizedBox(height: 14),
              _Confianca(e.confianca),
            ],
          ),
        ),
        const SizedBox(height: 8),
        Text(_explicacao(e), style: t.bodySmall),
        const TituloSecao('Detecções'),
        _Linha('Satélites', e.nomesFontes.join(', ')),
        _Linha('Detecções', Formatos.numero(e.nDeteccoes)),
        _Linha('Primeira', Formatos.horario(e.primeira)),
        _Linha('Última', '${Formatos.horario(e.ultima)} (${Formatos.relativo(e.ultima)})'),
        const TituloSecao('Local'),
        if (e.municipio != null) _Linha('Município', e.municipio!),
        if (e.cidadeProxima != null)
          _Linha(
            'Cidade mais próxima',
            e.distCidadeKm == null
                ? e.cidadeProxima!
                : '${e.cidadeProxima} (${Formatos.km(e.distCidadeKm!)})',
          ),
        _Linha('Coordenadas', _coordenadas),
        const SizedBox(height: 20),
        FilledButton.icon(
          onPressed: () => context.go('/mapa?evento=${e.id}'),
          icon: const Icon(Icons.map_outlined),
          label: const Text('Ver no mapa'),
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () => _abrirRota(context),
                icon: const Icon(Icons.directions),
                label: const Text('Como chegar'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: () async {
                  await Clipboard.setData(ClipboardData(text: _coordenadas));
                  if (context.mounted) {
                    ScaffoldMessenger.of(context).showSnackBar(
                      const SnackBar(content: Text('Coordenadas copiadas.')),
                    );
                  }
                },
                icon: const Icon(Icons.copy),
                label: const Text('Copiar posição'),
              ),
            ),
          ],
        ),
      ],
    );
  }

  Future<void> _abrirRota(BuildContext context) async {
    final url = Uri.https('www.google.com', '/maps/dir/', {
      'api': '1',
      'destination': '${e.lat},${e.lon}',
    });
    final abriu = await launchUrl(url, mode: LaunchMode.externalApplication);
    if (!abriu && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Nenhum app de mapas encontrado no celular.')),
      );
    }
  }

  static Color _corZona(Zona z) => switch (z) {
    Zona.flona => Cores.erro,
    Zona.buffer => Cores.ambar,
    Zona.fora => Cores.texto2,
  };

  static String _explicacao(Evento e) => switch (e.status) {
    StatusEvento.preliminar =>
      'Preliminar: só o satélite geoestacionário (GOES-19) viu. Ele passa a cada 10 minutos, '
          'mas com pixel de 2 km; a confirmação vem de um satélite de órbita polar.',
    StatusEvento.confirmado =>
      'Confirmado por satélite de órbita polar (VIIRS ou MODIS), com pixel de até 375 m.',
    StatusEvento.emCombate => 'Marcado pela equipe como em combate.',
    StatusEvento.extinto => 'Marcado pela equipe como extinto.',
    StatusEvento.descartado => 'Descartado pela equipe: não era fogo ou já foi verificado.',
    StatusEvento.inativo => 'Nenhum satélite vê fogo neste ponto há mais de 24 horas.',
    StatusEvento.desconhecido => '',
  };
}

class _Confianca extends StatelessWidget {
  const _Confianca(this.valor);

  final int valor;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Semantics(
      label: 'Confiança de $valor por cento',
      excludeSemantics: true,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text('Confiança', style: t.bodySmall),
              const Spacer(),
              Text('$valor%', style: t.titleMedium),
            ],
          ),
          const SizedBox(height: 6),
          ClipRRect(
            borderRadius: BorderRadius.circular(2),
            child: LinearProgressIndicator(
              value: valor / 100,
              minHeight: 6,
              backgroundColor: Cores.rio700,
              color: valor >= 75 ? Cores.brasa : Cores.ambar,
            ),
          ),
        ],
      ),
    );
  }
}

class _Linha extends StatelessWidget {
  const _Linha(this.rotulo, this.valor);

  final String rotulo;
  final String valor;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(width: 150, child: Text(rotulo, style: t.bodySmall)),
          Expanded(child: Text(valor, style: t.bodyMedium)),
        ],
      ),
    );
  }
}
