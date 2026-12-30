"""Celulares com o app (Firebase Cloud Messaging).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "dispositivos",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("token", sa.Text, nullable=False, unique=True),
        sa.Column("plataforma", sa.String(10), nullable=False),
        sa.Column("preferencias", JSONB, nullable=False),
        sa.Column("equipe", sa.Boolean, nullable=False),
        sa.Column("versao_app", sa.String(20)),
        sa.Column("falhas_seguidas", sa.Integer, nullable=False),
        sa.Column("criado_em", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("visto_em", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("ultimo_envio", TZ),
    )
    op.add_column(
        "envios",
        sa.Column(
            "dispositivo_id",
            sa.BigInteger,
            sa.ForeignKey("dispositivos.id", ondelete="CASCADE"),
        ),
    )
    op.create_index("ix_envios_dispositivo_id", "envios", ["dispositivo_id"])
    op.create_index("uq_envios_dispositivo", "envios", ["alerta_id", "dispositivo_id"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_envios_dispositivo", table_name="envios")
    op.drop_index("ix_envios_dispositivo_id", table_name="envios")
    op.drop_column("envios", "dispositivo_id")
    op.drop_table("dispositivos")
