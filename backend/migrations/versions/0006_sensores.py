"""Sensores de PM2.5 em solo e as medições deles.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "sensores",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("fonte", sa.String(20), nullable=False),
        sa.Column("id_externo", sa.String(40), nullable=False),
        sa.Column("nome", sa.String(120), nullable=False),
        sa.Column("lat", sa.Float, nullable=False),
        sa.Column("lon", sa.Float, nullable=False),
        sa.Column("cidade", sa.String(80)),
        sa.Column("dist_cidade_km", sa.Float),
        sa.Column("ativo", sa.Boolean, nullable=False),
        sa.Column("visto_em", TZ),
        sa.Column("criado_em", TZ, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("uq_sensores_fonte_id", "sensores", ["fonte", "id_externo"], unique=True)
    op.create_index("ix_sensores_cidade", "sensores", ["cidade"])
    op.create_table(
        "medicoes_ar",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "sensor_id",
            sa.BigInteger,
            sa.ForeignKey("sensores.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("momento", TZ, nullable=False),
        sa.Column("pm25", sa.Float),
        sa.Column("canal_a", sa.Float),
        sa.Column("canal_b", sa.Float),
        sa.Column("umidade", sa.Float),
        sa.Column("motivo_rejeicao", sa.String(120)),
    )
    op.create_index("ix_medicoes_ar_momento", "medicoes_ar", ["momento"])
    op.create_index(
        "uq_medicoes_sensor_momento", "medicoes_ar", ["sensor_id", "momento"], unique=True
    )


def downgrade() -> None:
    op.drop_table("medicoes_ar")
    op.drop_table("sensores")
