// Este arquivo existe para o `flutter create` não criar aqui o teste padrão do contador.
// Os testes do app estão em test/unidade e test/widgets.

import 'package:boitata/app/tema.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('tema usa a fonte e as cores do Boitatá', () {
    final t = temaBoitata();
    expect(t.colorScheme.primary, Cores.agua);
    expect(t.scaffoldBackgroundColor, Cores.rio950);
    expect(t.textTheme.bodyMedium?.fontFamily, 'Atkinson');
    expect(t.brightness, Brightness.dark);
  });
}
