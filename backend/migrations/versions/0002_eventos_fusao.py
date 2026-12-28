"""Campos dos eventos usados pela fusão: zona, número de detecções, fontes.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("eventos", sa.Column("zona", sa.String(16)))
    op.add_column(
        "eventos", sa.Column("n_deteccoes", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("eventos", sa.Column("fontes", postgresql.JSONB()))
    op.add_column(
        "eventos",
        sa.Column(
            "atualizado_em",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index("ix_eventos_zona", "eventos", ["zona"])
    # Acelera a busca das detecções que ainda não passaram pela fusão.
    op.create_index(
        "ix_deteccoes_pendentes",
        "deteccoes",
        ["observado_em"],
        postgresql_where=sa.text("evento_id IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_deteccoes_pendentes", table_name="deteccoes")
    op.drop_index("ix_eventos_zona", table_name="eventos")
    op.drop_column("eventos", "atualizado_em")
    op.drop_column("eventos", "fontes")
    op.drop_column("eventos", "n_deteccoes")
    op.drop_column("eventos", "zona")
