import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../app/tema.dart';
import '../../componentes/componentes.dart';
import '../../core/api.dart';
import '../../core/formatos.dart';
import '../../core/geo.dart';
import '../../dados/push.dart';
import '../../dominio/modelos.dart';
import '../../estado/provedores.dart';
import '../fogo/tela_fogo.dart' show BotaoSobre;

class TelaAlertas extends ConsumerStatefulWidget {
  const TelaAlertas({super.key});

  @override
  ConsumerState<TelaAlertas> createState() => _TelaAlertasState();
}

class _TelaAlertasState extends ConsumerState<TelaAlertas> {
  Preferencias? _prefs; // o formulário; null até o estado do servidor chegar
  final _codigo = TextEditingController();
  bool _ocupado = false;

  @override
  void dispose() {
    _codigo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final estado = ref.watch(alertasProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Alertas'), actions: const [BotaoSobre()]),
      body: estado.when(
        loading: () => const Carregando(altura: 240),
        error: (e, _) => EstadoErro(e, aoTentar: () => ref.invalidate(alertasProvider)),
        data: (s) {
          _prefs ??= s.inscricao.preferencias ?? _padraoComFavorita();
          return ListView(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 32),
            children: [
              _CartaoEstado(s),
              if (s.pushNoApp && s.config.appDisponivel && s.permissao != PermissaoPush.negada) ...[
                ..._formulario(context, s),
                const SizedBox(height: 24),
                ..._acoes(s),
              ],
              const SizedBox(height: 24),
              Text(
                'O Boitatá guarda só o código de notificação deste celular e as suas escolhas. '
                'Nenhum nome, telefone ou localização vai para o servidor.',
                style: Theme.of(context).textTheme.labelSmall,
              ),
            ],
          );
        },
      ),
    );
  }

  Preferencias _padraoComFavorita() =>
      Preferencias.padrao().copyWith(cidades: {ref.read(cidadeFavoritaProvider)});

  List<Widget> _formulario(BuildContext context, EstadoAlertas s) {
    final p = _prefs!;
    final t = Theme.of(context).textTheme;
    final cidades = s.config.cidades.isEmpty ? p.cidades.toList() : s.config.cidades;
    return [
      const TituloSecao('O que receber'),
      for (final tipo in TipoAlerta.values)
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          value: p.tipos.contains(tipo),
          title: Text(tipo.titulo),
          subtitle: Text(tipo.detalhe),
          onChanged: (v) => setState(() {
            final tipos = {...p.tipos};
            v == true ? tipos.add(tipo) : tipos.remove(tipo);
            _prefs = p.copyWith(tipos: tipos);
          }),
        ),
      const TituloSecao('Cidades'),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          for (final c in cidades)
            FilterChip(
              label: Text(c),
              selected: p.cidades.contains(c),
              onSelected: (v) => setState(() {
                final sel = {...p.cidades};
                v ? sel.add(c) : sel.remove(c);
                _prefs = p.copyWith(cidades: sel);
              }),
            ),
        ],
      ),
      const SizedBox(height: 8),
      Align(
        alignment: Alignment.centerLeft,
        child: TextButton.icon(
          onPressed: _ocupado ? null : _usarLocalizacao,
          icon: const Icon(Icons.my_location),
          label: const Text('Usar a cidade mais perto de mim'),
        ),
      ),
      Text(
        'Vale para fumaça e qualidade do ar. Fogo na FLONA chega para todas.',
        style: t.labelSmall,
      ),
      const TituloSecao('Horário de silêncio'),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        value: p.silencio,
        title: const Text('Não avisar das 22h às 6h'),
        subtitle: const Text('Os avisos da noite chegam às 6h, se ainda valerem.'),
        onChanged: (v) => setState(() => _prefs = p.copyWith(silencio: v)),
      ),
      if (s.config.equipe)
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          shape: const Border(),
          collapsedShape: const Border(),
          title: Text(s.inscricao.equipe ? 'Equipe: ativo neste celular' : 'Tenho código de equipe'),
          subtitle: const Text('Brigada, ICMBio e Saúde recebem também os focos preliminares.'),
          children: [
            TextField(
              controller: _codigo,
              autocorrect: false,
              decoration: const InputDecoration(labelText: 'Código dado pela coordenação'),
            ),
            const SizedBox(height: 8),
          ],
        ),
    ];
  }

  List<Widget> _acoes(EstadoAlertas s) {
    final semTipo = _prefs!.tipos.isEmpty;
    return [
      FilledButton.icon(
        onPressed: _ocupado || semTipo
            ? null
            : () => _executar(
                s.ativo
                    ? () => ref
                          .read(alertasProvider.notifier)
                          .salvar(_prefs!, codigoEquipe: _codigo.text.trim())
                    : () => ref
                          .read(alertasProvider.notifier)
                          .ativar(_prefs!, codigoEquipe: _codigo.text.trim()),
                s.ativo ? 'Mudanças salvas.' : 'Pronto: os alertas vão chegar neste celular.',
              ),
        icon: Icon(s.ativo ? Icons.save_outlined : Icons.notifications_active_outlined),
        label: Text(s.ativo ? 'Salvar mudanças' : 'Ativar alertas neste celular'),
      ),
      if (semTipo)
        const Padding(
          padding: EdgeInsets.only(top: 6),
          child: Text('Marque pelo menos um tipo de alerta.', style: TextStyle(color: Cores.erro)),
        ),
      if (s.ativo) ...[
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: OutlinedButton(
                onPressed: _ocupado
                    ? null
                    : () => _executar(
                        () => ref.read(alertasProvider.notifier).testar(),
                        'Teste enviado. Deve chegar em alguns segundos.',
                      ),
                child: const Text('Enviar um teste'),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: OutlinedButton(
                style: OutlinedButton.styleFrom(
                  foregroundColor: Cores.erro,
                  side: BorderSide(color: Cores.brasa.withValues(alpha: 0.5)),
                ),
                onPressed: _ocupado ? null : _confirmarDesativar,
                child: const Text('Desativar'),
              ),
            ),
          ],
        ),
      ],
    ];
  }

  Future<void> _executar(Future<void> Function() acao, String sucesso) async {
    setState(() => _ocupado = true);
    final mensageiro = ScaffoldMessenger.of(context);
    try {
      await acao();
      mensageiro.showSnackBar(SnackBar(content: Text(sucesso)));
    } on FalhaAlertas catch (e) {
      mensageiro.showSnackBar(SnackBar(content: Text(e.mensagem)));
    } on ErroApi catch (e) {
      mensageiro.showSnackBar(SnackBar(content: Text(e.mensagem)));
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }

  Future<void> _confirmarDesativar() async {
    final sim = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Desativar os alertas?'),
        content: const Text('Este celular deixa de receber avisos de fogo e de fumaça.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Manter')),
          TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Desativar')),
        ],
      ),
    );
    if (sim == true) {
      await _executar(
        () => ref.read(alertasProvider.notifier).desativar(),
        'Alertas desativados neste celular.',
      );
    }
  }

  /// Usa o GPS só aqui no aparelho, para escolher a cidade; a posição não sai do celular.
  Future<void> _usarLocalizacao() async {
    final mensageiro = ScaffoldMessenger.of(context);
    void avisar(String t) => mensageiro.showSnackBar(SnackBar(content: Text(t)));
    setState(() => _ocupado = true);
    try {
      if (!await Geolocator.isLocationServiceEnabled()) {
        avisar('A localização do celular está desligada.');
        return;
      }
      var permissao = await Geolocator.checkPermission();
      if (permissao == LocationPermission.denied) {
        permissao = await Geolocator.requestPermission();
      }
      if (permissao == LocationPermission.denied ||
          permissao == LocationPermission.deniedForever) {
        avisar('Sem permissão de localização. Escolha a cidade na lista.');
        return;
      }
      final pos = await Geolocator.getCurrentPosition(
        locationSettings: const LocationSettings(
          accuracy: LocationAccuracy.low,
          timeLimit: Duration(seconds: 20),
        ),
      );
      final cidades = (await ref.read(cidadesProvider.future)).valor.cidades;
      final perto = maisProximo(
        pos.latitude,
        pos.longitude,
        cidades,
        (c) => (lat: c.lat, lon: c.lon),
      );
      if (perto == null) {
        avisar('Nenhuma cidade carregada no servidor ainda.');
        return;
      }
      final nome = perto.item.nome;
      setState(() => _prefs = _prefs!.copyWith(cidades: {..._prefs!.cidades, nome}));
      await ref.read(cidadeFavoritaProvider.notifier).definir(nome);
      avisar('Mais perto de você: $nome (${Formatos.km(perto.km)}).');
    } on Exception {
      avisar('Não foi possível obter a localização agora.');
    } finally {
      if (mounted) setState(() => _ocupado = false);
    }
  }
}

