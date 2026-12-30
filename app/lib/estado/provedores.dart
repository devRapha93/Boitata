import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../core/api.dart';
import '../core/cache.dart';
import '../core/config.dart';
import '../dados/push.dart';
import '../dados/repositorio.dart';
import '../dominio/modelos.dart';
import '../dominio/situacao.dart';

// --- Infraestrutura (sobrescrita em main.dart e nos testes) ----------------------------------

final prefsProvider = Provider<SharedPreferences>(
  (ref) => throw UnimplementedError('prefsProvider é sobrescrito em main.dart'),
);

final servicoPushProvider = Provider<ServicoPush>((ref) => const ServicoPushIndisponivel());

/// Endereço do servidor. Pode ser trocado na tela Sobre (útil para testar num celular).
class Servidor extends Notifier<String> {
  static const _chave = 'servidor';

  @override
  String build() => ref.watch(prefsProvider).getString(_chave) ?? ConfigCompilacao.apiUrl;

  Future<void> definir(String url) async {
    final limpo = url.trim();
    final prefs = ref.read(prefsProvider);
    if (limpo.isEmpty || limpo == ConfigCompilacao.apiUrl) {
      await prefs.remove(_chave);
      state = ConfigCompilacao.apiUrl;
    } else {
      await prefs.setString(_chave, limpo);
      state = limpo;
    }
  }
}

final servidorProvider = NotifierProvider<Servidor, String>(Servidor.new);

final clienteApiProvider = Provider<ClienteApi>((ref) {
  final cliente = ClienteApi(ref.watch(servidorProvider));
  ref.onDispose(cliente.fechar);
  return cliente;
});

final repositorioProvider = Provider<Repositorio>(
  (ref) => Repositorio(ref.watch(clienteApiProvider), CacheLocal(ref.watch(prefsProvider))),
);

// --- Escolhas da pessoa ----------------------------------------------------------------------

/// Período da lista de focos, em horas.
class Periodo extends Notifier<int> {
  static const opcoes = [6, 24, 72, 168];

  @override
  int build() => 24;

  void definir(int horas) => state = horas;
}

final periodoProvider = NotifierProvider<Periodo, int>(Periodo.new);

/// Cidade que a pessoa acompanha (fumaça e qualidade do ar). Fica gravada no aparelho.
class CidadeFavorita extends Notifier<String> {
  static const _chave = 'cidade';

  @override
  String build() => ref.watch(prefsProvider).getString(_chave) ?? 'Santarém';

  Future<void> definir(String nome) async {
    state = nome;
    await ref.read(prefsProvider).setString(_chave, nome);
  }
}

final cidadeFavoritaProvider = NotifierProvider<CidadeFavorita, String>(CidadeFavorita.new);

// --- Dados do servidor -----------------------------------------------------------------------

final eventosProvider = FutureProvider<Dados<List<Evento>>>(
  (ref) => ref.watch(repositorioProvider).eventos(horas: ref.watch(periodoProvider)),
);

/// Focos ativos agora (últimas 24 h), independente do período escolhido na lista.
final eventosRecentesProvider = FutureProvider<Dados<List<Evento>>>(
  (ref) => ref.watch(repositorioProvider).eventos(horas: 24),
);

final eventoProvider = FutureProvider.family<Evento?, int>(
  (ref, id) => ref.watch(repositorioProvider).evento(id),
);

final cidadesProvider = FutureProvider<Dados<PainelCidades>>(
  (ref) => ref.watch(repositorioProvider).cidades(),
);

final qualidadeArProvider = FutureProvider<Dados<PainelAr>>(
  (ref) => ref.watch(repositorioProvider).qualidadeAr(),
);

final sensoresProvider = FutureProvider<Dados<List<SensorAr>>>(
  (ref) => ref.watch(repositorioProvider).sensores(),
);

final ventoProvider = FutureProvider<Dados<List<PontoVento>>>(
  (ref) => ref.watch(repositorioProvider).vento(),
);

final areasProvider = FutureProvider<Dados<Json>>((ref) => ref.watch(repositorioProvider).areas());

final statusFontesProvider = FutureProvider<Dados<List<StatusFonte>>>(
  (ref) => ref.watch(repositorioProvider).status(),
);

/// A frase do topo. Recalcula quando chegam focos, rotas de fumaça ou a cidade muda.
final situacaoProvider = Provider<AsyncValue<Situacao>>((ref) {
  final eventos = ref.watch(eventosRecentesProvider);
  final cidades = ref.watch(cidadesProvider).value?.valor;
  final areas = ref.watch(areasProvider).value?.valor;
  final favorita = ref.watch(cidadeFavoritaProvider);
  final flona =
      areas == null ||
      ((areas['features'] as List?) ?? const [])
          .whereType<Json>()
          .any((f) => (f['properties'] as Json?)?['tipo'] == 'flona');
  return eventos.whenData(
    (d) => Situacao.calcular(
      eventos: d.valor,
      cidades: cidades,
      cidadeFavorita: favorita,
      flonaCarregada: flona,
    ),
  );
});

/// Recarrega tudo que aparece nas telas (puxar para atualizar, volta ao app, a cada 5 min).
void atualizarTudo(WidgetRef ref) {
  ref
    ..invalidate(eventosProvider)
    ..invalidate(eventosRecentesProvider)
    ..invalidate(cidadesProvider)
    ..invalidate(qualidadeArProvider)
    ..invalidate(ventoProvider)
    ..invalidate(sensoresProvider)
    ..invalidate(statusFontesProvider);
}

