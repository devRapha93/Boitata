/// Configuração de compilação. Tudo vem de `--dart-define-from-file=config/firebase.json`,
/// para nenhuma chave ficar no código.
class ConfigCompilacao {
  const ConfigCompilacao._();

  /// Servidor padrão. 10.0.2.2 é o "localhost" do PC visto de dentro do emulador Android.
  static const apiUrl = String.fromEnvironment('API_URL', defaultValue: 'http://10.0.2.2:8000');

  static const versaoApp = String.fromEnvironment('VERSAO_APP', defaultValue: '1.0.0');

  static const firebaseApiKey = String.fromEnvironment('FIREBASE_API_KEY');
  static const firebaseProjectId = String.fromEnvironment('FIREBASE_PROJECT_ID');
  static const firebaseSenderId = String.fromEnvironment('FIREBASE_SENDER_ID');
  static const firebaseAppIdAndroid = String.fromEnvironment('FIREBASE_APP_ID_ANDROID');
  static const firebaseAppIdIos = String.fromEnvironment('FIREBASE_APP_ID_IOS');

  /// O app funciona sem Firebase (só sem alertas) até o projeto ser criado.
  static bool get firebaseConfigurado =>
      firebaseApiKey.isNotEmpty && firebaseProjectId.isNotEmpty && firebaseSenderId.isNotEmpty;
}
