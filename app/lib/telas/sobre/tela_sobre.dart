import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/tema.dart';
import '../../componentes/componentes.dart';
import '../../core/config.dart';
import '../../estado/provedores.dart';

class TelaSobre extends ConsumerWidget {
  const TelaSobre({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Theme.of(context).textTheme;
    final servidor = ref.watch(servidorProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Sobre o Boitatá')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
        children: [
          Text(
            'O Boitatá junta dados gratuitos de satélite para avisar sobre fogo na FLONA do '
            'Tapajós e prever para quais cidades do Baixo Amazonas a fumaça deve ir.',
            style: t.bodyLarge,
          ),
          const SizedBox(height: 8),
          Text(
            'O nome vem do boitatá, a cobra de fogo do folclore brasileiro que protege as '
            'matas de quem as incendeia.',
            style: t.bodySmall,
          ),
          const TituloSecao('De onde vêm os dados'),
          const _Fonte('GOES-19 (NOAA)', 'Satélite geoestacionário: imagem a cada 10 min, pixel de 2 km.'),
          const _Fonte('NASA FIRMS', 'VIIRS e MODIS, de órbita polar: poucas passagens por dia, pixel de 375 m.'),
          const _Fonte('INPE Queimadas', 'Focos de vários satélites, a cada 10 minutos.'),
          const _Fonte('Open-Meteo', 'Vento a 10 m e previsão de PM2.5 do modelo CAMS (Copernicus), CC BY 4.0.'),
          const _Fonte('NASA GIBS', 'Imagem de satélite VIIRS do mapa.'),
          const _Fonte('OpenFreeMap', 'Mapa base, com dados do OpenStreetMap.'),
          const SizedBox(height: 8),
          Text(
            'É uma ferramenta de apoio. Em caso de incêndio, avise o Corpo de Bombeiros (193) '
            'e a brigada do ICMBio.',
            style: t.bodySmall?.copyWith(color: Cores.ambar),
          ),
          const TituloSecao('Servidor'),
          Text(servidor, style: t.bodyMedium),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            children: [
              OutlinedButton(
                onPressed: () => launchUrl(Uri.parse(servidor), mode: LaunchMode.externalApplication),
                child: const Text('Abrir o site'),
              ),
              // Trocar o servidor serve para testar no celular com a API do PC.
              if (kDebugMode || servidor != ConfigCompilacao.apiUrl)
                OutlinedButton(
                  onPressed: () => _trocarServidor(context, ref, servidor),
                  child: const Text('Trocar servidor'),
                ),
            ],
          ),
          const SizedBox(height: 24),
          Text('Versão ${ConfigCompilacao.versaoApp}', style: t.labelSmall),
        ],
      ),
    );
  }

  Future<void> _trocarServidor(BuildContext context, WidgetRef ref, String atual) async {
    final campo = TextEditingController(text: atual);
    final novo = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Endereço do servidor'),
        content: TextField(
          controller: campo,
          keyboardType: TextInputType.url,
          autocorrect: false,
          decoration: const InputDecoration(
            helperText: 'Ex.: http://192.168.0.10:8000 (o IP do PC na rede Wi-Fi)',
            helperMaxLines: 2,
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, ConfigCompilacao.apiUrl),
            child: const Text('Padrão'),
          ),
          TextButton(onPressed: () => Navigator.pop(c, campo.text), child: const Text('Salvar')),
        ],
      ),
    );
    campo.dispose();
    if (novo == null) return;
    final uri = Uri.tryParse(novo.trim());
    if (uri == null || !uri.hasScheme || uri.host.isEmpty) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Endereço inválido. Use http:// ou https:// e o IP.')),
        );
      }
      return;
    }
    await ref.read(servidorProvider.notifier).definir(novo);
    atualizarTudo(ref);
    ref.invalidate(alertasProvider);
  }
}

class _Fonte extends StatelessWidget {
  const _Fonte(this.nome, this.texto);

  final String nome;
  final String texto;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(nome, style: t.bodyMedium?.copyWith(fontWeight: FontWeight.w700)),
          Text(texto, style: t.bodySmall),
        ],
      ),
    );
  }
}
