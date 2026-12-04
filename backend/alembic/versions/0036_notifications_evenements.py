"""Notifications, lot NT2 : événements, destinataires et suivi ; reprise de l'ancienne table.

Un événement est enregistré une fois, avec les valeurs qui remplissent sa phrase ; chaque
destinataire a sa ligne dans `notifications`, et son suivi (vu, lu, archivé) dans
`notification_views`. Le texte n'est plus stocké (D15).

L'ancienne table est renommée `notifications_anciennes` et ses lignes sont reprises comme
événements de type `NOTIFICATION_ANCIENNE`. Elle n'est pas supprimée : on la retirera quand la
reprise aura été vérifiée sur tous les environnements.

Retour arrière : les tables nouvelles sont supprimées et l'ancienne reprend son nom ; les
notifications créées depuis la montée sont perdues.

Revision ID: 0036
Revises: 0035
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ANCIENNE = "notifications_anciennes"
# (nom sous l'ancienne table `notifications`, nom une fois renommée)
_CONTRAINTES = (
    ("pk_notifications", "pk_notifications_anciennes"),
    ("ck_notifications_notification_type_valide", "ck_anciennes_type_valide"),
    ("ck_notifications_source_scope_valide", "ck_anciennes_source_scope_valide"),
    ("fk_notifications_id_users_actor_users", "fk_anciennes_actor"),
    ("fk_notifications_id_users_recipient_users", "fk_anciennes_recipient"),
)
_INDEX = (
    ("ix_notifications_recipient_created", "ix_anciennes_recipient_created"),
    ("ix_notifications_recipient_unread", "ix_anciennes_recipient_unread"),
    ("ix_notifications_entity", "ix_anciennes_entity"),
)
_SEQUENCE = ("notifications_id_notifications_seq", "notifications_anciennes_id_seq")


def _renommer_ancienne(vers_ancienne: bool) -> None:
    table = ANCIENNE if vers_ancienne else "notifications"
    for avant, apres in _CONTRAINTES:
        de, vers = (avant, apres) if vers_ancienne else (apres, avant)
        op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {de} TO {vers}")
    for avant, apres in _INDEX:
        de, vers = (avant, apres) if vers_ancienne else (apres, avant)
        op.execute(f"ALTER INDEX {de} RENAME TO {vers}")
    de, vers = _SEQUENCE if vers_ancienne else _SEQUENCE[::-1]
    op.execute(f"ALTER SEQUENCE {de} RENAME TO {vers}")


def _horodatage(nom: str, **options: object) -> sa.Column:
    return sa.Column(nom, sa.DateTime(timezone=True), **options)


def upgrade() -> None:
    op.rename_table("notifications", ANCIENNE)
    _renommer_ancienne(vers_ancienne=True)

    op.create_table(
        "notification_events",
        sa.Column("id_notification_events", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("id_notification_event_types", sa.Integer, nullable=False),
        sa.Column("id_users_actor", sa.Integer, comment="Qui a agi. Vide : le systeme."),
        sa.Column("id_webinars", sa.Integer),
        sa.Column("id_publications", sa.Integer),
        sa.Column("id_publication_targets", sa.Integer),
        sa.Column("id_social_accounts", sa.Integer),
        sa.Column("id_newsletter_sends", sa.Integer),
        sa.Column(
            "payload_json",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="Valeurs figees qui remplissent la phrase du type.",
        ),
        _horodatage("occurred_at", nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id_notification_events", name="pk_notification_events"),
        sa.ForeignKeyConstraint(
            ["id_notification_event_types"],
            ["notification_event_types.id_notification_event_types"],
            name="fk_notification_events_type",
        ),
        sa.ForeignKeyConstraint(
            ["id_users_actor"], ["users.id_users"], name="fk_notification_events_actor"
        ),
        sa.ForeignKeyConstraint(
            ["id_webinars"], ["webinars.id_webinars"], name="fk_notification_events_webinar"
        ),
        sa.ForeignKeyConstraint(
            ["id_publications"],
            ["publications.id_publications"],
            name="fk_notification_events_publication",
        ),
        # Un compte visé peut être retiré d'une publication : le lien se vide (D30).
        sa.ForeignKeyConstraint(
            ["id_publication_targets"],
            ["publication_targets.id_publication_targets"],
            name="fk_notification_events_target",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["id_social_accounts"],
            ["social_accounts.id_social_accounts"],
            name="fk_notification_events_social_account",
        ),
        sa.ForeignKeyConstraint(
            ["id_newsletter_sends"],
            ["newsletter_sends.id_newsletter_sends"],
            name="fk_notification_events_newsletter_send",
        ),
        comment="Ce qui s'est passe, une fois.",
    )
    for colonne in ("id_publications", "id_publication_targets", "id_social_accounts"):
        op.create_index(f"ix_notification_events_{colonne}", "notification_events", [colonne])

    op.create_table(
        "notifications",
        sa.Column("id_notifications", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("id_notification_events", sa.Integer, nullable=False),
        sa.Column("id_users", sa.Integer, nullable=False, comment="Destinataire."),
        _horodatage("created_at", nullable=False, server_default=sa.func.now()),
        _horodatage("updated_at", nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id_notifications", name="pk_notifications"),
        sa.UniqueConstraint(
            "id_notification_events", "id_users", name="uq_notifications_event_user"
        ),
        sa.ForeignKeyConstraint(
            ["id_notification_events"],
            ["notification_events.id_notification_events"],
            name="fk_notifications_event",
        ),
        sa.ForeignKeyConstraint(["id_users"], ["users.id_users"], name="fk_notifications_user"),
        comment="Une ligne par destinataire et par evenement.",
    )
    op.create_index("ix_notifications_user", "notifications", ["id_users", "created_at"])

    op.create_table(
        "notification_views",
        sa.Column("id_notification_views", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("id_notifications", sa.Integer, nullable=False),
        _horodatage("seen_at", comment="Premiere fois affichee dans la liste."),
        _horodatage("read_at", comment="Premiere fois ouverte."),
        _horodatage("archived_at", comment="Rangee par la personne."),
        sa.CheckConstraint("read_at IS NULL OR seen_at IS NOT NULL", name="read_implies_seen"),
        sa.PrimaryKeyConstraint("id_notification_views", name="pk_notification_views"),
        sa.UniqueConstraint("id_notifications", name="uq_notification_views_notification"),
        sa.ForeignKeyConstraint(
            ["id_notifications"],
            ["notifications.id_notifications"],
            name="fk_notification_views_notification",
        ),
        comment="Suivi par destinataire. Pas de ligne : jamais affichee.",
    )
    _reprendre_les_anciennes()


def _reprendre_les_anciennes() -> None:
    # `old_id` relie chaque événement repris à sa ligne d'origine.
    op.execute(
        f"""
        INSERT INTO notification_events
            (id_notification_event_types, id_users_actor, id_publications, id_social_accounts,
             payload_json, occurred_at)
        SELECT t.id_notification_event_types,
               a.id_users_actor,
               CASE WHEN a.entity_type = 'publication_cycle' THEN p.id_publications END,
               CASE WHEN a.entity_type = 'social_account' THEN s.id_social_accounts END,
               jsonb_build_object(
                   'old_id', a.id_notifications,
                   'title', a.title,
                   'body', a.body,
                   'action_url', a.action_url,
                   'platform_code', a.platform_code,
                   'requires_action', a.requires_action
               ),
               a.created_at
          FROM {ANCIENNE} a
          JOIN notification_event_types t ON t.code = 'NOTIFICATION_ANCIENNE'
          LEFT JOIN publications p ON p.id_publications = a.entity_id
          LEFT JOIN social_accounts s ON s.id_social_accounts = a.entity_id
        """
    )
    op.execute(
        f"""
        INSERT INTO notifications (id_notification_events, id_users, created_at, updated_at)
        SELECT e.id_notification_events, a.id_users_recipient, a.created_at, a.created_at
          FROM {ANCIENNE} a
          JOIN notification_events e
            ON (e.payload_json ->> 'old_id')::int = a.id_notifications
        """
    )
    op.execute(
        f"""
        INSERT INTO notification_views (id_notifications, seen_at, read_at)
        SELECT n.id_notifications,
               coalesce(a.read_at, a.created_at),
               coalesce(a.read_at, a.created_at)
          FROM {ANCIENNE} a
          JOIN notification_events e
            ON (e.payload_json ->> 'old_id')::int = a.id_notifications
          JOIN notifications n ON n.id_notification_events = e.id_notification_events
         WHERE a.is_read
        """
    )


def downgrade() -> None:
    op.drop_table("notification_views")
    op.drop_table("notifications")
    op.drop_table("notification_events")
    op.rename_table(ANCIENNE, "notifications")
    _renommer_ancienne(vers_ancienne=False)
