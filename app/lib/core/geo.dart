import 'dart:math' as math;

/// Distância em km entre dois pontos (fórmula de haversine).
double distanciaKm(double lat1, double lon1, double lat2, double lon2) {
  const raio = 6371.0;
  double rad(double g) => g * math.pi / 180;
  final dLat = rad(lat2 - lat1);
  final dLon = rad(lon2 - lon1);
  final a =
      math.pow(math.sin(dLat / 2), 2) +
      math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.pow(math.sin(dLon / 2), 2);
  return 2 * raio * math.asin(math.sqrt(a));
}

/// Item mais próximo de (lat, lon), com a distância; null se a lista estiver vazia.
({T item, double km})? maisProximo<T>(
  double lat,
  double lon,
  Iterable<T> itens,
  ({double lat, double lon}) Function(T) posicao,
) {
  ({T item, double km})? melhor;
  for (final i in itens) {
    final p = posicao(i);
    final d = distanciaKm(lat, lon, p.lat, p.lon);
    if (melhor == null || d < melhor.km) melhor = (item: i, km: d);
  }
  return melhor;
}

/// Ponto cardeal em português (L = leste, O = oeste).
String cardinal(double graus) {
  const nomes = ['N', 'NE', 'L', 'SE', 'S', 'SO', 'O', 'NO'];
  return nomes[(((graus % 360) + 22.5) ~/ 45) % 8];
}
