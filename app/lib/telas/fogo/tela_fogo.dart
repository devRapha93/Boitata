import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../../app/tema.dart';
import '../../componentes/componentes.dart';
import '../../core/formatos.dart';
import '../../dominio/modelos.dart';
import '../../estado/provedores.dart';

class TelaFogo extends ConsumerWidget {
  const TelaFogo({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final situacao = ref.watch(situacaoProvider);
    final eventos = ref.watch(eventosProvider);
    final cidades = ref.watch(cidadesProvider);
    final periodo = ref.watch(periodoProvider);
    final favorita = ref.watch(cidadeFavoritaProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Fogo e fumaça'),
        actions: const [BotaoSobre()],
      ),
      body: RefreshIndicator(
        onRefresh: () async {
          atualizarTudo(ref);
          try {
            await ref.read(eventosRecentesProvider.future);
          } on Object {
            // O erro aparece no próprio cartão.
          }
        },
        child: CustomScrollView(
          slivers: [
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              sliver: SliverToBoxAdapter(
                child: situacao.when(
                  data: CartaoSituacao.new,
                  loading: () => const Carregando(altura: 110),
                  error: (e, _) => EstadoErro(e, aoTentar: () => atualizarTudo(ref)),
                ),
              ),
            ),
            SliverPadding(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
              sliver: SliverToBoxAdapter(
                child: LinhaAtualizacao(ref.watch(eventosRecentesProvider).value),
              ),
            ),

            // --- Fumaça rumo às cidades
            SliverToBoxAdapter(
              child: TituloSecao(
                'Fumaça a caminho das cidades',
                complemento: cidades.value == null
                    ? null
                    : '${cidades.value!.valor.cidades.length} monitoradas',
              ),
            ),
            ...cidades.when(
              data: (d) => _listaCidades(context, ref, d.valor, favorita),
              loading: () => [const SliverToBoxAdapter(child: Carregando(altura: 80))],
              error: (e, _) => [
                SliverToBoxAdapter(
                  child: EstadoErro(e, aoTentar: () => ref.invalidate(cidadesProvider)),
                ),
              ],
            ),

            // --- Focos
            SliverToBoxAdapter(
              child: TituloSecao(
                'Focos de fogo',
                complemento: eventos.value == null ? null : _contagem(eventos.value!.valor),
              ),
            ),
            SliverToBoxAdapter(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: SegmentedButton<int>(
                  showSelectedIcon: false,
                  segments: const [
                    ButtonSegment(value: 6, label: Text('6 h')),
                    ButtonSegment(value: 24, label: Text('24 h')),
                    ButtonSegment(value: 72, label: Text('3 dias')),
                    ButtonSegment(value: 168, label: Text('7 dias')),
                  ],
                  selected: {periodo},
                  onSelectionChanged: (s) => ref.read(periodoProvider.notifier).definir(s.first),
                ),
              ),
            ),
            const SliverToBoxAdapter(child: SizedBox(height: 8)),
            ...eventos.when(
              skipLoadingOnReload: false,
              data: (d) => _listaFocos(context, d.valor, periodo),
              loading: () => [const SliverToBoxAdapter(child: Carregando())],
              error: (e, _) => [
                SliverToBoxAdapter(
                  child: EstadoErro(e, aoTentar: () => ref.invalidate(eventosProvider)),
                ),
              ],
            ),
            const SliverToBoxAdapter(child: _SaudeFontes()),
            const SliverToBoxAdapter(child: SizedBox(height: 24)),
          ],
        ),
      ),
    );
  }

  static String _contagem(List<Evento> lista) {
    final ativos = lista.where((e) => e.status.ativo).length;
    return '$ativos ativos, ${lista.length - ativos} encerrados';
  }

  List<Widget> _listaCidades(
    BuildContext context,
    WidgetRef ref,
    PainelCidades painel,
    String favorita,
  ) {
    if (!painel.ventoDisponivel) {
      return [
        const SliverToBoxAdapter(
          child: EstadoVazio(
            'Sem dados de vento agora, então não dá para estimar para onde vai a fumaça.',
            icone: Icons.air,
          ),
        ),
      ];
    }
    // A cidade da pessoa primeiro; depois as que têm fumaça, pela chegada mais próxima.
    final comFumaca = painel.cidades.where((c) => c.fumacaACaminho).toList()
      ..sort((a, b) => (a.primeiraChegadaH ?? 99).compareTo(b.primeiraChegadaH ?? 99));
    final fav = painel.cidades.where((c) => c.nome == favorita).firstOrNull;
    final mostrar = [
      if (fav != null) fav,
      ...comFumaca.where((c) => c.nome != favorita),
    ];
    final semFumaca =
        painel.cidades.length - comFumaca.length - (fav != null && !fav.fumacaACaminho ? 1 : 0);
    return [
      SliverList.separated(
        itemCount: mostrar.length,
        separatorBuilder: (_, _) => const SizedBox(height: 8),
        itemBuilder: (_, i) => Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: _CartaoCidade(mostrar[i], favorita: mostrar[i].nome == favorita),
        ),
      ),
      if (semFumaca > 0)
        SliverToBoxAdapter(
          child: EstadoVazio(
            comFumaca.isEmpty
                ? 'Com o vento atual, nenhuma cidade monitorada está no caminho da fumaça.'
                : 'As outras ${Formatos.plural(semFumaca, 'cidade', 'cidades')} não estão no '
                      'caminho da fumaça.',
          ),
        ),
    ];
  }

  List<Widget> _listaFocos(BuildContext context, List<Evento> lista, int periodo) {
    if (lista.isEmpty) {
      return [
        SliverToBoxAdapter(
          child: EstadoVazio(
            periodo < 168
                ? 'Nenhum foco no período. Escolha um período maior para ver o histórico.'
                : 'Nenhum foco nos últimos 7 dias.',
          ),
        ),
      ];
    }
    // Ativos primeiro; dentro de cada grupo, os mais recentes.
    final ordenados = [...lista]
      ..sort((a, b) {
        if (a.status.ativo != b.status.ativo) return a.status.ativo ? -1 : 1;
        if (a.zona != b.zona) return a.zona.index.compareTo(b.zona.index);
        return b.ultima.compareTo(a.ultima);
      });
    return [
      SliverList.separated(
        itemCount: ordenados.length,
        separatorBuilder: (_, _) => const SizedBox(height: 8),
        itemBuilder: (_, i) => Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: CartaoFoco(ordenados[i]),
        ),
      ),
    ];
  }
}

