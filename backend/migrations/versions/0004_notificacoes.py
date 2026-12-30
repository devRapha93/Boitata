"""Notificações: contatos, navegadores inscritos, alertas e envios.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "contatos",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("canal", sa.String(10), nullable=False),
        sa.Column("destino", sa.String(320)),
        sa.Column("nome", sa.String(80)),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("equipe", sa.Boolean, nullable=False),
        sa.Column("preferencias", JSONB, nullable=False),
        sa.Column("consentimento_em", TZ, nullable=False),
        sa.Column("versao_consentimento", sa.String(20), nullable=False),
        sa.Column("criado_em", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("confirmado_em", TZ),
    )
    op.create_index("ix_contatos_status", "contatos", ["status"])
    op.create_index(
        "uq_contatos_canal_destino",
        "contatos",
        ["canal", "destino"],
        unique=True,
        postgresql_where=sa.text("destino IS NOT NULL"),
    )

    op.create_table(
        "inscricoes_push",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("endpoint", sa.Text, nullable=False, unique=True),
        sa.Column("p256dh", sa.String(200), nullable=False),
        sa.Column("auth", sa.String(100), nullable=False),
        sa.Column("preferencias", JSONB, nullable=False),
        sa.Column("equipe", sa.Boolean, nullable=False),
        sa.Column("user_agent", sa.String(200)),
        sa.Column("falhas_seguidas", sa.Integer, nullable=False),
        sa.Column("criado_em", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("ultimo_envio", TZ),
    )

    op.create_table(
        "alertas",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("tipo", sa.String(24), nullable=False),
        sa.Column("chave_dedupe", sa.String(160), nullable=False, unique=True),
        sa.Column("evento_id", sa.BigInteger, sa.ForeignKey("eventos.id", ondelete="SET NULL")),
        sa.Column("cidade", sa.String(80)),
        sa.Column("prioridade", sa.String(8), nullable=False),
        sa.Column("titulo", sa.String(200), nullable=False),
        sa.Column("corpo", sa.Text, nullable=False),
        sa.Column("url", sa.String(300), nullable=False),
        sa.Column(
            "relacionado_id", sa.BigInteger, sa.ForeignKey("alertas.id", ondelete="SET NULL")
        ),
        sa.Column("criado_em", TZ, server_default=sa.func.now(), nullable=False),
        sa.Column("valido_ate", TZ, nullable=False),
        sa.Column("processado_em", TZ),
    )
    op.create_index("ix_alertas_tipo", "alertas", ["tipo"])
    op.create_index("ix_alertas_evento_id", "alertas", ["evento_id"])
    op.create_index(
        "ix_alertas_a_processar",
        "alertas",
        ["criado_em"],
        postgresql_where=sa.text("processado_em IS NULL"),
    )

    op.create_table(
        "envios",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "alerta_id",
            sa.BigInteger,
            sa.ForeignKey("alertas.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("contato_id", sa.BigInteger, sa.ForeignKey("contatos.id", ondelete="CASCADE")),
        sa.Column(
            "inscricao_id",
            sa.BigInteger,
            sa.ForeignKey("inscricoes_push.id", ondelete="CASCADE"),
        ),
        sa.Column("admin", sa.Boolean, nullable=False),
        sa.Column("canal", sa.String(10), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("enviar_apos", TZ, nullable=False),
        sa.Column("tentativas", sa.Integer, nullable=False),
        sa.Column("erro", sa.Text),
        sa.Column("enviado_em", TZ),
        sa.Column("criado_em", TZ, server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_envios_contato_id", "envios", ["contato_id"])
    op.create_index("ix_envios_inscricao_id", "envios", ["inscricao_id"])
    op.create_index("uq_envios_contato", "envios", ["alerta_id", "contato_id"], unique=True)
    op.create_index("uq_envios_inscricao", "envios", ["alerta_id", "inscricao_id"], unique=True)
    op.create_index(
        "uq_envios_admin", "envios", ["alerta_id"], unique=True, postgresql_where=sa.text("admin")
    )
    op.create_index(
        "ix_envios_pendentes",
        "envios",
        ["enviar_apos"],
        postgresql_where=sa.text("status = 'pendente'"),
    )


def downgrade() -> None:
    op.drop_table("envios")
    op.drop_table("alertas")
    op.drop_table("inscricoes_push")
    op.drop_table("contatos")
