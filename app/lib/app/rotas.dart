import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../estado/provedores.dart';
import '../telas/alertas/tela_alertas.dart';
import '../telas/ar/tela_ar.dart';
import '../telas/evento/tela_evento.dart';
import '../telas/fogo/tela_fogo.dart';
import '../telas/mapa/tela_mapa.dart';
import '../telas/sobre/tela_sobre.dart';
import 'deep_link.dart';

GoRouter criarRoteador({String inicial = '/mapa'}) => GoRouter(
  initialLocation: inicial,
  redirect: (_, estado) => estado.uri.path == '/' ? '/mapa' : null,
  routes: [
    StatefulShellRoute.indexedStack(
      builder: (_, _, navegacao) => Moldura(navegacao),
      branches: [
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/mapa',
              builder: (_, s) =>
                  TelaMapa(eventoInicial: int.tryParse(s.uri.queryParameters['evento'] ?? '')),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [GoRoute(path: '/fogo', builder: (_, _) => const TelaFogo())],
        ),
        StatefulShellBranch(
          routes: [
            GoRoute(
              path: '/ar',
              builder: (_, s) => TelaAr(cidadeInicial: s.uri.queryParameters['cidade']),
            ),
          ],
        ),
        StatefulShellBranch(
          routes: [GoRoute(path: '/alertas', builder: (_, _) => const TelaAlertas())],
        ),
      ],
    ),
    GoRoute(
      path: '/evento/:id',
      builder: (_, s) => TelaEvento(int.tryParse(s.pathParameters['id'] ?? '') ?? 0),
    ),
    GoRoute(path: '/sobre', builder: (_, _) => const TelaSobre()),
  ],
);

final roteadorProvider = Provider<GoRouter>((ref) {
  final r = criarRoteador();
  ref.onDispose(r.dispose);
  return r;
});

/// Abre a tela de uma notificação. O foco abre por cima da lista, para o "voltar" funcionar.
void abrirCaminho(GoRouter roteador, String? caminho) {
  final rota = rotaDoCaminho(caminho);
  if (rota.startsWith('/evento/')) {
    roteador
      ..go('/fogo')
      ..push(rota);
  } else {
    roteador.go(rota);
  }
}

/// Barra de navegação de baixo e atualização automática dos dados.
class Moldura extends ConsumerStatefulWidget {
  const Moldura(this.navegacao, {super.key});

  final StatefulNavigationShell navegacao;

  @override
  ConsumerState<Moldura> createState() => _MolduraState();
}

class _MolduraState extends ConsumerState<Moldura> with WidgetsBindingObserver {
  Timer? _relogio;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _relogio = Timer.periodic(const Duration(minutes: 5), (_) => atualizarTudo(ref));
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState estado) {
    // De volta ao app: o que estava na tela pode ter mudado bastante.
    if (estado == AppLifecycleState.resumed) atualizarTudo(ref);
  }

  @override
  void dispose() {
    _relogio?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final ativos =
        ref
            .watch(eventosRecentesProvider)
            .value
            ?.valor
            .where((e) => e.status.ativo)
            .length ??
        0;
    return Scaffold(
      body: widget.navegacao,
      bottomNavigationBar: NavigationBar(
        selectedIndex: widget.navegacao.currentIndex,
        onDestinationSelected: (i) =>
            widget.navegacao.goBranch(i, initialLocation: i == widget.navegacao.currentIndex),
        destinations: [
          const NavigationDestination(
            icon: Icon(Icons.map_outlined),
            selectedIcon: Icon(Icons.map),
            label: 'Mapa',
          ),
          NavigationDestination(
            icon: Badge(
              isLabelVisible: ativos > 0,
              label: Text('$ativos'),
              child: const Icon(Icons.local_fire_department_outlined),
            ),
            selectedIcon: Badge(
              isLabelVisible: ativos > 0,
              label: Text('$ativos'),
              child: const Icon(Icons.local_fire_department),
            ),
            label: 'Fogo',
          ),
          const NavigationDestination(
            icon: Icon(Icons.air_outlined),
            selectedIcon: Icon(Icons.air),
            label: 'Ar',
          ),
          const NavigationDestination(
            icon: Icon(Icons.notifications_outlined),
            selectedIcon: Icon(Icons.notifications),
            label: 'Alertas',
          ),
        ],
      ),
    );
  }
}
