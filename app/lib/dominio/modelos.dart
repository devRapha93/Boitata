// Modelos das respostas da API do Boitatá. A leitura é tolerante: campo que falta ou vem
// com tipo inesperado vira null ou valor neutro, para um servidor mais novo não derrubar
// o app.

typedef Json = Map<String, Object?>;

double? _num(Object? v) => v is num ? v.toDouble() : null;
int? _int(Object? v) => v is num ? v.toInt() : null;
String? _txt(Object? v) => v is String ? v : null;
DateTime? _data(Object? v) => v is String ? DateTime.tryParse(v) : null;
List<Json> _lista(Object? v) => v is List ? v.whereType<Json>().toList() : const [];

// --- Focos de fogo ---------------------------------------------------------------------------

enum StatusEvento {
  preliminar('Preliminar'),
  confirmado('Confirmado'),
  emCombate('Em combate'),
  inativo('Sem foco há 24 h'),
  extinto('Extinto'),
  descartado('Descartado'),
  desconhecido('Sem classificação');

  const StatusEvento(this.rotulo);
  final String rotulo;

  bool get ativo => this == preliminar || this == confirmado || this == emCombate;

  static StatusEvento de(String? v) => switch (v) {
    'preliminar' => preliminar,
    'confirmado' => confirmado,
    'em_combate' => emCombate,
    'inativo' => inativo,
    'extinto' => extinto,
    'descartado' => descartado,
    _ => desconhecido,
  };
}

enum Zona {
  flona('Dentro da FLONA'),
  buffer('Zona de amortecimento'),
  fora('Fora da FLONA');

  const Zona(this.rotulo);
  final String rotulo;

  static Zona de(String? v) => switch (v) {
    'flona' => flona,
    'buffer' => buffer,
    _ => fora,
  };
}

const _nomesFontes = {'goes19': 'GOES-19', 'inpe': 'INPE', 'modis': 'MODIS'};

String nomeFonte(String f) =>
    _nomesFontes[f] ?? (f.startsWith('viirs') ? 'VIIRS' : f.toUpperCase());

class Evento {
  const Evento({
    required this.id,
    required this.status,
    required this.confianca,
    required this.zona,
    required this.nDeteccoes,
    required this.fontes,
    required this.primeira,
    required this.ultima,
    required this.lat,
    required this.lon,
    this.municipio,
    this.cidadeProxima,
    this.distCidadeKm,
  });

  final int id;
  final StatusEvento status;
  final int confianca;
  final Zona zona;
  final String? municipio;
  final String? cidadeProxima;
  final double? distCidadeKm;
  final int nDeteccoes;
  final List<String> fontes;
  final DateTime primeira;
  final DateTime ultima;
  final double lat;
  final double lon;

  /// Lê uma Feature GeoJSON de /api/v1/eventos.
  static Evento? daFeature(Json f) {
    final p = f['properties'];
    final g = f['geometry'];
    if (p is! Json || g is! Json) return null;
    final c = g['coordinates'];
    final id = _int(p['id']);
    final primeira = _data(p['primeira_deteccao']);
    final ultima = _data(p['ultima_deteccao']);
    if (c is! List || c.length < 2 || id == null || primeira == null || ultima == null) {
      return null;
    }
    final lon = _num(c[0]);
    final lat = _num(c[1]);
    if (lat == null || lon == null) return null;
    return Evento(
      id: id,
      status: StatusEvento.de(_txt(p['status'])),
      confianca: _int(p['confianca']) ?? 0,
      zona: Zona.de(_txt(p['zona'])),
      municipio: _txt(p['municipio']),
      cidadeProxima: _txt(p['cidade_proxima']),
      distCidadeKm: _num(p['dist_cidade_km']),
      nDeteccoes: _int(p['n_deteccoes']) ?? 0,
      fontes: (p['fontes'] is List ? p['fontes']! as List : const []).whereType<String>().toList(),
      primeira: primeira,
      ultima: ultima,
      lat: lat,
      lon: lon,
    );
  }

  static List<Evento> daColecao(Object? json) {
    if (json is! Json) return const [];
    return _lista(json['features']).map(daFeature).whereType<Evento>().toList();
  }

  /// Nomes legíveis dos satélites, sem repetir (VIIRS aparece uma vez só).
  List<String> get nomesFontes => fontes.map(nomeFonte).toSet().toList();

  String get local => municipio ?? (cidadeProxima != null ? 'perto de $cidadeProxima' : '');
}