class _CartaoCidade extends StatelessWidget {
  const _CartaoCidade(this.cidade, {required this.favorita});

  final CidadeFumaca cidade;
  final bool favorita;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final c = cidade;
    final origens = c.rotas.map((r) => r.municipioOrigem).whereType<String>().toSet();
    return CartaoFaixa(
      cor: c.fumacaACaminho ? Cores.ambar : Cores.floresta,
      onTap: () => context.go(Uri(path: '/ar', queryParameters: {'cidade': c.nome}).toString()),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Flexible(child: Text(c.nome, style: t.titleMedium)),
                    if (favorita) ...[
                      const SizedBox(width: 6),
                      const Icon(Icons.star, size: 16, color: Cores.agua, semanticLabel: 'sua cidade'),
                    ],
                  ],
                ),
                const SizedBox(height: 2),
                Text(
                  c.fumacaACaminho
                      ? '${Formatos.plural(c.rotas.length, 'foco', 'focos')} com fumaça a caminho'
                            '${origens.isEmpty ? '' : ', de ${origens.join(', ')}'}'
                      : 'Nenhuma fumaça a caminho com o vento atual',
                  style: t.bodySmall,
                ),
              ],
            ),
          ),
          if (c.primeiraChegadaH != null) ...[
            const SizedBox(width: 12),
            Column(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Text(
                  c.primeiraChegadaH! < 1 ? '< 1 h' : '~${c.primeiraChegadaH!.round()} h',
                  style: t.titleLarge?.copyWith(color: Cores.ambar),
                ),
                Text('chegada', style: t.labelSmall),
              ],
            ),
          ],
        ],
      ),
    );
  }
}

/// Cartão de um foco, usado na lista e no mapa.
class CartaoFoco extends StatelessWidget {
  const CartaoFoco(this.evento, {super.key});

  final Evento evento;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final e = evento;
    return CartaoFaixa(
      cor: Cores.status(e.status),
      onTap: () => context.push('/evento/${e.id}'),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // Wrap: em tela estreita ou com letra grande, a etiqueta desce de linha.
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    RotuloStatus(e.status),
                    if (e.zona != Zona.fora)
                      _Etiqueta(e.zona == Zona.flona ? 'FLONA' : 'Amortecimento'),
                  ],
                ),
                const SizedBox(height: 4),
                Text(e.local.isEmpty ? 'Local sem município' : e.local, style: t.titleMedium),
                const SizedBox(height: 2),
                Text(
                  '${Formatos.plural(e.nDeteccoes, 'detecção', 'detecções')} · '
                  '${e.nomesFontes.join(', ')} · última ${Formatos.relativo(e.ultima)}',
                  style: t.bodySmall,
                ),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Column(
            children: [
              Text('${e.confianca}%', style: t.titleMedium),
              Text('confiança', style: t.labelSmall),
            ],
          ),
        ],
      ),
    );
  }
}

class _Etiqueta extends StatelessWidget {
  const _Etiqueta(this.texto);

  final String texto;

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 1),
    decoration: BoxDecoration(
      border: Border.all(color: Cores.brasa.withValues(alpha: 0.6)),
      borderRadius: BorderRadius.circular(3),
    ),
    child: Text(
      texto,
      style: const TextStyle(fontSize: 11.5, color: Cores.erro, fontWeight: FontWeight.w700),
    ),
  );
}

/// Quais satélites estão chegando, recolhido por padrão.
class _SaudeFontes extends ConsumerWidget {
  const _SaudeFontes();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final fontes = ref.watch(statusFontesProvider).value?.valor;
    if (fontes == null || fontes.isEmpty) return const SizedBox.shrink();
    final paradas = fontes.where((f) => !f.ok).length;
    final t = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(4, 16, 4, 0),
      child: ExpansionTile(
        shape: const Border(),
        collapsedShape: const Border(),
        leading: Icon(
          Icons.satellite_alt,
          color: paradas == 0 ? Cores.floresta : Cores.ambar,
        ),
        title: Text(
          paradas == 0
              ? 'Todas as fontes de satélite em dia'
              : '${Formatos.plural(paradas, 'fonte', 'fontes')} com problema',
          style: t.bodyMedium,
        ),
        children: [
          for (final f in fontes)
            ListTile(
              dense: true,
              leading: Icon(
                f.ok ? Icons.check_circle : Icons.warning_amber,
                color: f.ok ? Cores.floresta : Cores.ambar,
                size: 20,
              ),
              title: Text(f.nome),
              subtitle: Text(
                f.ultimoSucesso == null
                    ? 'Nenhuma coleta com sucesso ainda'
                    : 'Último dado ${Formatos.relativo(f.ultimoSucesso!)}',
              ),
            ),
        ],
      ),
    );
  }
}

class BotaoSobre extends StatelessWidget {
  const BotaoSobre({super.key});

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: 'Sobre o Boitatá',
    icon: const Icon(Icons.info_outline),
    onPressed: () => context.push('/sobre'),
  );
}
