import 'package:flutter/material.dart';

import '../dominio/modelos.dart';
import '../dominio/situacao.dart';

/// Paleta da web: água do Tapajós nos painéis, brasa para o fogo, verde para a floresta.
abstract final class Cores {
  static const rio950 = Color(0xFF0B2124);
  static const rio900 = Color(0xFF0F2A2E);
  static const rio800 = Color(0xFF153539);
  static const rio700 = Color(0xFF1F4549);
  static const rio600 = Color(0xFF2C5A5E);
  static const texto = Color(0xFFE9F1EF);
  static const texto2 = Color(0xFFA5BDB9);
  static const texto3 = Color(0xFF74938F);
  static const agua = Color(0xFF63C7BF);
  static const brasa = Color(0xFFF0522E);
  static const ambar = Color(0xFFF5B83D);
  static const floresta = Color(0xFF4FAE6A);
  static const cinza = Color(0xFF8A9A97);
  static const erro = Color(0xFFFF9B85);

  static Color status(StatusEvento s) => switch (s) {
    StatusEvento.preliminar => ambar,
    StatusEvento.confirmado => brasa,
    StatusEvento.emCombate => const Color(0xFFFF7A00),
    StatusEvento.extinto => floresta,
    StatusEvento.descartado => const Color(0xFF5F6F6C),
    StatusEvento.inativo || StatusEvento.desconhecido => cinza,
  };

  /// Cores do IQAr (Resolução Conama 506/2024).
  static Color iqar(CategoriaAr c) => switch (c) {
    CategoriaAr.boa => const Color(0xFF2E9E4F),
    CategoriaAr.moderada => const Color(0xFFE3C21A),
    CategoriaAr.ruim => const Color(0xFFF08A24),
    CategoriaAr.muitoRuim => const Color(0xFFD93025),
    CategoriaAr.pessima => const Color(0xFF8E3AA8),
  };

  /// Texto legível sobre a cor do IQAr (o amarelo pede texto escuro).
  static Color sobreIqar(CategoriaAr c) =>
      c == CategoriaAr.moderada || c == CategoriaAr.ruim ? rio950 : Colors.white;

  static Color gravidade(Gravidade g) => switch (g) {
    Gravidade.calma => floresta,
    Gravidade.atencao => ambar,
    Gravidade.alerta => brasa,
  };
}

ThemeData temaBoitata() {
  const esquema = ColorScheme.dark(
    primary: Cores.agua,
    onPrimary: Cores.rio950,
    secondary: Cores.ambar,
    onSecondary: Cores.rio950,
    error: Cores.erro,
    onError: Cores.rio950,
    surface: Cores.rio900,
    onSurface: Cores.texto,
    onSurfaceVariant: Cores.texto2,
    surfaceContainerLowest: Cores.rio950,
    surfaceContainerLow: Cores.rio900,
    surfaceContainer: Cores.rio800,
    surfaceContainerHigh: Cores.rio800,
    surfaceContainerHighest: Cores.rio700,
    outline: Cores.rio600,
    outlineVariant: Color(0xFF234E52),
  );
  const raio = BorderRadius.all(Radius.circular(6));
  final base = ThemeData(useMaterial3: true, colorScheme: esquema, fontFamily: 'Atkinson');
  final texto = base.textTheme.apply(bodyColor: Cores.texto, displayColor: Cores.texto);
  return base.copyWith(
    scaffoldBackgroundColor: Cores.rio950,
    textTheme: texto.copyWith(
      headlineSmall: texto.headlineSmall?.copyWith(fontWeight: FontWeight.w700, height: 1.15),
      titleLarge: texto.titleLarge?.copyWith(fontWeight: FontWeight.w700),
      titleMedium: texto.titleMedium?.copyWith(fontWeight: FontWeight.w700),
      bodySmall: texto.bodySmall?.copyWith(color: Cores.texto2),
      labelSmall: texto.labelSmall?.copyWith(color: Cores.texto3, letterSpacing: 0.2),
    ),
    appBarTheme: const AppBarTheme(
      backgroundColor: Cores.rio950,
      foregroundColor: Cores.texto,
      elevation: 0,
      scrolledUnderElevation: 0,
      centerTitle: false,
    ),
    cardTheme: const CardThemeData(
      color: Cores.rio900,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: raio),
    ),
    navigationBarTheme: NavigationBarThemeData(
      backgroundColor: Cores.rio900,
      indicatorColor: Cores.rio600,
      height: 68,
      labelTextStyle: WidgetStateProperty.resolveWith(
        (s) => TextStyle(
          fontSize: 12.5,
          fontWeight: s.contains(WidgetState.selected) ? FontWeight.w700 : FontWeight.w400,
          color: s.contains(WidgetState.selected) ? Cores.texto : Cores.texto2,
        ),
      ),
    ),
    chipTheme: base.chipTheme.copyWith(
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(4))),
      side: const BorderSide(color: Cores.rio600),
      backgroundColor: Colors.transparent,
      selectedColor: Cores.agua.withValues(alpha: 0.18),
      labelStyle: const TextStyle(color: Cores.texto),
    ),
    segmentedButtonTheme: SegmentedButtonThemeData(
      style: ButtonStyle(
        shape: const WidgetStatePropertyAll(
          RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(4))),
        ),
        side: const WidgetStatePropertyAll(BorderSide(color: Cores.rio600)),
        backgroundColor: WidgetStateProperty.resolveWith(
          (s) => s.contains(WidgetState.selected) ? Cores.rio600 : Colors.transparent,
        ),
        foregroundColor: const WidgetStatePropertyAll(Cores.texto),
        visualDensity: VisualDensity.compact,
      ),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        shape: const RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(4))),
        textStyle: const TextStyle(fontFamily: 'Atkinson', fontWeight: FontWeight.w700),
        minimumSize: const Size(0, 46),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: Cores.texto,
        side: const BorderSide(color: Cores.rio600),
        shape: const RoundedRectangleBorder(borderRadius: BorderRadius.all(Radius.circular(4))),
        textStyle: const TextStyle(fontFamily: 'Atkinson', fontWeight: FontWeight.w700),
        minimumSize: const Size(0, 46),
      ),
    ),
    inputDecorationTheme: const InputDecorationTheme(
      filled: true,
      fillColor: Color(0x47000000),
      border: OutlineInputBorder(borderRadius: BorderRadius.all(Radius.circular(4))),
      enabledBorder: OutlineInputBorder(
        borderRadius: BorderRadius.all(Radius.circular(4)),
        borderSide: BorderSide(color: Cores.rio600),
      ),
    ),
    dividerTheme: const DividerThemeData(color: Color(0x14FFFFFF), space: 1),
    snackBarTheme: const SnackBarThemeData(
      behavior: SnackBarBehavior.floating,
      backgroundColor: Cores.rio700,
      contentTextStyle: TextStyle(color: Cores.texto, fontFamily: 'Atkinson'),
    ),
    bottomSheetTheme: const BottomSheetThemeData(
      backgroundColor: Cores.rio900,
      showDragHandle: true,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(10)),
      ),
    ),
  );
}
