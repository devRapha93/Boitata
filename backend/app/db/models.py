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


# --- Notificações -------------------------------------------------------------------------


class Contato(Base):
    """Telegram ou e-mail de quem pediu alertas. Apagado ao cancelar."""

    __tablename__ = "contatos"
    __table_args__ = (
        Index(
            "uq_contatos_canal_destino",
            "canal",
            "destino",
            unique=True,
            postgresql_where=text("destino IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    canal: Mapped[str] = mapped_column(String(10))  # telegram, email
    destino: Mapped[str | None] = mapped_column(String(320))  # e-mail ou chat do Telegram
    nome: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(12), default="pendente", index=True)
    equipe: Mapped[bool] = mapped_column(Boolean, default=False)
    preferencias: Mapped[dict] = mapped_column(JSONB)
    consentimento_em: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    versao_consentimento: Mapped[str] = mapped_column(String(20))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    confirmado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InscricaoPush(Base):
    """Navegador inscrito para notificações (Web Push)."""

    __tablename__ = "inscricoes_push"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    preferencias: Mapped[dict] = mapped_column(JSONB)
    equipe: Mapped[bool] = mapped_column(Boolean, default=False)
    user_agent: Mapped[str | None] = mapped_column(String(200))
    falhas_seguidas: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ultimo_envio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Dispositivo(Base):
    """Celular com o app do Boitatá, inscrito no Firebase Cloud Messaging."""

    __tablename__ = "dispositivos"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    token: Mapped[str] = mapped_column(Text, unique=True)
    plataforma: Mapped[str] = mapped_column(String(10))  # android, ios
    preferencias: Mapped[dict] = mapped_column(JSONB)
    equipe: Mapped[bool] = mapped_column(Boolean, default=False)
    versao_app: Mapped[str | None] = mapped_column(String(20))
    falhas_seguidas: Mapped[int] = mapped_column(Integer, default=0)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    visto_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ultimo_envio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Alerta(Base):
    """Cada alerta gerado, uma vez só (chave_dedupe)."""

    __tablename__ = "alertas"
    __table_args__ = (
        Index(
            "ix_alertas_a_processar",
            "criado_em",
            postgresql_where=text("processado_em IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(24), index=True)
    chave_dedupe: Mapped[str] = mapped_column(String(160), unique=True)
    evento_id: Mapped[int | None] = mapped_column(
        ForeignKey("eventos.id", ondelete="SET NULL"), index=True
    )
    cidade: Mapped[str | None] = mapped_column(String(80))
    prioridade: Mapped[str] = mapped_column(String(8), default="normal")  # alta, normal
    titulo: Mapped[str] = mapped_column(String(200))
    corpo: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(String(300))
    relacionado_id: Mapped[int | None] = mapped_column(
        ForeignKey("alertas.id", ondelete="SET NULL")
    )
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    valido_ate: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    processado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Envio(Base):
    """Uma entrega de um alerta a um destinatário."""

    __tablename__ = "envios"
    __table_args__ = (
        Index("uq_envios_contato", "alerta_id", "contato_id", unique=True),
        Index("uq_envios_inscricao", "alerta_id", "inscricao_id", unique=True),
        Index("uq_envios_dispositivo", "alerta_id", "dispositivo_id", unique=True),
        Index("uq_envios_admin", "alerta_id", unique=True, postgresql_where=text("admin")),
        Index(
            "ix_envios_pendentes",
            "enviar_apos",
            postgresql_where=text("status = 'pendente'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    alerta_id: Mapped[int] = mapped_column(ForeignKey("alertas.id", ondelete="CASCADE"))
    contato_id: Mapped[int | None] = mapped_column(
        ForeignKey("contatos.id", ondelete="CASCADE"), index=True
    )
    inscricao_id: Mapped[int | None] = mapped_column(
        ForeignKey("inscricoes_push.id", ondelete="CASCADE"), index=True
    )
    dispositivo_id: Mapped[int | None] = mapped_column(
        ForeignKey("dispositivos.id", ondelete="CASCADE"), index=True
    )
    admin: Mapped[bool] = mapped_column(Boolean, default=False)
    canal: Mapped[str] = mapped_column(String(10))  # push, fcm, telegram, email
    status: Mapped[str] = mapped_column(String(12), default="pendente")
    # pendente, enviado, falhou, suprimido, expirado
    enviar_apos: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    tentativas: Mapped[int] = mapped_column(Integer, default=0)
    erro: Mapped[str | None] = mapped_column(Text)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Sensores de qualidade do ar ----------------------------------------------------------


class Sensor(Base):
    """Sensor de PM2.5 em solo (por enquanto PurpleAir), ligado à cidade mais próxima."""

    __tablename__ = "sensores"
    __table_args__ = (Index("uq_sensores_fonte_id", "fonte", "id_externo", unique=True),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    fonte: Mapped[str] = mapped_column(String(20))  # purpleair
    id_externo: Mapped[str] = mapped_column(String(40))
    nome: Mapped[str] = mapped_column(String(120))
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    cidade: Mapped[str | None] = mapped_column(String(80), index=True)
    dist_cidade_km: Mapped[float | None] = mapped_column(Float)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True)
    visto_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MedicaoAr(Base):
    """Uma leitura de um sensor, já corrigida e com o resultado do controle de qualidade."""

    __tablename__ = "medicoes_ar"
    __table_args__ = (Index("uq_medicoes_sensor_momento", "sensor_id", "momento", unique=True),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensores.id", ondelete="CASCADE"))
    momento: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    pm25: Mapped[float | None] = mapped_column(Float)  # corrigido; null se reprovado
    canal_a: Mapped[float | None] = mapped_column(Float)
    canal_b: Mapped[float | None] = mapped_column(Float)
    umidade: Mapped[float | None] = mapped_column(Float)
    motivo_rejeicao: Mapped[str | None] = mapped_column(String(120))
