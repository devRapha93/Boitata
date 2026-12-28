"""Estrutura inicial: areas, eventos, deteccoes, execucoes_coleta.

Revision ID: 0001
Revises:
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "areas",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tipo", sa.String(32), nullable=False),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("geom", geoalchemy2.Geometry(srid=4326, spatial_index=False), nullable=False),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_areas_tipo", "areas", ["tipo"])
    op.create_index("idx_areas_geom", "areas", ["geom"], postgresql_using="gist")

    op.create_table(
        "eventos",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("status", sa.String(20), nullable=False, server_default="preliminar"),
        sa.Column("confianca", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("primeira_deteccao", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ultima_deteccao", sa.DateTime(timezone=True), nullable=False),
        sa.Column("geom_centro", geoalchemy2.Geometry("POINT", srid=4326, spatial_index=False)),
        sa.Column("geom_envelope", geoalchemy2.Geometry("POLYGON", srid=4326, spatial_index=False)),
        sa.Column("dentro_flona", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("dist_comunidade_m", sa.Float()),
    )
    op.create_index("ix_eventos_status", "eventos", ["status"])
    op.create_index("ix_eventos_ultima_deteccao", "eventos", ["ultima_deteccao"])
    op.create_index("idx_eventos_geom_centro", "eventos", ["geom_centro"], postgresql_using="gist")

    op.create_table(
        "deteccoes",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("fonte", sa.String(32), nullable=False),
        sa.Column("observado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "recebido_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "geom", geoalchemy2.Geometry("POINT", srid=4326, spatial_index=False), nullable=False
        ),
        sa.Column("pixel_m", sa.Float()),
        sa.Column("frp_mw", sa.Float()),
        sa.Column("confianca_fonte", sa.String(32)),
        sa.Column("extra", postgresql.JSONB()),
        sa.Column("hash_origem", sa.String(64), nullable=False, unique=True),
        sa.Column("evento_id", sa.BigInteger(), sa.ForeignKey("eventos.id")),
    )
    op.create_index("ix_deteccoes_fonte", "deteccoes", ["fonte"])
    op.create_index("ix_deteccoes_observado_em", "deteccoes", ["observado_em"])
    op.create_index("ix_deteccoes_evento_id", "deteccoes", ["evento_id"])
    op.create_index("idx_deteccoes_geom", "deteccoes", ["geom"], postgresql_using="gist")

    op.create_table(
        "execucoes_coleta",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("fonte", sa.String(32), nullable=False),
        sa.Column("inicio", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fim", sa.DateTime(timezone=True)),
        sa.Column("itens_recebidos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("itens_novos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sucesso", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("erro", sa.Text()),
        sa.Column("cobertura_nuvem_pct", sa.Float()),
    )
    op.create_index("ix_execucoes_coleta_fonte", "execucoes_coleta", ["fonte"])
    op.create_index("ix_execucoes_coleta_inicio", "execucoes_coleta", ["inicio"])


def downgrade() -> None:
    op.drop_table("execucoes_coleta")
    op.drop_table("deteccoes")
    op.drop_table("eventos")
    op.drop_table("areas")
