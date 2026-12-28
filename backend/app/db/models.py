"""Modelos do banco. Geometrias em SRID 4326 (WGS84)."""

from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Area(Base):
    """Polígonos de referência: FLONA, zona de amortecimento, comunidades, estradas."""

    __tablename__ = "areas"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(32), index=True)
    nome: Mapped[str] = mapped_column(String(200))
    geom = mapped_column(Geometry(srid=4326, spatial_index=True), nullable=False)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Evento(Base):
    """Fogo que o sistema acredita existir, formado por detecções agrupadas (fase 2)."""

    __tablename__ = "eventos"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="preliminar", index=True)
    confianca: Mapped[int] = mapped_column(Integer, default=0)
    primeira_deteccao: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ultima_deteccao: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    geom_centro = mapped_column(Geometry("POINT", srid=4326, spatial_index=True))
    geom_envelope = mapped_column(Geometry("POLYGON", srid=4326, spatial_index=False))
    dentro_flona: Mapped[bool] = mapped_column(Boolean, default=False)
    dist_comunidade_m: Mapped[float | None] = mapped_column(Float)
    zona: Mapped[str | None] = mapped_column(String(16), index=True)  # flona, buffer, fora
    municipio: Mapped[str | None] = mapped_column(String(80), index=True)
    cidade_proxima: Mapped[str | None] = mapped_column(String(80))
    dist_cidade_m: Mapped[float | None] = mapped_column(Float)
    n_deteccoes: Mapped[int] = mapped_column(Integer, default=0)
    fontes: Mapped[list | None] = mapped_column(JSONB)
    atualizado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Deteccao(Base):
    """Foco bruto, exatamente como cada fonte informou."""

    __tablename__ = "deteccoes"
    __table_args__ = (
        Index(
            "ix_deteccoes_pendentes",
            "observado_em",
            postgresql_where=text("evento_id IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    fonte: Mapped[str] = mapped_column(String(32), index=True)
    observado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    recebido_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    geom = mapped_column(Geometry("POINT", srid=4326, spatial_index=True), nullable=False)
    pixel_m: Mapped[float | None] = mapped_column(Float)
    frp_mw: Mapped[float | None] = mapped_column(Float)
    confianca_fonte: Mapped[str | None] = mapped_column(String(32))
    extra: Mapped[dict | None] = mapped_column(JSONB)
    hash_origem: Mapped[str] = mapped_column(String(64), unique=True)
    evento_id: Mapped[int | None] = mapped_column(ForeignKey("eventos.id"), index=True)


class ExecucaoColeta(Base):
    """Log de cada rodada de cada coletor: base do painel de saúde das fontes."""

    __tablename__ = "execucoes_coleta"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    fonte: Mapped[str] = mapped_column(String(32), index=True)
    inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    itens_recebidos: Mapped[int] = mapped_column(Integer, default=0)
    itens_novos: Mapped[int] = mapped_column(Integer, default=0)
    sucesso: Mapped[bool] = mapped_column(Boolean, default=False)
    erro: Mapped[str | None] = mapped_column(Text)
    cobertura_nuvem_pct: Mapped[float | None] = mapped_column(Float)