class _CartaoEstado extends ConsumerWidget {
  const _CartaoEstado(this.s);

  final EstadoAlertas s;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final t = Theme.of(context).textTheme;
    final (cor, titulo, texto) = switch (s) {
      EstadoAlertas(pushNoApp: false) => (
        Cores.rio600,
        'Alertas no app chegam em breve',
        'Esta versão do app ainda não recebe notificações. Enquanto isso, receba pelo '
            'Telegram ou por e-mail, no site do Boitatá.',
      ),
      EstadoAlertas(config: ConfigAlertas(appDisponivel: false)) => (
        Cores.rio600,
        'O servidor ainda não envia alertas para o app',
        'Falta configurar o Firebase no servidor do Boitatá. Enquanto isso, receba pelo '
            'Telegram ou por e-mail, no site.',
      ),
      EstadoAlertas(permissao: PermissaoPush.negada) => (
        Cores.brasa,
        'Notificações bloqueadas',
        'Libere as notificações do Boitatá nas configurações do celular e volte aqui.',
      ),
      EstadoAlertas(ativo: true) => (
        Cores.agua,
        'Ativo neste celular',
        s.inscricao.equipe
            ? 'Como equipe: recebe também os focos preliminares, com os botões de resposta.'
            : 'Os alertas chegam mesmo com o app fechado.',
      ),
      _ => (
        Cores.rio600,
        'Inativo neste celular',
        'Escolha o que receber e toque em Ativar. O celular vai pedir permissão para mostrar '
            'notificações.',
      ),
    };
    final verSite = !s.pushNoApp || !s.config.appDisponivel;
    return CartaoFaixa(
      cor: cor,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(titulo, style: t.titleMedium),
          const SizedBox(height: 4),
          Text(texto, style: t.bodySmall),
          if (s.permissao == PermissaoPush.negada)
            TextButton(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              onPressed: Geolocator.openAppSettings,
              child: const Text('Abrir configurações do celular'),
            ),
          if (verSite)
            TextButton(
              style: TextButton.styleFrom(padding: EdgeInsets.zero),
              onPressed: () => launchUrl(
                Uri.parse(ref.read(servidorProvider)),
                mode: LaunchMode.externalApplication,
              ),
              child: const Text('Abrir o site do Boitatá'),
            ),
        ],
      ),
    );
  }
}
