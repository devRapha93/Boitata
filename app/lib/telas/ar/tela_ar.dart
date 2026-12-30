import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/tema.dart';
import '../../componentes/componentes.dart';
import '../../core/formatos.dart';
import '../../dominio/modelos.dart';
import '../../dominio/saude.dart';
import '../../estado/provedores.dart';
import '../fogo/tela_fogo.dart' show BotaoSobre;

class TelaAr extends ConsumerWidget {
  const TelaAr({super.key, this.cidadeInicial});

  /// Vem do link de uma notificação ("/ar?cidade=Belterra").
  final String? cidadeInicial;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final painel = ref.watch(qualidadeArProvider);
    final favorita = ref.watch(cidadeFavoritaProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Qualidade do ar'), actions: const [BotaoSobre()]),
      body: painel.when(
        loading: () => const Carregando(altura: 260),
        error: (e, _) => EstadoErro(e, aoTentar: () => ref.invalidate(qualidadeArProvider)),
        data: (d) {
          final cidades = d.valor.cidades;
          if (cidades.isEmpty) {
            return EstadoVazio(d.valor.aviso ?? 'Nenhuma cidade carregada no servidor ainda.');
          }
          // A cidade do link da notificação vale até a pessoa escolher outra.
          final pedida = cidadeInicial ?? favorita;
          final nome = cidades.any((c) => c.nome == pedida)
              ? pedida
              : cidades.any((c) => c.nome == favorita)
              ? favorita
              : cidades.first.nome;
          final cidade = cidades.firstWhere((c) => c.nome == nome);
          return RefreshIndicator(
            onRefresh: () => ref.refresh(qualidadeArProvider.future),
            child: ListView(
              padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
              children: [
                _SeletorCidade(cidades: cidades, atual: nome),
                const SizedBox(height: 12),
                _Agora(cidade),
                if (cidade.medicao != null) ...[
                  const SizedBox(height: 12),
                  _Medido(cidade.medicao!, limiteOms: d.valor.limiteOms),
                ] else if (cidade.ajuste case final a?) ...[
                  const SizedBox(height: 12),
                  _AjusteVizinho(cidade.nome, a),
                ],
                if (cidade.medicao?.fumacaMuitoAlta ?? false) ...[
                  const SizedBox(height: 12),
                  _FumacaAgora(cidade.nome, cidade.medicao!),
                ],
                const SizedBox(height: 12),
                _Horizontes(cidade),
                if (cidade.focosACaminho > 0) ...[
                  const SizedBox(height: 12),
                  _AvisoFumaca(cidade),
                ],
                const SizedBox(height: 16),
                _Recomendacao(cidade, d.valor.recomendacoesUrl),
                const TituloSecao('Todas as cidades', complemento: 'pior nas próximas 24 h'),
                _TabelaCidades(cidades, selecionada: nome),
                const SizedBox(height: 16),
                LinhaAtualizacao(d),
                const SizedBox(height: 6),
                Text(
                  'Previsão de PM2.5: ${d.valor.fonte ?? 'CAMS'}, com resolução de cerca de '
                  '45 km. Onde há sensor PurpleAir (corrigido pela fórmula da EPA), a hora atual '
                  'é a medida e o modelo é multiplicado pela razão entre medido e previsto nas '
                  'últimas 12 h; o ajuste perde força nas horas seguintes e com a distância até o '
                  'sensor. O IQAr segue a Resolução Conama 506/2024 e usa a média de 24 horas, '
                  'por isso reage devagar a uma fumaça que acabou de chegar.',
                  style: Theme.of(context).textTheme.labelSmall,
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

class _SeletorCidade extends ConsumerWidget {
  const _SeletorCidade({required this.cidades, required this.atual});

  final List<CidadeAr> cidades;
  final String atual;

  @override
  Widget build(BuildContext context, WidgetRef ref) => DropdownMenu<String>(
    key: ValueKey(atual),
    initialSelection: atual,
    expandedInsets: EdgeInsets.zero,
    label: const Text('Cidade'),
    leadingIcon: const Icon(Icons.location_city),
    dropdownMenuEntries: [
      for (final c in cidades) DropdownMenuEntry(value: c.nome, label: c.nome),
    ],
    onSelected: (v) => _escolher(context, ref, v),
  );
}

class _Agora extends StatelessWidget {
  const _Agora(this.cidade);

  final CidadeAr cidade;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final agora = cidade.agora;
    final i = agora?.iqar;
    return CartaoFaixa(
      cor: i == null ? Cores.rio600 : Cores.iqar(i.categoria),
      child: Row(
        children: [
          SeloIqar(i, grande: true),
          const SizedBox(width: 16),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  i == null ? 'Sem previsão agora' : 'Qualidade ${i.categoria.nome.toLowerCase()}',
                  style: t.titleLarge,
                ),
                const SizedBox(height: 4),
                if (agora?.media24 != null)
                  Text(
                    'PM2.5 médio de 24 h: ${Formatos.numero(agora!.media24!, casas: 1)} µg/m³',
                    style: t.bodySmall,
                  ),
                if (agora?.pm25 != null)
                  Text(
                    'Nesta hora: ${Formatos.numero(agora!.pm25!, casas: 1)} µg/m³'
                    '${switch (agora.base) {
                      BaseAr.medicao => ' (medido)',
                      BaseAr.modeloAjustado => ' (modelo ajustado)',
                      BaseAr.modelo => ' (modelo)',
                    }}',
                    style: t.bodySmall,
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// O que o sensor mediu na última hora. O IQAr usa a média de 24 h e demora a reagir;
/// aqui a pessoa vê a fumaça de agora.
class _Medido extends StatelessWidget {
  const _Medido(this.m, {required this.limiteOms});

  final MedicaoAr m;
  final double limiteOms;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final cor = Cores.iqar(CategoriaAr.pelaConcentracao(m.pm25Hora));
    final quando = m.hora == null ? 'na última hora' : 'às ${Formatos.horario(m.hora!)}';
    final media = m.media24 == null
        ? 'Média de 24 h ainda incompleta (${m.horasValidas24h} de 18 horas mínimas).'
        : 'Média de 24 h medida: ${Formatos.numero(m.media24!, casas: 1)} µg/m³'
              '${m.iqarMedia24 == null ? '' : ', IQAr ${m.iqarMedia24!.indice}'}.';
    return Semantics(
      container: true,
      label:
          'Medido $quando: ${Formatos.numero(m.pm25Hora, casas: 1)} microgramas por metro '
          'cúbico, ${Formatos.numero(m.vezesLimiteOms, casas: 1)} vezes o limite da OMS. $media',
      excludeSemantics: true,
      child: CartaoFaixa(
        cor: cor,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // Texto corrido: quebra de linha em tela estreita ou com letra grande.
            Text.rich(
              TextSpan(
                children: [
                  TextSpan(text: 'Medido $quando  ', style: t.bodyMedium),
                  TextSpan(
                    text: Formatos.numero(m.pm25Hora, casas: m.pm25Hora < 10 ? 1 : 0),
                    style: t.headlineSmall?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  TextSpan(text: ' µg/m³', style: t.bodySmall),
                ],
              ),
            ),
            const SizedBox(height: 2),
            Text(
              '${Formatos.numero(m.vezesLimiteOms, casas: 1)}× o limite diário da OMS '
              '(${Formatos.numero(limiteOms)} µg/m³)',
              style: t.titleSmall?.copyWith(color: cor),
            ),
            const SizedBox(height: 6),
            Text(
              '$media ${m.sensores.length == 1 ? 'Sensor' : 'Sensores'}: '
              '${m.sensores.join(', ')}. ${m.fonte ?? 'PurpleAir, correção EPA'}.',
              style: t.bodySmall,
            ),
          ],
        ),
      ),
    );
  }
}

class _AjusteVizinho extends StatelessWidget {
  const _AjusteVizinho(this.cidade, this.a);

  final String cidade;
  final AjusteAr a;

  @override
  Widget build(BuildContext context) => CartaoFaixa(
    cor: Cores.rio600,
    child: Text(
      'Sem sensor em $cidade. A previsão foi ajustada pelo sensor de ${a.referencia}, '
      'a ${Formatos.km(a.distanciaKm)}, onde o ar medido está '
      '${Formatos.numero(a.fator, casas: 1)}× o que o modelo previa.',
      style: Theme.of(context).textTheme.bodySmall,
    ),
  );
}

class _FumacaAgora extends StatelessWidget {
  const _FumacaAgora(this.cidade, this.m);

  final String cidade;
  final MedicaoAr m;

  @override
  Widget build(BuildContext context) => Semantics(
    liveRegion: true,
    child: CartaoFaixa(
      cor: Cores.iqar(CategoriaAr.muitoRuim),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.masks_outlined, color: Cores.iqar(CategoriaAr.muitoRuim)),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              'Fumaça muito alta agora em $cidade: cerca de '
              '${Formatos.numero(m.vezesLimiteOms.round())} vezes o limite diário da OMS. '
              'Feche portas e janelas e evite sair. Crianças, idosos, gestantes e quem tem asma '
              'ou doença do coração devem ficar em casa; se precisar sair, use máscara PFF2.',
              style: Theme.of(context).textTheme.bodyMedium,
            ),
          ),
        ],
      ),
    ),
  );
}

/// Cartão de um sensor tocado no mapa.
class CartaoSensor extends StatelessWidget {
  const CartaoSensor(this.s, {super.key, this.aoVerCidade, this.limiteOms = 15});

  final SensorAr s;
  final VoidCallback? aoVerCidade;
  final double limiteOms;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final pm = s.pm25;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        CartaoFaixa(
          cor: pm == null ? Cores.cinza : Cores.iqar(CategoriaAr.pelaConcentracao(pm)),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(s.nome, style: t.titleMedium),
              const SizedBox(height: 4),
              Text(
                pm == null
                    ? 'Sem leitura nas últimas 2 horas.'
                    : 'PM2.5: ${Formatos.numero(pm, casas: 1)} µg/m³, '
                          '${Formatos.numero(pm / limiteOms, casas: 1)}× o limite diário da OMS'
                          '${s.momento == null ? '' : ' (${Formatos.horario(s.momento!)})'}.',
                style: t.bodyMedium,
              ),
              const SizedBox(height: 4),
              Text(
                'PurpleAir ${s.idExterno}, valor corrigido pela fórmula da EPA. '
                '${s.cidade == null ? 'Longe das sedes: aparece só no mapa.' : 'Mede o ar de ${s.cidade}.'}',
                style: t.bodySmall,
              ),
            ],
          ),
        ),
        if (aoVerCidade != null) ...[
          const SizedBox(height: 12),
          FilledButton(onPressed: aoVerCidade, child: Text('Ver o ar em ${s.cidade}')),
        ],
      ],
    );
  }
}

