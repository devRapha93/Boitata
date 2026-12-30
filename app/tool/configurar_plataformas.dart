// Ajusta as pastas android/ e ios/ geradas pelo `flutter create` para o Boitatá.
//
// Uso (na pasta app/):
//   flutter create --org br.com.raodevlab --project-name boitata --platforms android,ios .
//   dart run tool/configurar_plataformas.dart
//
// Pode rodar de novo quantas vezes quiser: cada ajuste confere se já foi feito.

import 'dart:io';

void main() {
  final android = Directory('android');
  final ios = Directory('ios');
  if (!android.existsSync() && !ios.existsSync()) {
    stderr.writeln('Rode antes: flutter create --org br.com.raodevlab --project-name boitata '
        '--platforms android,ios .');
    exit(1);
  }
  if (android.existsSync()) _android();
  if (ios.existsSync()) _ios();
  stdout.writeln('\nPronto. Agora: flutter pub get && flutter analyze && flutter test');
}

void _ok(String o) => stdout.writeln('  ✓ $o');

/// O `flutter create` grava CRLF no Windows; o projeto usa LF (ver .gitattributes).
String _ler(String caminho) => File(caminho).readAsStringSync().replaceAll('\r\n', '\n');

void _gravar(String caminho, String conteudo) => File(caminho).writeAsStringSync(conteudo);

/// Insere `trecho` antes de `ancora`, se `marca` ainda não estiver no arquivo.
void _inserir(String caminho, String marca, String ancora, String trecho, String descricao) {
  final s = _ler(caminho);
  if (s.contains(marca)) return _ok('$descricao (já estava)');
  if (!s.contains(ancora)) {
    stderr.writeln('  ✗ $descricao: não achei "$ancora" em $caminho. Ajuste à mão.');
    return;
  }
  _gravar(caminho, s.replaceFirst(ancora, '$trecho$ancora'));
  _ok(descricao);
}

void _copiarPasta(Directory de, Directory para) {
  for (final f in de.listSync(recursive: true).whereType<File>()) {
    final destino = File('${para.path}${f.path.substring(de.path.length)}');
    destino.parent.createSync(recursive: true);
    f.copySync(destino.path);
  }
}

