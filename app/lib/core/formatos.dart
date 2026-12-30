import 'package:intl/intl.dart';

/// Textos de hora, distância e número no jeito brasileiro.
class Formatos {
  const Formatos._();

  static final _hora = DateFormat('HH:mm', 'pt_BR');
  static final _diaHora = DateFormat("d 'de' MMM, HH:mm", 'pt_BR');

  /// "agora mesmo", "há 5 min", "há 2 h", "há 3 dias".
  static String relativo(DateTime quando, {DateTime? agora}) {
    final d = (agora ?? DateTime.now()).difference(quando);
    if (d.inMinutes < 1) return 'agora mesmo';
    if (d.inMinutes < 60) return 'há ${d.inMinutes} min';
    if (d.inHours < 24) return 'há ${d.inHours} h';
    final dias = d.inDays;
    return dias == 1 ? 'há 1 dia' : 'há $dias dias';
  }

  /// "14:05" se for hoje, senão "3 de jan., 14:05".
  static String horario(DateTime quando, {DateTime? agora}) {
    final local = quando.toLocal();
    final hoje = (agora ?? DateTime.now()).toLocal();
    final mesmoDia =
        local.year == hoje.year && local.month == hoje.month && local.day == hoje.day;
    return mesmoDia ? _hora.format(local) : _diaHora.format(local);
  }

  /// "agora", "às 17h", "amanhã às 15h" para os horizontes da previsão.
  static String horizonte(int horas, DateTime quando, {DateTime? agora}) {
    if (horas == 0) return 'agora';
    final local = quando.toLocal();
    final hoje = (agora ?? DateTime.now()).toLocal();
    final amanha = DateTime(hoje.year, hoje.month, hoje.day + 1);
    final eAmanha =
        local.year == amanha.year && local.month == amanha.month && local.day == amanha.day;
    return '${eAmanha ? 'amanhã ' : ''}às ${local.hour}h';
  }

  /// Tempo estimado de chegada da fumaça.
  static String chegada(double horas) {
    if (horas < 1) return 'menos de 1 hora';
    final h = horas.round();
    return 'cerca de $h ${h == 1 ? 'hora' : 'horas'}';
  }

  static String numero(num valor, {int casas = 0}) =>
      NumberFormat.decimalPatternDigits(locale: 'pt_BR', decimalDigits: casas).format(valor);

  static String km(double valor) => '${numero(valor, casas: valor < 10 ? 1 : 0)} km';

  static String plural(int n, String um, String varios) => '$n ${n == 1 ? um : varios}';
}
