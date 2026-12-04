"""Les notifications reprises retrouvent leur origine (interne ou plateforme).

La reprise de la migration 0036 ne gardait pas `source_scope` : elle est recopiée depuis
`notifications_anciennes` dans les valeurs de l'événement.

Revision ID: 0038
Revises: 0037
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE notification_events e
           SET payload_json = e.payload_json
                              || jsonb_build_object('source_scope', a.source_scope)
          FROM notifications_anciennes a, notification_event_types t
         WHERE t.id_notification_event_types = e.id_notification_event_types
           AND t.code = 'NOTIFICATION_ANCIENNE'
           AND (e.payload_json ->> 'old_id')::int = a.id_notifications
        """
    )


def downgrade() -> None:
    op.execute(
        """
        UPDATE notification_events
           SET payload_json = payload_json - 'source_scope'
         WHERE payload_json ->> 'old_id' IS NOT NULL
        """
    )
