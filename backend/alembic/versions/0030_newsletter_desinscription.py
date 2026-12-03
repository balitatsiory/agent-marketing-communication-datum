"""Newsletters, lot N0 : les adresses désabonnées, gardées en empreinte.

Une table plutôt qu'une colonne sur les inscriptions : la désinscription vaut pour toute
l'adresse (D23), y compris une adresse saisie à la main, qui n'a pas d'inscription (D24).

Le retour arrière **perd les désinscriptions**.

Révision : 0030
Révision précédente : 0029
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "newsletter_unsubscriptions",
        sa.Column(
            "id_newsletter_unsubscriptions",
            sa.Integer,
            sa.Identity(always=False),
            primary_key=True,
            comment="Identifiant.",
        ),
        sa.Column(
            "email_fingerprint",
            sa.String(64),
            nullable=False,
            comment="Empreinte a cle de l'adresse. L'adresse n'est pas gardee.",
        ),
        sa.Column(
            "unsubscribed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
            comment="Derniere desinscription (UTC).",
        ),
        sa.Column(
            "resubscribed_at",
            sa.DateTime(timezone=True),
            comment="Reabonnement demande (UTC). Vide : l'adresse est desabonnee.",
        ),
        sa.Column(
            "resubscribe_requested_at",
            sa.DateTime(timezone=True),
            comment="Dernier lien de reabonnement envoye (UTC).",
        ),
        sa.UniqueConstraint(
            "email_fingerprint", name=op.f("uq_newsletter_unsubscriptions_empreinte")
        ),
        comment="Adresses qui ne recoivent plus aucun message, en empreinte.",
    )


def downgrade() -> None:
    op.drop_table("newsletter_unsubscriptions")