// --- Alertas no app --------------------------------------------------------------------------

class EstadoAlertas {
  const EstadoAlertas({
    required this.pushNoApp,
    required this.config,
    required this.permissao,
    required this.inscricao,
    this.token,
  });

  /// O app foi compilado com Firebase.
  final bool pushNoApp;
  final ConfigAlertas config;
  final PermissaoPush permissao;
  final InscricaoApp inscricao;
  final String? token;

  bool get ativo => inscricao.inscrito && token != null;

  EstadoAlertas copiar({PermissaoPush? permissao, InscricaoApp? inscricao, String? token}) =>
      EstadoAlertas(
        pushNoApp: pushNoApp,
        config: config,
        permissao: permissao ?? this.permissao,
        inscricao: inscricao ?? this.inscricao,
        token: token ?? this.token,
      );
}

class FalhaAlertas implements Exception {
  const FalhaAlertas(this.mensagem);
  final String mensagem;
  @override
  String toString() => mensagem;
}

class ControleAlertas extends AsyncNotifier<EstadoAlertas> {
  ServicoPush get _push => ref.read(servicoPushProvider);
  Repositorio get _repo => ref.read(repositorioProvider);
  Preferencias? _ultimas;
  String? _ultimoCodigo;

  @override
  Future<EstadoAlertas> build() async {
    final push = ref.watch(servicoPushProvider);
    final repo = ref.watch(repositorioProvider);
    final config = await repo.configAlertas();
    if (!push.disponivel) {
      return EstadoAlertas(
        pushNoApp: false,
        config: config,
        permissao: PermissaoPush.naoPerguntada,
        inscricao: const InscricaoApp(inscrito: false),
      );
    }
    final permissao = await push.permissao();
    final token = permissao == PermissaoPush.concedida ? await push.token() : null;
    final inscricao = token == null
        ? const InscricaoApp(inscrito: false)
        : await repo.consultar(token);

    // O Firebase pode trocar o token sozinho: reinscreve com as mesmas escolhas.
    final sub = push.tokenRenovado.listen((novo) async {
      final atual = state.value;
      if (atual == null || !atual.inscricao.inscrito) return;
      try {
        final r = await _repo.inscrever(
          token: novo,
          plataforma: _push.plataforma,
          preferencias: atual.inscricao.preferencias ?? Preferencias.padrao(),
          versaoApp: ConfigCompilacao.versaoApp,
        );
        state = AsyncData(atual.copiar(inscricao: r, token: novo));
      } on Object {
        // Tenta de novo na próxima abertura do app.
      }
    });
    ref.onDispose(sub.cancel);

    return EstadoAlertas(
      pushNoApp: true,
      config: config,
      permissao: permissao,
      inscricao: inscricao,
      token: token,
    );
  }

  EstadoAlertas get _atual =>
      state.value ?? (throw const FalhaAlertas('Os alertas ainda estão carregando.'));

  Future<void> ativar(Preferencias preferencias, {String? codigoEquipe}) async {
    final atual = _atual;
    final permissao = await _push.pedirPermissao();
    if (permissao != PermissaoPush.concedida) {
      state = AsyncData(atual.copiar(permissao: permissao));
      throw const FalhaAlertas(
        'Sem permissão para notificações. Libere nas configurações do celular.',
      );
    }
    final token = await _push.token();
    if (token == null) {
      throw const FalhaAlertas('O celular não gerou o código de notificação. Tente de novo.');
    }
    _ultimas = preferencias;
    _ultimoCodigo = codigoEquipe;
    final r = await _repo.inscrever(
      token: token,
      plataforma: _push.plataforma,
      preferencias: preferencias,
      codigoEquipe: codigoEquipe,
      versaoApp: ConfigCompilacao.versaoApp,
    );
    state = AsyncData(atual.copiar(permissao: permissao, inscricao: r, token: token));
  }

  Future<void> salvar(Preferencias preferencias, {String? codigoEquipe}) async {
    final atual = _atual;
    final token = atual.token;
    if (token == null) return ativar(preferencias, codigoEquipe: codigoEquipe);
    final InscricaoApp r;
    if (codigoEquipe != null && codigoEquipe.isNotEmpty && codigoEquipe != _ultimoCodigo) {
      r = await _repo.inscrever(
        token: token,
        plataforma: _push.plataforma,
        preferencias: preferencias,
        codigoEquipe: codigoEquipe,
        versaoApp: ConfigCompilacao.versaoApp,
      );
      _ultimoCodigo = codigoEquipe;
    } else {
      r = await _repo.mudar(token, preferencias);
    }
    _ultimas = preferencias;
    state = AsyncData(atual.copiar(inscricao: r));
  }

  Future<void> testar() async {
    final token = _atual.token;
    if (token == null) throw const FalhaAlertas('Ative os alertas antes de testar.');
    await _repo.testar(token);
  }

  Future<void> desativar() async {
    final atual = _atual;
    final token = atual.token;
    if (token != null) await _repo.cancelar(token);
    await _push.apagarToken();
    state = AsyncData(
      EstadoAlertas(
        pushNoApp: atual.pushNoApp,
        config: atual.config,
        permissao: atual.permissao,
        inscricao: const InscricaoApp(inscrito: false),
      ),
    );
  }

  /// Últimas preferências enviadas nesta sessão (para o formulário não perder o que mudou).
  Preferencias? get ultimas => _ultimas;
}

final alertasProvider = AsyncNotifierProvider<ControleAlertas, EstadoAlertas>(
  ControleAlertas.new,
);
