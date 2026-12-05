"""Webhooks, lot M1 : les événements reçus, avant tout traitement.

Revision ID: 0039
Revises: 0038
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "webhook_events",
        sa.Column("id_webhook_events", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("source", sa.String(20), nullable=False, comment="Qui appelle."),
        sa.Column("object_type", sa.String(40), nullable=False, comment="page, instagram, etc."),
        sa.Column(
            "account_external_id",
            sa.String(64),
            comment="Page ou compte Instagram concerne, tel que Meta le nomme.",
        ),
        sa.Column(
            "event_key",
            sa.String(64),
            nullable=False,
            comment="Empreinte de l'evenement : un nouvel envoi du meme ne s'ajoute pas.",
        ),
        sa.Column("payload_json", postgresql.JSONB, nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.Column("processing_error", sa.Text),
        sa.Column("attempts", sa.SmallInteger, nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("id_webhook_events", name="pk_webhook_events"),
        sa.UniqueConstraint("event_key", name="uq_webhook_events_event_key"),
        comment="Evenements recus des plateformes, enregistres avant d'etre traites.",
    )
    op.create_index("ix_webhook_events_received_at", "webhook_events", ["received_at"])


def downgrade() -> None:
    op.drop_table("webhook_events")
