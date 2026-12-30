import 'modelos.dart';

/// Resumo do que fazer em cada faixa do IQAr. Não substitui as recomendações oficiais
/// do Ministério da Saúde, que o app sempre oferece no link ao lado.
String recomendacao(CategoriaAr c) => switch (c) {
  CategoriaAr.boa => 'Ar bom. Atividades ao ar livre liberadas.',
  CategoriaAr.moderada =>
    'Crianças, idosos e pessoas com asma, bronquite ou doença do coração podem sentir '
        'tosse ou cansaço. Se sentir, reduza o esforço ao ar livre.',
  CategoriaAr.ruim =>
    'Qualquer pessoa pode ter tosse, ardência nos olhos e na garganta. Crianças, idosos '
        'e quem tem doença respiratória ou do coração devem evitar esforço ao ar livre.',
  CategoriaAr.muitoRuim =>
    'Evite atividades ao ar livre. Crianças, idosos, gestantes e pessoas com doença '
        'respiratória ou do coração devem ficar em casa, com portas e janelas fechadas.',
  CategoriaAr.pessima =>
    'Risco sério à saúde de todos. Fique em casa, com portas e janelas fechadas. '
        'Procure atendimento se tiver falta de ar, chiado ou dor no peito.',
};