// --- Fumaça rumo às cidades ------------------------------------------------------------------

class RotaFumaca {
  const RotaFumaca({
    required this.eventoId,
    required this.distanciaKm,
    required this.horasEstimadas,
    required this.ventoKmh,
    this.municipioOrigem,
  });

  final int eventoId;
  final String? municipioOrigem;
  final double distanciaKm;
  final double horasEstimadas;
  final double ventoKmh;

  static RotaFumaca daJson(Json j) => RotaFumaca(
    eventoId: _int(j['evento_id']) ?? 0,
    municipioOrigem: _txt(j['municipio_origem']),
    distanciaKm: _num(j['distancia_km']) ?? 0,
    horasEstimadas: _num(j['horas_estimadas']) ?? 0,
    ventoKmh: _num(j['vento_kmh']) ?? 0,
  );
}

class CidadeFumaca {
  const CidadeFumaca({
    required this.nome,
    required this.lat,
    required this.lon,
    required this.rotas,
    this.primeiraChegadaH,
  });

  final String nome;
  final double lat;
  final double lon;
  final double? primeiraChegadaH;
  final List<RotaFumaca> rotas;

  bool get fumacaACaminho => rotas.isNotEmpty;

  static CidadeFumaca daJson(Json j) => CidadeFumaca(
    nome: _txt(j['nome']) ?? '?',
    lat: _num(j['lat']) ?? 0,
    lon: _num(j['lon']) ?? 0,
    primeiraChegadaH: _num(j['primeira_chegada_h']),
    rotas: _lista(j['rotas']).map(RotaFumaca.daJson).toList(),
  );
}

class PainelCidades {
  const PainelCidades({required this.ventoDisponivel, required this.cidades});

  final bool ventoDisponivel;
  final List<CidadeFumaca> cidades;

  static PainelCidades daJson(Object? json) {
    final j = json is Json ? json : const <String, Object?>{};
    return PainelCidades(
      ventoDisponivel: j['vento_disponivel'] == true,
      cidades: _lista(j['cidades']).map(CidadeFumaca.daJson).toList(),
    );
  }
}

// --- Qualidade do ar -------------------------------------------------------------------------

enum CategoriaAr {
  boa('Boa'),
  moderada('Moderada'),
  ruim('Ruim'),
  muitoRuim('Muito ruim'),
  pessima('Péssima');

  const CategoriaAr(this.nome);
  final String nome;

  static CategoriaAr? de(String? v) => switch (v) {
    'boa' => boa,
    'moderada' => moderada,
    'ruim' => ruim,
    'muito_ruim' => muitoRuim,
    'pessima' => pessima,
    _ => null,
  };

  /// Faixa pela concentração de PM2.5 numa hora (mesmos limites do IQAr, sem a média
  /// de 24 h). Serve para colorir uma leitura de sensor, não é o IQAr oficial.
  static CategoriaAr pelaConcentracao(double pm25) => pm25 >= 125.5
      ? pessima
      : pm25 >= 75.5
      ? muitoRuim
      : pm25 >= 50.5
      ? ruim
      : pm25 >= 15.5
      ? moderada
      : boa;
}

class Iqar {
  const Iqar(this.indice, this.categoria);

  final int indice;
  final CategoriaAr categoria;

  static Iqar? daJson(Object? j) {
    if (j is! Json) return null;
    final indice = _int(j['indice']);
    final categoria = CategoriaAr.de(_txt(j['categoria']));
    return indice == null || categoria == null ? null : Iqar(indice, categoria);
  }
}

/// De onde vem o valor de um horário da previsão.
enum BaseAr {
  /// Medido por sensor nesta cidade.
  medicao('medido'),

  /// Modelo CAMS corrigido pela razão medido/previsto de um sensor próximo.
  modeloAjustado('ajustado'),

  /// Só o modelo CAMS.
  modelo('modelo');

  const BaseAr(this.rotulo);
  final String rotulo;

  static BaseAr daApi(Object? v) => switch (v) {
    'medicao' => medicao,
    'modelo_ajustado' => modeloAjustado,
    _ => modelo,
  };
}

class PrevisaoAr {
  const PrevisaoAr({
    required this.horizonteH,
    required this.hora,
    required this.fumacaLocal,
    this.pm25,
    this.media24,
    this.iqar,
    this.base = BaseAr.modelo,
  });

  final BaseAr base;

  final int horizonteH;
  final DateTime hora;
  final double? pm25;
  final double? media24;
  final Iqar? iqar;