class _Horizontes extends StatelessWidget {
  const _Horizontes(this.cidade);

  final CidadeAr cidade;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Row(
      children: [
        for (final p in cidade.previsoes) ...[
          Expanded(
            child: Semantics(
              label:
                  '${Formatos.horizonte(p.horizonteH, p.hora)}: '
                  '${p.iqar == null ? 'sem dado' : 'IQAr ${p.iqar!.indice}, ${p.iqar!.categoria.nome}'}'
                  ', ${p.base.rotulo}'
                  '${p.fumacaLocal ? ', fumaça de foco próximo pode piorar' : ''}',
              excludeSemantics: true,
              child: Column(
                children: [
                  Text(
                    p.horizonteH == 0 ? 'Agora' : '+${p.horizonteH} h',
                    style: t.labelLarge?.copyWith(fontWeight: FontWeight.w700),
                  ),
                  const SizedBox(height: 6),
                  SeloIqar(p.iqar),
                  const SizedBox(height: 4),
                  Text(Formatos.horizonte(p.horizonteH, p.hora), style: t.labelSmall),
                  if (p.base != BaseAr.modelo)
                    Text(
                      p.base.rotulo,
                      style: t.labelSmall?.copyWith(
                        color: p.base == BaseAr.medicao ? Cores.agua : Cores.texto3,
                        fontWeight: p.base == BaseAr.medicao ? FontWeight.w700 : null,
                      ),
                    ),
                  if (p.fumacaLocal)
                    const Padding(
                      padding: EdgeInsets.only(top: 2),
                      child: Icon(Icons.warning_amber, size: 16, color: Cores.ambar),
                    ),
                ],
              ),
            ),
          ),
          if (p != cidade.previsoes.last) const SizedBox(width: 6),
        ],
      ],
    );
  }
}