void _android() {
  stdout.writeln('Android');
  const manifesto = 'android/app/src/main/AndroidManifest.xml';

  _inserir(
    manifesto,
    'POST_NOTIFICATIONS',
    '<application',
    '''<uses-permission android:name="android.permission.INTERNET" />
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <!-- Só localização aproximada: o app escolhe a cidade mais perto, nada sai do celular. -->
    <uses-permission android:name="android.permission.ACCESS_COARSE_LOCATION" />
    ''',
    'permissões (internet, notificações, localização aproximada)',
  );

  var s = _ler(manifesto);
  final rotulo = RegExp(r'android:label="[^"]*"');
  if (!s.contains('android:label="Boitatá"')) {
    _gravar(manifesto, s.replaceFirst(rotulo, 'android:label="Boitatá"'));
    _ok('nome do app: Boitatá');
  }

  _inserir(
    manifesto,
    'default_notification_channel_id',
    '</application>',
    '''    <!-- Notificações do Firebase com o app fechado: canal, ícone e cor do Boitatá. -->
        <meta-data
            android:name="com.google.firebase.messaging.default_notification_channel_id"
            android:value="alertas" />
        <meta-data
            android:name="com.google.firebase.messaging.default_notification_icon"
            android:resource="@drawable/ic_notificacao" />
        <meta-data
            android:name="com.google.firebase.messaging.default_notification_color"
            android:resource="@color/boitata_brasa" />
    ''',
    'canal, ícone e cor padrão das notificações',
  );

  // Cor usada pelo meta-data acima.
  final cores = File('android/app/src/main/res/values/boitata_cores.xml');
  if (!cores.existsSync()) {
    cores.parent.createSync(recursive: true);
    cores.writeAsStringSync('''<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="boitata_brasa">#F0522E</color>
</resources>
''');
  }
  _ok('cor da notificação');

  // HTTP sem criptografia só na versão de depuração (API local no PC).
  const debug = 'android/app/src/debug/AndroidManifest.xml';
  if (File(debug).existsSync()) {
    _inserir(
      debug,
      'usesCleartextTraffic',
      '</manifest>',
      '''    <!-- Só na depuração: permite falar com a API do PC por http://. -->
    <application android:usesCleartextTraffic="true" />
''',
      'http:// liberado só na depuração',
    );
  }

  // Ícones e silhueta da notificação.
  _copiarPasta(Directory('plataformas/android/res'), Directory('android/app/src/main/res'));
  _ok('ícone do app e silhueta da notificação');

  // No Windows, o Kotlin incremental falha com o projeto e o cache do pub em discos diferentes.
  const propriedades = 'android/gradle.properties';
  if (File(propriedades).existsSync()) {
    final p = _ler(propriedades);
    if (!p.contains('kotlin.incremental=')) {
      _gravar(propriedades, '${p.trimRight()}\nkotlin.incremental=false\n');
    }
    _ok('Kotlin incremental desligado');
  }

  // flutter_local_notifications exige "core library desugaring".
  final kts = File('android/app/build.gradle.kts');
  final groovy = File('android/app/build.gradle');
  if (kts.existsSync()) {
    var g = kts.readAsStringSync();
    if (!g.contains('isCoreLibraryDesugaringEnabled')) {
      g = g.replaceFirst('compileOptions {', 'compileOptions {\n        isCoreLibraryDesugaringEnabled = true');
    }
    if (!g.contains('desugar_jdk_libs')) {
      g = g.contains('\ndependencies {')
          ? g.replaceFirst('\ndependencies {', '\ndependencies {\n    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")')
          : '$g\ndependencies {\n    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")\n}\n';
    }
    // firebase_messaging pede Android 6 ou mais novo; maplibre e geolocator também cabem.
    if (g.contains('minSdk = flutter.minSdkVersion')) {
      g = g.replaceFirst('minSdk = flutter.minSdkVersion', 'minSdk = maxOf(flutter.minSdkVersion, 24)');
    }
    kts.writeAsStringSync(g);
    _ok('desugaring e Android mínimo no build.gradle.kts');
  } else if (groovy.existsSync()) {
    var g = groovy.readAsStringSync();
    if (!g.contains('coreLibraryDesugaringEnabled')) {
      g = g.replaceFirst('compileOptions {', 'compileOptions {\n        coreLibraryDesugaringEnabled true');
    }
    if (!g.contains('desugar_jdk_libs')) {
      g = '$g\ndependencies {\n    coreLibraryDesugaring "com.android.tools:desugar_jdk_libs:2.1.4"\n}\n';
    }
    groovy.writeAsStringSync(g);
    _ok('desugaring no build.gradle');
  }
}

void _ios() {
  stdout.writeln('iOS');
  const plist = 'ios/Runner/Info.plist';
  _inserir(
    plist,
    'NSLocationWhenInUseUsageDescription',
    '</dict>\n</plist>',
    '''	<key>NSLocationWhenInUseUsageDescription</key>
	<string>Para escolher a cidade mais perto de você nos alertas. A posição não sai do celular.</string>
	<key>UIBackgroundModes</key>
	<array>
		<string>remote-notification</string>
	</array>
''',
    'texto da localização e notificações em segundo plano',
  );
  final s = _ler(plist);
  final nome = RegExp(r'<key>CFBundleDisplayName</key>\s*<string>[^<]*</string>');
  if (nome.hasMatch(s) && !s.contains('<string>Boitatá</string>')) {
    _gravar(plist, s.replaceFirst(nome, '<key>CFBundleDisplayName</key>\n\t<string>Boitatá</string>'));
    _ok('nome do app: Boitatá');
  }
  final icone = File('ios/Runner/Assets.xcassets/AppIcon.appiconset/Icon-App-1024x1024@1x.png');
  if (icone.existsSync()) {
    File('plataformas/ios/icone-1024.png').copySync(icone.path);
    _ok('ícone 1024 (gere os outros tamanhos no Xcode ou com flutter_launcher_icons)');
  }
  stdout.writeln('  ! No Xcode: Signing & Capabilities > + Push Notifications e Background Modes.');
}
