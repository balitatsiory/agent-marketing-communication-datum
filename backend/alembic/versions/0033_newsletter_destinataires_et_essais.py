"""Newsletters, lot N3 : destinataires rattachés à leur inscription, essais comptés.

`newsletter_send_recipients` reçoit l'inscription visée, le nombre d'essais, l'abandon et la
date du prochain essai. Les lignes déjà tentées comptent un essai.

Révision : 0033
Révision précédente : 0032
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "newsletter_send_recipients"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column(
            "id_webinar_registrations",
            sa.Integer,
            comment="Inscription visee. Vide pour une adresse saisie.",
        ),
    )
    op.add_column(
        TABLE,
        sa.Column(
            "attempts",
            sa.SmallInteger,
            nullable=False,
            server_default=sa.text("0"),
            comment="Nombre d'essais.",
        ),
    )
    op.add_column(
        TABLE,
        sa.Column(
            "is_rejected",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="Abandonne apres le dernier essai.",
        ),
    )
    op.add_column(
        TABLE,
        sa.Column(
            "retry_after", sa.DateTime(timezone=True), comment="Prochain essai automatique (UTC)."
        ),
    )
    op.add_column(
        TABLE,
        sa.Column(
            "sending_until",
            sa.DateTime(timezone=True),
            comment="Depart en cours : aucun autre envoi de ce message avant cette date.",
        ),
    )
    op.create_foreign_key(
        op.f("fk_newsletter_send_recipients_registration"),
        TABLE,
        "webinar_registrations",
        ["id_webinar_registrations"],
        ["id_webinar_registrations"],
        ondelete="SET NULL",
    )
    op.execute(f"UPDATE {TABLE} SET attempts = 1 WHERE sent_at IS NOT NULL")


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_newsletter_send_recipients_registration"), TABLE, type_="foreignkey"
    )
    colonnes = (
        "sending_until",
        "retry_after",
        "is_rejected",
        "attempts",
        "id_webinar_registrations",
    )
    for colonne in colonnes:
        op.drop_column(TABLE, colonne)
