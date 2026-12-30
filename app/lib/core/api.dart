import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

/// Falha ao falar com o servidor, já com uma mensagem que pode ir para a tela.
class ErroApi implements Exception {
  const ErroApi(this.mensagem, {this.status});

  final String mensagem;
  final int? status;

  bool get semConexao => status == null;

  @override
  String toString() => mensagem;
}

/// Cliente JSON da API do Boitatá.
class ClienteApi {
  ClienteApi(String base, {http.Client? cliente, this.limite = const Duration(seconds: 20)})
    : base = Uri.parse(base.endsWith('/') ? base.substring(0, base.length - 1) : base),
      _http = cliente ?? http.Client();

  final Uri base;
  final Duration limite;
  final http.Client _http;

  Uri url(String caminho, [Map<String, String>? consulta]) => base.replace(
    path: '${base.path}$caminho',
    queryParameters: consulta == null || consulta.isEmpty ? null : consulta,
  );

  Future<Object?> obter(String caminho, {Map<String, String>? consulta}) =>
      _executar(() => _http.get(url(caminho, consulta), headers: _cabecalhos));

  Future<Object?> enviar(String metodo, String caminho, [Object? corpo]) => _executar(() {
    final req = http.Request(metodo, url(caminho))
      ..headers.addAll({..._cabecalhos, 'Content-Type': 'application/json'})
      ..body = corpo == null ? '' : jsonEncode(corpo);
    return _http.send(req).then(http.Response.fromStream);
  });

  static const _cabecalhos = {'Accept': 'application/json'};

  Future<Object?> _executar(Future<http.Response> Function() pedido) async {
    final http.Response r;
    try {
      r = await pedido().timeout(limite);
    } on TimeoutException {
      throw const ErroApi('O servidor do Boitatá demorou demais para responder.');
    } on SocketException {
      throw const ErroApi('Sem conexão com o servidor do Boitatá.');
    } on http.ClientException {
      throw const ErroApi('Sem conexão com o servidor do Boitatá.');
    }
    final texto = utf8.decode(r.bodyBytes);
    Object? dados;
    try {
      dados = texto.isEmpty ? null : jsonDecode(texto);
    } on FormatException {
      dados = null;
    }
    if (r.statusCode >= 200 && r.statusCode < 300) return dados;
    throw ErroApi(_mensagem(r.statusCode, dados), status: r.statusCode);
  }

  /// O FastAPI devolve {"detail": "texto"} ou {"detail": [erros de validação]}.
  static String _mensagem(int status, Object? dados) {
    if (dados is Map<String, Object?>) {
      final detalhe = dados['detail'];
      if (detalhe is String && detalhe.isNotEmpty) return detalhe;
      if (detalhe is List) return 'Confira os dados enviados.';
    }
    return switch (status) {
      404 => 'Não encontrado.',
      429 => 'Muitas tentativas. Tente de novo em alguns minutos.',
      >= 500 => 'O servidor do Boitatá está com problemas (erro $status).',
      _ => 'Erro $status ao falar com o servidor.',
    };
  }

  void fechar() => _http.close();
}
