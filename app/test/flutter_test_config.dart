import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

/// Carrega a fonte real do app: a fonte padrão dos testes é bem mais larga e muda o layout.
Future<void> testExecutable(FutureOr<void> Function() testMain) async {
  TestWidgetsFlutterBinding.ensureInitialized();
  final fonte = FontLoader('Atkinson')
    ..addFont(rootBundle.load('assets/fontes/AtkinsonHyperlegible-Regular.ttf'))
    ..addFont(rootBundle.load('assets/fontes/AtkinsonHyperlegible-Bold.ttf'));
  await fonte.load();
  await testMain();
}
