import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

/// Último dado bom de cada consulta, para o app abrir sem internet no meio do rio.
class CacheLocal {
  CacheLocal(this._prefs);

  final SharedPreferences _prefs;
  static const _prefixo = 'cache:';

  Future<void> salvar(String chave, Object? valor, {DateTime? quando}) => _prefs.setString(
    '$_prefixo$chave',
    jsonEncode({'t': (quando ?? DateTime.now()).toUtc().toIso8601String(), 'v': valor}),
  );

  ({Object? valor, DateTime quando})? ler(String chave) {
    final bruto = _prefs.getString('$_prefixo$chave');
    if (bruto == null) return null;
    try {
      final m = jsonDecode(bruto) as Map<String, Object?>;
      return (valor: m['v'], quando: DateTime.parse(m['t']! as String));
    } on Object {
      return null; // cache corrompido: ignora
    }
  }
}

/// Um dado com a hora em que foi obtido e se veio do cache (sem conexão).
class Dados<T> {
  const Dados(this.valor, this.atualizadoEm, {this.doCache = false});

  final T valor;
  final DateTime atualizadoEm;
  final bool doCache;
}
