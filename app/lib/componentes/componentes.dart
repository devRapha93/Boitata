import 'package:flutter/material.dart';

import '../app/tema.dart';
import '../core/api.dart';
import '../core/cache.dart';
import '../core/formatos.dart';
import '../dominio/modelos.dart';
import '../dominio/situacao.dart';

/// Título de seção com um complemento à direita (contagem, hora).
class TituloSecao extends StatelessWidget {
  const TituloSecao(this.texto, {super.key, this.complemento});

  final String texto;
  final String? complemento;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 24, 16, 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.baseline,
        textBaseline: TextBaseline.alphabetic,
        children: [
          Expanded(
            child: Semantics(header: true, child: Text(texto, style: t.titleMedium)),
          ),
          if (complemento != null) Text(complemento!, style: t.labelSmall),
        ],
      ),
    );
  }
}

/// Cartão com uma faixa colorida à esquerda, que diz a gravidade sem depender só da cor.
class CartaoFaixa extends StatelessWidget {
  const CartaoFaixa({required this.cor, required this.child, super.key, this.onTap});

  final Color cor;
  final Widget child;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => Card(
    clipBehavior: Clip.antiAlias,
    child: InkWell(
      onTap: onTap,
      child: Container(
        decoration: BoxDecoration(
          border: Border(left: BorderSide(color: cor, width: 4)),
        ),
        padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
        child: child,
      ),
    ),
  );
}

/// O topo das telas: a situação agora e, se houver, a fumaça a caminho.
class CartaoSituacao extends StatelessWidget {
  const CartaoSituacao(this.situacao, {super.key, this.compacto = false});

  final Situacao situacao;
  final bool compacto;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context).textTheme;
    final cor = Cores.gravidade(situacao.gravidade);
    return Semantics(
      liveRegion: true,
      child: CartaoFaixa(
        cor: cor,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(situacao.titulo, style: compacto ? t.titleMedium : t.headlineSmall),
            const SizedBox(height: 4),
            Text(situacao.detalhe, style: t.bodySmall),
            if (situacao.fumaca != null) ...[
              const SizedBox(height: 10),
              Row(
                children: [
                  const Icon(Icons.air, size: 18, color: Cores.ambar),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      situacao.fumaca!,
                      style: t.bodyMedium?.copyWith(fontWeight: FontWeight.w700),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// Ponto colorido + rótulo do status do foco.
class RotuloStatus extends StatelessWidget {
  const RotuloStatus(this.status, {super.key});

  final StatusEvento status;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 10,
        height: 10,
        decoration: BoxDecoration(color: Cores.status(status), shape: BoxShape.circle),
      ),
      const SizedBox(width: 6),
      Flexible(
        child: Text(status.rotulo, style: const TextStyle(fontWeight: FontWeight.w700)),
      ),
    ],
  );
}

/// Selo do IQAr: número grande e categoria, na cor oficial.
class SeloIqar extends StatelessWidget {
  const SeloIqar(this.iqar, {super.key, this.grande = false});

  final Iqar? iqar;
  final bool grande;

  @override
  Widget build(BuildContext context) {
    final i = iqar;
    final fundo = i == null ? Cores.rio700 : Cores.iqar(i.categoria);
    final frente = i == null ? Cores.texto2 : Cores.sobreIqar(i.categoria);
    return Semantics(
      label: i == null ? 'Sem previsão' : 'IQAr ${i.indice}, ${i.categoria.nome}',
      excludeSemantics: true,
      child: Container(
        padding: EdgeInsets.symmetric(horizontal: grande ? 16 : 8, vertical: grande ? 12 : 6),
        decoration: BoxDecoration(color: fundo, borderRadius: BorderRadius.circular(4)),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              i == null ? '–' : '${i.indice}',
              style: TextStyle(
                color: frente,
                fontWeight: FontWeight.w700,
                fontSize: grande ? 40 : 18,
                height: 1,
              ),
            ),
            if (grande) ...[
              const SizedBox(height: 4),
              Text(
                i?.categoria.nome ?? 'Sem dado',
                style: TextStyle(color: frente, fontWeight: FontWeight.w700),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

/// "Atualizado há 3 min" ou, sem conexão, "Sem conexão: dados de 14:05".
class LinhaAtualizacao extends StatelessWidget {
  const LinhaAtualizacao(this.dados, {super.key});

  final Dados<Object?>? dados;

  @override
  Widget build(BuildContext context) {
    final d = dados;
    if (d == null) return const SizedBox.shrink();
    final t = Theme.of(context).textTheme.labelSmall;
    if (d.doCache) {
      return Row(
        children: [
          const Icon(Icons.cloud_off, size: 14, color: Cores.ambar),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              'Sem conexão: mostrando dados de ${Formatos.horario(d.atualizadoEm)}',
              style: t?.copyWith(color: Cores.ambar),
            ),
          ),
        ],
      );
    }
    return Text('Atualizado ${Formatos.relativo(d.atualizadoEm)}', style: t);
  }
}

/// Erro com o que fazer, e um botão para tentar de novo.
class EstadoErro extends StatelessWidget {
  const EstadoErro(this.erro, {required this.aoTentar, super.key});

  final Object erro;
  final VoidCallback aoTentar;

  @override
  Widget build(BuildContext context) {
    final semConexao = erro is ErroApi && (erro as ErroApi).semConexao;
    final t = Theme.of(context).textTheme;
    return Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(semConexao ? Icons.wifi_off : Icons.error_outline, size: 36, color: Cores.texto2),
          const SizedBox(height: 12),
          Text(
            erro is ErroApi ? erro.toString() : 'Algo deu errado ao carregar os dados.',
            textAlign: TextAlign.center,
            style: t.titleMedium,
          ),
          if (semConexao) ...[
            const SizedBox(height: 6),
            Text(
              'Confira a internet do celular. Se estiver testando no PC, confira o endereço '
              'do servidor na tela Sobre.',
              textAlign: TextAlign.center,
              style: t.bodySmall,
            ),
          ],
          const SizedBox(height: 16),
          OutlinedButton.icon(
            onPressed: aoTentar,
            icon: const Icon(Icons.refresh),
            label: const Text('Tentar de novo'),
          ),
        ],
      ),
    );
  }
}

/// Lista vazia com uma frase que explica o porquê.
class EstadoVazio extends StatelessWidget {
  const EstadoVazio(this.texto, {super.key, this.icone = Icons.check_circle_outline});

  final String texto;
  final IconData icone;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
    child: Row(
      children: [
        Icon(icone, color: Cores.texto3, size: 20),
        const SizedBox(width: 10),
        Expanded(child: Text(texto, style: Theme.of(context).textTheme.bodySmall)),
      ],
    ),
  );
}

/// Bloco que ocupa o lugar do conteúdo enquanto carrega.
class Carregando extends StatelessWidget {
  const Carregando({super.key, this.altura = 120});

  final double altura;

  @override
  Widget build(BuildContext context) => SizedBox(
    height: altura,
    child: const Center(child: CircularProgressIndicator(strokeWidth: 2.5)),
  );
}
