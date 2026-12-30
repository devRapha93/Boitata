import 'dart:async';
import 'dart:io';

import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:intl/intl.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app/app.dart';
import 'app/rotas.dart';
import 'core/config.dart';
import 'dados/notificacoes.dart';
import 'dados/push.dart';
import 'estado/provedores.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  Intl.defaultLocale = 'pt_BR';
  await initializeDateFormatting('pt_BR');
  final prefs = await SharedPreferences.getInstance();

  final push = await _iniciarFirebase();
  final container = ProviderContainer(
    overrides: [
      prefsProvider.overrideWithValue(prefs),
      servicoPushProvider.overrideWithValue(push),
    ],
    // O repositório já cai para o cache sem conexão; repetir sozinho só gastaria bateria.
    retry: (_, _) => null,
  );
  if (push.disponivel) {
    final roteador = container.read(roteadorProvider);
    unawaited(Notificacoes.iniciar((caminho) => abrirCaminho(roteador, caminho)));
  }
  runApp(UncontrolledProviderScope(container: container, child: const BoitataApp()));
}

/// Firebase é opcional: sem as chaves na compilação, o app abre normalmente, sem alertas.
Future<ServicoPush> _iniciarFirebase() async {
  if (!ConfigCompilacao.firebaseConfigurado) return const ServicoPushIndisponivel();
  try {
    await Firebase.initializeApp(
      options: FirebaseOptions(
        apiKey: ConfigCompilacao.firebaseApiKey,
        appId: Platform.isIOS
            ? ConfigCompilacao.firebaseAppIdIos
            : ConfigCompilacao.firebaseAppIdAndroid,
        messagingSenderId: ConfigCompilacao.firebaseSenderId,
        projectId: ConfigCompilacao.firebaseProjectId,
        iosBundleId: 'br.com.raodevlab.boitata',
      ),
    );
    return ServicoPushFirebase();
  } on Exception catch (e) {
    debugPrint('Firebase não iniciou: $e');
    return const ServicoPushIndisponivel();
  }
}
