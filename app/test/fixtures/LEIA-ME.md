# Exemplos de resposta da API

Gerados chamando a API real do Boitatá (FastAPI + PostGIS) com dados semeados: um foco
confirmado dentro da FLONA, um preliminar na zona de amortecimento, um confirmado fora,
um inativo, vento de sul levando fumaça para Santarém e PM2.5 variado por cidade.

`qualidade_ar.json` e `sensores.json` também cobrem os sensores: Santarém com um sensor
PurpleAir medindo 96 µg/m³ agora (hora atual "medicao", resto "modelo_ajustado"), Belterra
ajustada pelo sensor vizinho e Monte Alegre só com o modelo. Um segundo sensor, longe das
sedes e sem leitura recente, aparece só no mapa.

Se o formato de alguma rota mudar no servidor, gere de novo em vez de editar à mão, para
os testes do app continuarem garantindo o contrato.
