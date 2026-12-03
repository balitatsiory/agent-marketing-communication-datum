"""Publications, lot P6 : refuser une publication (décision D19, règles D21).

Ajoute le statut « refusée » et l'événement « refus » aux vocabulaires du cycle, et le type de
notification `publication_rejected` à la contrainte de la table `notifications`.

Le retour arrière refuse de s'exécuter si une publication a été refusée : son journal est en
ajout seul et référence ces lignes.

Révision : 0025
Révision précédente : 0024
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TYPES_AVANT = (
    "validation_request",
    "correction_suggested",
    "publication_approved",
    "publication_published",
    "publication_failed",
    "message_reply",
    "account_alert",
    "webinar_reminder",
    "team_activity",
)
TYPE_REFUS = "publication_rejected"


def _contrainte(types: tuple[str, ...]) -> None:
    op.drop_constraint(
        op.f("ck_notifications_notification_type_valide"), "notifications", type_="check"
    )
    liste = "', '".join(types)
    op.create_check_constraint(
        op.f("ck_notifications_notification_type_valide"),
        "notifications",
        f"notification_type IN ('{liste}')",
    )


def upgrade() -> None:
    op.execute(
        "INSERT INTO publication_statuses (code, label, sort_order) "
        "VALUES ('rejected', 'Refusée', 35)"
    )
    op.execute("INSERT INTO publication_event_types (code, label) VALUES ('rejected', 'Refus')")
    _contrainte((*TYPES_AVANT, TYPE_REFUS))


def downgrade() -> None:
    refusees = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT count(*) FROM history_publications h JOIN publication_event_types t "
                "ON t.id_publication_event_types = h.id_publication_event_types "
                "WHERE t.code = 'rejected'"
            )
        )
        .scalar_one()
    )
    if refusees:
        raise RuntimeError(
            f"{refusees} refus au journal des publications : le retour arrière est impossible "
            "sans réécrire un journal en ajout seul."
        )
    op.execute(
        sa.text("DELETE FROM notifications WHERE notification_type = :type").bindparams(
            type=TYPE_REFUS
        )
    )
    _contrainte(TYPES_AVANT)
    op.execute("DELETE FROM publication_event_types WHERE code = 'rejected'")
    op.execute("DELETE FROM publication_statuses WHERE code = 'rejected'")