class _AvisoFumaca extends StatelessWidget {
  const _AvisoFumaca(this.cidade);

  final CidadeAr cidade;

  @override
  Widget build(BuildContext context) {
    final chegada = cidade.primeiraChegadaH;
    return CartaoFaixa(
      cor: Cores.ambar,
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.warning_amber, color: Cores.ambar),
          const SizedBox(width: 10),
          Expanded(
            child: Text(
              'Fumaça de ${Formatos.plural(cidade.focosACaminho, 'foco ativo', 'focos ativos')} '
              'segue para ${cidade.nome}'
              '${chegada == null ? '' : ', chegada em ${Formatos.chegada(chegada)}'}. '
              'O modelo de previsão pode ainda não incluir esse fogo: o ar pode ficar pior '
              'que o previsto nos horários marcados com ⚠.',
              style: Theme.of(context).textTheme.bodyMedium,
            ),
          ),
        ],
      ),
    );
  }
}

class _Recomendacao extends StatelessWidget {
  const _Recomendacao(this.cidade, this.url);

  final CidadeAr cidade;
  final String? url;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    // Recomenda pelo pior momento das próximas 24 h: é para isso que a pessoa se prepara.
    final pior = cidade.pior?.iqar;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          pior == null ? 'O que fazer' : 'O que fazer (próximas 24 h: ${pior.categoria.nome})',
          style: t.titleMedium,
        ),
        const SizedBox(height: 6),
        Text(
          pior == null ? 'Sem previsão para recomendar.' : recomendacao(pior.categoria),
          style: t.bodyMedium,
        ),
        if (url != null)
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              onPressed: () => launchUrl(Uri.parse(url!), mode: LaunchMode.externalApplication),
              icon: const Icon(Icons.open_in_new, size: 18),
              label: const Text('Recomendações do Ministério da Saúde'),
            ),
          ),
      ],
    );
  }
}

