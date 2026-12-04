"""Notifications, lot NT4 : les types désormais émis par leurs modules sont activés.

Revision ID: 0037
Revises: 0036
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0037"
down_revision: str | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TYPES = (
    "DROITS_MODIFIES",
    "IMPORT_REFUSE",
    "PUBLICATIONS_BLOQUEES_COMPTE",
    "COMPTE_AJOUTE",
    "COMPTE_RETIRE",
    "PROPOSITIONS_PRETES",
    "GENERATION_ECHOUEE",
    "MODELE_IA_INDISPONIBLE",
    "PUBLICATION_NON_VALIDEE",
    "WEBINAIRE_CREE",
    "WEBINAIRE_MODIFIE",
    "WEBINAIRE_RETIRE",
    "ZOOM_INJOIGNABLE",
    "CONFIRMATION_NON_ENVOYEE",
    "RAPPEL_NON_ENVOYE",
    "LOT_ENVOYE",
    "DONNEES_MANQUANTES",
)


def _poser(actif: bool) -> None:
    types = sa.table(
        "notification_event_types", sa.column("code", sa.String), sa.column("is_active", sa.Boolean)
    )
    op.execute(types.update().where(types.c.code.in_(TYPES)).values(is_active=actif))


def upgrade() -> None:
    _poser(True)


def downgrade() -> None:
    _poser(False)
