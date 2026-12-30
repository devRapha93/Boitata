"""Qualidade do ar por cidade juntando sensor e modelo.

Onde há sensor, a hora atual é a medição e a média de 24 h usa as horas medidas. O CAMS
preenche o que falta e faz a previsão, corrigido pela razão medido/modelo das últimas
12 horas. Cidades sem sensor perto de uma cidade com sensor recebem a mesma correção,
mais fraca quanto mais longe (até `raio_km`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.clima import qualidade_ar as qa
from app.clima.fumaca import Cidade
from app.fusion.regras import distancia_m
from app.sensores.servico import MedicaoCidade


@dataclass
class Ajuste:
    fator: float
    horas_comparadas: int
    referencia: str  # cidade do sensor que deu o fator
    distancia_km: float  # 0 quando o sensor é da própria cidade


@dataclass
class ArCidade:
    cidade: Cidade
    serie: qa.Serie
    previsoes: list[qa.Previsao]
    medicao: MedicaoCidade | None
    ajuste: Ajuste | None


def combinar_cidades(
    cidades: list[Cidade],
    series: list[qa.Serie],
    medicoes: dict[str, MedicaoCidade],
    agora: datetime,
    raio_km: float = 80.0,
) -> list[ArCidade]:
    # 1. Fator de cada cidade com sensor
    proprios: dict[str, Ajuste] = {}
    for c, s in zip(cidades, series, strict=True):
        m = medicoes.get(c.nome)
        if m and (f := qa.fator_medido(s, m.horas, agora)):
            proprios[c.nome] = Ajuste(f[0], f[1], c.nome, 0.0)

    saida = []
    for c, s in zip(cidades, series, strict=True):
        m = medicoes.get(c.nome)
        ajuste = proprios.get(c.nome)
        if ajuste is None and raio_km > 0:
            # 2. Vizinha com sensor: fator enfraquecido pela distância
            melhor: tuple[float, Ajuste] | None = None
            for outra in cidades:
                a = proprios.get(outra.nome)
                if a is None or outra.nome == c.nome:
                    continue
                d = distancia_m(c.lat, c.lon, outra.lat, outra.lon) / 1000
                if d < raio_km and (melhor is None or d < melhor[0]):
                    melhor = (d, a)
            if melhor is not None:
                d, a = melhor
                peso = 1 - d / raio_km
                ajuste = Ajuste(
                    round(1 + (a.fator - 1) * peso, 2),
                    a.horas_comparadas,
                    a.referencia,
                    round(d, 1),
                )
        fator = ajuste.fator if ajuste else 1.0
        atual = (
            (m.hora_atual, m.pm25_hora) if m and m.hora_atual and m.pm25_hora is not None else None
        )
        combinada, medidas = qa.combinar(s, agora, m.horas if m else None, fator, atual)
        previsoes = qa.prever(
            combinada, agora, medidas=medidas, ajustado=ajuste is not None and fator != 1.0
        )
        saida.append(ArCidade(c, combinada, previsoes, m, ajuste))
    return saida
