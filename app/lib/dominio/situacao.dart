import '../core/formatos.dart';
import 'modelos.dart';

enum Gravidade { calma, atencao, alerta }

/// A frase do topo: o que está acontecendo agora, a partir da FLONA.
class Situacao {
  const Situacao({
    required this.titulo,
    required this.detalhe,
    required this.gravidade,
    this.fumaca,
  });

  final String titulo;
  final String detalhe;
  final Gravidade gravidade;

  /// "Fumaça a caminho de Santarém em cerca de 3 horas", quando houver.
  final String? fumaca;

  static Situacao calcular({
    required List<Evento> eventos,
    PainelCidades? cidades,
    String? cidadeFavorita,
    bool flonaCarregada = true,
  }) {
    final ativos = eventos.where((e) => e.status.ativo).toList();
    final naFlona = ativos.where((e) => e.zona == Zona.flona).toList();
    final perto = ativos.where((e) => e.zona == Zona.buffer).toList();
    final confirmadosFlona = naFlona.where((e) => e.status != StatusEvento.preliminar).length;

    final String titulo;
    final String detalhe;
    final Gravidade gravidade;
    if (naFlona.isNotEmpty) {
      titulo = naFlona.length == 1
          ? 'Fogo dentro da FLONA'
          : '${naFlona.length} focos dentro da FLONA';
      detalhe = confirmadosFlona == naFlona.length
          ? 'Confirmado por satélite de órbita polar.'
          : confirmadosFlona == 0
          ? 'Ainda preliminar: só o satélite geoestacionário viu.'
          : '$confirmadosFlona confirmado(s), os outros ainda preliminares.';
      gravidade = Gravidade.alerta;
    } else if (perto.isNotEmpty) {
      titulo = perto.length == 1
          ? 'Fogo perto da FLONA'
          : '${perto.length} focos perto da FLONA';
      detalhe = 'Na zona de amortecimento, até 10 km do limite. Nenhum dentro da FLONA.';
      gravidade = Gravidade.atencao;
    } else if (ativos.isNotEmpty) {
      titulo = '${Formatos.plural(ativos.length, 'foco ativo', 'focos ativos')} na região';
      detalhe = flonaCarregada
          ? 'Nenhum dentro da FLONA nem na zona de amortecimento.'
          : 'O limite da FLONA ainda não foi carregado no servidor.';
      gravidade = Gravidade.atencao;
    } else {
      titulo = 'Nenhum foco ativo na região';
      detalhe = 'Nenhum satélite viu fogo nas últimas 6 horas.';
      gravidade = Gravidade.calma;
    }
    return Situacao(
      titulo: titulo,
      detalhe: detalhe,
      gravidade: gravidade,
      fumaca: _fumaca(cidades, cidadeFavorita),
    );
  }

  static String? _fumaca(PainelCidades? painel, String? favorita) {
    if (painel == null) return null;
    final comFumaca = painel.cidades.where((c) => c.fumacaACaminho).toList()
      ..sort((a, b) => (a.primeiraChegadaH ?? 99).compareTo(b.primeiraChegadaH ?? 99));
    if (comFumaca.isEmpty) return null;
    final alvo = comFumaca.firstWhere((c) => c.nome == favorita, orElse: () => comFumaca.first);
    final quando = alvo.primeiraChegadaH == null
        ? ''
        : ', chegada em ${Formatos.chegada(alvo.primeiraChegadaH!)}';
    final outras = comFumaca.length - 1;
    final mais = outras > 0 ? ' (e mais ${Formatos.plural(outras, 'cidade', 'cidades')})' : '';
    return 'Fumaça a caminho de ${alvo.nome}$quando$mais';
  }
}
