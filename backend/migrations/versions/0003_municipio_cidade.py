"""Município do evento e cidade mais próxima, para a região do Baixo Amazonas.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("eventos", sa.Column("municipio", sa.String(80)))
    op.add_column("eventos", sa.Column("cidade_proxima", sa.String(80)))
    op.add_column("eventos", sa.Column("dist_cidade_m", sa.Float()))
    op.create_index("ix_eventos_municipio", "eventos", ["municipio"])


def downgrade() -> None:
    op.drop_index("ix_eventos_municipio", table_name="eventos")
    op.drop_column("eventos", "dist_cidade_m")
    op.drop_column("eventos", "cidade_proxima")
    op.drop_column("eventos", "municipio")