  /// Fumaça de foco visto pelo Boitatá deve chegar antes deste horário; o modelo do ar
  /// pode ainda não ter incluído esse foco.
  final bool fumacaLocal;

  static PrevisaoAr? daJson(Json j) {
    final hora = _data(j['hora']);
    final h = _int(j['horizonte_h']);
    if (hora == null || h == null) return null;
    return PrevisaoAr(
      horizonteH: h,
      hora: hora,
      pm25: _num(j['pm25']),
      media24: _num(j['media24_pm25']),
      iqar: Iqar.daJson(j['iqar']),
      fumacaLocal: j['fumaca_local_ate_aqui'] == true,
      base: BaseAr.daApi(j['base']),
    );
  }
}

/// Fumaça medida por sensor na cidade, na última hora (PM2.5 corrigido pela EPA).
class MedicaoAr {
  const MedicaoAr({
    required this.pm25Hora,
    required this.vezesLimiteOms,
    required this.horasValidas24h,
    required this.sensores,
    this.hora,
    this.media24,
    this.iqarMedia24,
    this.fonte,
  });

  /// PM2.5 a partir do qual o servidor manda o alerta "Fumaça muito alta agora".
  static const fumacaAlta = 75.0;

  final double pm25Hora;
  final DateTime? hora;
  final double? media24;
  final Iqar? iqarMedia24;
  final int horasValidas24h;
  final double vezesLimiteOms;
  final List<String> sensores;
  final String? fonte;

  bool get fumacaMuitoAlta => pm25Hora >= fumacaAlta;

  static MedicaoAr? daJson(Object? json) {
    if (json is! Json) return null;
    final pm = _num(json['pm25_hora']);
    if (pm == null) return null;
    return MedicaoAr(
      pm25Hora: pm,
      hora: _data(json['hora']),
      media24: _num(json['media24']),
      iqarMedia24: Iqar.daJson(json['iqar_media24']),
      horasValidas24h: _int(json['horas_validas_24h']) ?? 0,
      vezesLimiteOms: _num(json['vezes_limite_oms']) ?? pm / 15,
      sensores: [
        if (json['sensores'] case final List<Object?> nomes)
          for (final n in nomes)
            if (n is String) n,
      ],
      fonte: _txt(json['fonte']),
    );
  }
}

/// Correção do modelo por um sensor (da própria cidade ou de uma vizinha).
class AjusteAr {
  const AjusteAr({required this.fator, required this.referencia, required this.distanciaKm});

  /// Medido / previsto nas últimas 12 h.
  final double fator;
  final String referencia;
  final double distanciaKm;

  static AjusteAr? daJson(Object? json) {
    if (json is! Json) return null;
    final f = _num(json['fator']);
    final r = _txt(json['referencia']);
    if (f == null || r == null) return null;
    return AjusteAr(fator: f, referencia: r, distanciaKm: _num(json['distancia_km']) ?? 0);
  }
}

/// Sensor de PM2.5 no mapa.
class SensorAr {
  const SensorAr({
    required this.id,
    required this.nome,
    required this.lat,
    required this.lon,
    required this.idExterno,
    this.cidade,
    this.pm25,
    this.momento,
  });

  final int id;
  final String nome;
  final double lat;
  final double lon;
  final String idExterno;
  final String? cidade;

  /// Última leitura válida das últimas 2 h; nulo se o sensor está calado.
  final double? pm25;
  final DateTime? momento;

  static List<SensorAr> daColecao(Object? json) {
    final fc = json is Json ? json : const <String, Object?>{};
    final saida = <SensorAr>[];
    for (final f in _lista(fc['features'])) {
      final geo = f['geometry'];
      final props = f['properties'];
      if (geo is! Json || props is! Json) continue;
      final c = geo['coordinates'];
      if (c is! List || c.length < 2) continue;
      final lon = _num(c[0]);
      final lat = _num(c[1]);
      final id = _int(props['id']);
      if (lon == null || lat == null || id == null) continue;
      saida.add(
        SensorAr(
          id: id,
          nome: _txt(props['nome']) ?? 'Sensor',
          lat: lat,
          lon: lon,
          idExterno: _txt(props['id_externo']) ?? '',
          cidade: _txt(props['cidade']),
          pm25: _num(props['pm25']),
          momento: _data(props['momento']),
        ),
      );
    }
    return saida;
  }
}

class CidadeAr {
  const CidadeAr({
    required this.nome,
    required this.lat,
    required this.lon,
    required this.previsoes,
    required this.focosACaminho,
    this.primeiraChegadaH,
    this.medicao,
    this.ajuste,
  });

