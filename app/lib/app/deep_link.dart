/// Converte o `caminho` de uma notificação (o mesmo link da web, como "/?evento=12" ou
/// "/?cidade=Santar%C3%A9m&aba=ar") na rota do app.
String rotaDoCaminho(String? caminho) {
  if (caminho == null || caminho.isEmpty) return '/mapa';
  final Uri uri;
  try {
    uri = Uri.parse(caminho);
  } on FormatException {
    return '/mapa';
  }
  final q = uri.queryParameters;
  final evento = int.tryParse(q['evento'] ?? '');
  if (evento != null && evento > 0) return '/evento/$evento';
  final cidade = q['cidade'];
  if (cidade != null && cidade.isNotEmpty) {
    final aba = q['aba'] == 'ar' ? '/ar' : '/fogo';
    return Uri(path: aba, queryParameters: {'cidade': cidade}).toString();
  }
  return '/mapa';
}