class _TabelaCidades extends ConsumerWidget {
  const _TabelaCidades(this.cidades, {required this.selecionada});

  final List<CidadeAr> cidades;
  final String selecionada;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final ordenadas = [...cidades]
      ..sort((a, b) => (b.pior?.iqar?.indice ?? -1).compareTo(a.pior?.iqar?.indice ?? -1));
    return Card(
      child: Column(
        children: [
          for (final c in ordenadas)
            ListTile(
              selected: c.nome == selecionada,
              selectedTileColor: Cores.rio800,
              title: Text(c.nome),
              subtitle: c.pior?.iqar == null
                  ? null
                  : Text(
                      '${c.pior!.iqar!.categoria.nome} ${Formatos.horizonte(c.pior!.horizonteH, c.pior!.hora)}'
                      '${c.focosACaminho > 0 ? ' · fumaça a caminho' : ''}',
                    ),
              trailing: SeloIqar(c.pior?.iqar),
              onTap: () => _escolher(context, ref, c.nome),
            ),
        ],
      ),
    );
  }
}

/// Escolher uma cidade na tela vira a cidade da pessoa e limpa a do link.
void _escolher(BuildContext context, WidgetRef ref, String? nome) {
  if (nome == null) return;
  ref.read(cidadeFavoritaProvider.notifier).definir(nome);
  if (GoRouterState.of(context).uri.queryParameters.containsKey('cidade')) context.go('/ar');
}