  final MedicaoAr? medicao;
  final AjusteAr? ajuste;

  final String nome;
  final double lat;
  final double lon;
  final List<PrevisaoAr> previsoes;
  final int focosACaminho;
  final double? primeiraChegadaH;

  PrevisaoAr? get agora => previsoes.isEmpty ? null : previsoes.first;

  /// Pior previsão das próximas 24 h (maior índice), para ordenar e resumir.
  PrevisaoAr? get pior {
    PrevisaoAr? p;
    for (final x in previsoes) {
      if (x.iqar != null && (p == null || x.iqar!.indice > p.iqar!.indice)) p = x;
    }
    return p;
  }

  static CidadeAr daJson(Json j) => CidadeAr(
    nome: _txt(j['nome']) ?? '?',
    lat: _num(j['lat']) ?? 0,
    lon: _num(j['lon']) ?? 0,
    previsoes: _lista(j['previsoes']).map(PrevisaoAr.daJson).whereType<PrevisaoAr>().toList(),
    focosACaminho: _int(j['focos_a_caminho']) ?? 0,
    primeiraChegadaH: _num(j['primeira_chegada_h']),
    medicao: MedicaoAr.daJson(j['medicao']),
    ajuste: AjusteAr.daJson(j['ajuste']),
  );
}

class PainelAr {
  const PainelAr({
    required this.cidades,
    this.fonte,
    this.recomendacoesUrl,
    this.aviso,
    this.limiteOms = 15,
  });

  /// Diretriz da OMS para a média de 24 h de PM2.5, em µg/m³.
  final double limiteOms;

  final String? fonte;
  final String? recomendacoesUrl;
  final String? aviso;
  final List<CidadeAr> cidades;

  static PainelAr daJson(Object? json) {
    final j = json is Json ? json : const <String, Object?>{};
    return PainelAr(
      fonte: _txt(j['fonte']),
      recomendacoesUrl: _txt(j['recomendacoes_url']),
      aviso: _txt(j['aviso']),
      limiteOms: _num(j['limite_oms_24h']) ?? 15,
      cidades: _lista(j['cidades']).map(CidadeAr.daJson).toList(),
    );
  }
}

// --- Vento -----------------------------------------------------------------------------------

class LeituraVento {
  const LeituraVento({
    required this.velocidadeKmh,
    required this.direcaoGraus,
    this.de,
    this.para,
    this.rajadaKmh,
  });

  final double velocidadeKmh;

  /// De onde o vento vem, em graus a partir do norte (convenção meteorológica).
  final double direcaoGraus;
  final String? de;
  final String? para;
  final double? rajadaKmh;

  /// Para onde o vento leva a fumaça.
  double get rumo => (direcaoGraus + 180) % 360;

  static LeituraVento? daJson(Object? j) {
    if (j is! Json) return null;
    final v = _num(j['velocidade_kmh']);
    final d = _num(j['direcao_graus']);
    if (v == null || d == null) return null;
    return LeituraVento(
      velocidadeKmh: v,
      direcaoGraus: d,
      de: _txt(j['de']),
      para: _txt(j['para']),
      rajadaKmh: _num(j['rajada_kmh']),
    );
  }
}

class PontoVento {
  const PontoVento({required this.lat, required this.lon, required this.atual});

  final double lat;
  final double lon;
  final LeituraVento atual;

  static List<PontoVento> daColecao(Object? json) {
    if (json is! Json) return const [];
    final saida = <PontoVento>[];
    for (final f in _lista(json['features'])) {
      final c = (f['geometry'] as Json?)?['coordinates'];
      final atual = LeituraVento.daJson((f['properties'] as Json?)?['atual']);
      if (c is List && c.length >= 2 && atual != null) {
        final lon = _num(c[0]);
        final lat = _num(c[1]);
        if (lat != null && lon != null) saida.add(PontoVento(lat: lat, lon: lon, atual: atual));
      }
    }
    return saida;
  }
}

// --- Saúde das fontes ------------------------------------------------------------------------

class StatusFonte {
  const StatusFonte({required this.fonte, required this.ok, this.ultimoSucesso, this.erro});

  final String fonte;
  final bool ok;
  final DateTime? ultimoSucesso;
  final String? erro;

  String get nome => nomeFonte(fonte);

  static List<StatusFonte> daJson(Object? json) {
    if (json is! Json) return const [];
    return _lista(json['fontes'])
        .map(
          (j) => StatusFonte(
            fonte: _txt(j['fonte']) ?? '?',
            ok: j['ultima_execucao_ok'] == true,
            ultimoSucesso: _data(j['ultimo_sucesso']),
            erro: _txt(j['erro']),
          ),
        )
        .toList();
  }
}

// --- Alertas no app --------------------------------------------------------------------------

class ConfigAlertas {
  const ConfigAlertas({
    required this.appDisponivel,
    required this.equipe,
    required this.cidades,
    this.consentimento,
  });

  /// O servidor tem a conta de serviço do Firebase e consegue enviar para o app.
  final bool appDisponivel;

  /// Existe código de equipe configurado no servidor.
  final bool equipe;
  final List<String> cidades;
  final String? consentimento;

  static ConfigAlertas daJson(Object? json) {
    final j = json is Json ? json : const <String, Object?>{};
    final app = j['app'];
    return ConfigAlertas(
      appDisponivel: app is Json && app['disponivel'] == true,
      equipe: j['equipe'] == true,
      cidades: (j['cidades'] is List ? j['cidades']! as List : const []).whereType<String>().toList(),
      consentimento: _txt(j['consentimento']),
    );
  }
}

/// Tipos de alerta que a pessoa escolhe (os mesmos da web, menos o resumo por e-mail).
enum TipoAlerta {
  fogoFlona('fogo_flona', 'Fogo confirmado dentro da FLONA', 'Chega mesmo no horário de silêncio.'),
  fogoBuffer('fogo_buffer', 'Fogo na zona de amortecimento', 'Até 10 km do limite da FLONA.'),
  fumaca('fumaca', 'Fumaça a caminho da minha cidade', 'Quando a chegada estimada for em até 6 horas.'),
  ar('ar', 'Qualidade do ar Ruim ou pior', 'Previsão das próximas 24 horas, no máximo um aviso por dia.');

  const TipoAlerta(this.chave, this.titulo, this.detalhe);
  final String chave;
  final String titulo;
  final String detalhe;
}

class Preferencias {
  const Preferencias({required this.tipos, required this.cidades, required this.silencio});

  factory Preferencias.padrao() => const Preferencias(
    tipos: {TipoAlerta.fogoFlona, TipoAlerta.fumaca, TipoAlerta.ar},
    cidades: {'Santarém'},
    silencio: true,
  );

  final Set<TipoAlerta> tipos;
  final Set<String> cidades;

  /// Não avisar das 22h às 6h (exceto fogo confirmado na FLONA).
  final bool silencio;

  Preferencias copyWith({Set<TipoAlerta>? tipos, Set<String>? cidades, bool? silencio}) =>
      Preferencias(
        tipos: tipos ?? this.tipos,
        cidades: cidades ?? this.cidades,
        silencio: silencio ?? this.silencio,
      );

  Json toJson() => {
    'tipos': [
      for (final t in TipoAlerta.values)
        if (tipos.contains(t)) t.chave,
    ],
    'cidades': cidades.toList()..sort(),
    'silencio': silencio ? {'inicio': 22, 'fim': 6} : null,
  };

  static Preferencias daJson(Object? json) {
    if (json is! Json) return Preferencias.padrao();
    final chaves = (json['tipos'] is List ? json['tipos']! as List : const []).toSet();
    return Preferencias(
      tipos: TipoAlerta.values.where((t) => chaves.contains(t.chave)).toSet(),
      cidades: (json['cidades'] is List ? json['cidades']! as List : const [])
          .whereType<String>()
          .toSet(),
      silencio: json['silencio'] != null,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is Preferencias &&
      other.silencio == silencio &&
      other.tipos.length == tipos.length &&
      other.tipos.containsAll(tipos) &&
      other.cidades.length == cidades.length &&
      other.cidades.containsAll(cidades);

  @override
  int get hashCode => Object.hash(silencio, Object.hashAllUnordered(tipos), Object.hashAllUnordered(cidades));
}

/// Como o servidor vê este celular.
class InscricaoApp {
  const InscricaoApp({required this.inscrito, this.equipe = false, this.preferencias});

  final bool inscrito;
  final bool equipe;
  final Preferencias? preferencias;

  static InscricaoApp daJson(Object? json) {
    final j = json is Json ? json : const <String, Object?>{};
    return InscricaoApp(
      inscrito: j['inscrito'] == true,
      equipe: j['equipe'] == true,
      preferencias: j['preferencias'] == null ? null : Preferencias.daJson(j['preferencias']),
    );
  }
}
