"""Messagerie unifiée (M2 à M6) : conversations, messages, brouillons, droits, notifications.

Les trois tables du prototype, qui portent huit conversations inventées, sont remplacées
(D50). Elles ne sont retirées que si ce sont bien elles.

Revision ID: 0040
Revises: 0039
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import context, op

revision: str = "0040"
down_revision: str | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DROITS = (
    ("read_messages", "Lire la messagerie", "Voir les messages privés, commentaires et mentions."),
    (
        "reply_messages",
        "Répondre aux messages",
        "Répondre au nom de la Page et demander un brouillon à l'IA.",
    ),
)
TYPES = ("MESSAGE_ENTRANT", "FENETRE_BIENTOT_FERMEE", "FENETRE_EXPIREE")
ADRESSE = "/messages?conversation={id_message_conversations}"


def _retirer_le_prototype() -> None:
    du_prototype = op.get_bind().execute(
        sa.text(
            "SELECT 1 FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND table_name = 'message_conversations' AND column_name = 'contact_initials'"
        )
    )
    if du_prototype.first() is None:
        return
    for table in ("message_ai_generations", "conversation_messages", "message_conversations"):
        op.execute(f"DROP TABLE IF EXISTS {table}")


def _identifiant(nom: str) -> sa.Column[int]:
    return sa.Column(nom, sa.Integer, sa.Identity(always=False), nullable=False)


def _quand(
    nom: str, *, obligatoire: bool = False, defaut: bool = False, comment: str | None = None
) -> sa.Column[object]:
    return sa.Column(
        nom,
        sa.DateTime(timezone=True),
        nullable=not (obligatoire or defaut),
        server_default=sa.func.now() if defaut else None,
        comment=comment,
    )


def _lien_conversation(nom: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["id_message_conversations"],
        ["message_conversations.id_message_conversations"],
        name=nom,
        ondelete="CASCADE",
    )


def upgrade() -> None:
    _retirer_le_prototype()
    op.create_table(
        "message_conversations",
        _identifiant("id_message_conversations"),
        sa.Column("id_social_accounts", sa.Integer, nullable=False),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column(
            "external_thread_id",
            sa.String(190),
            nullable=False,
            comment="Personne (message prive) ou commentaire d'origine.",
        ),
        sa.Column(
            "external_post_id",
            sa.String(190),
            comment="Publication commentee ou citant le compte.",
        ),
        sa.Column("contact_external_id", sa.String(64)),
        sa.Column("contact_name", sa.String(160)),
        sa.Column("status", sa.String(10), nullable=False, server_default=sa.text("'pending'")),
        _quand("last_inbound_at"),
        _quand("last_message_at", defaut=True),
        _quand("window_expires_at", comment="Messages prives seulement."),
        _quand("first_replied_at"),
        _quand("viewed_at", comment="Ouverte dans IAGORA ; rien n'est signale au reseau."),
        _quand("name_checked_at", comment="Derniere demande du nom a Meta."),
        _quand("created_at", defaut=True),
        sa.PrimaryKeyConstraint("id_message_conversations", name="pk_message_conversations"),
        sa.ForeignKeyConstraint(
            ["id_social_accounts"],
            ["social_accounts.id_social_accounts"],
            name="fk_message_conversations_account",
        ),
        sa.UniqueConstraint(
            "id_social_accounts", "channel", "external_thread_id", name="uq_message_conversations"
        ),
        sa.CheckConstraint("channel IN ('dm', 'comment', 'mention')", name="channel"),
        sa.CheckConstraint("status IN ('pending', 'replied')", name="status"),
        comment="Fils de messagerie Facebook et Instagram.",
    )
    op.create_index(
        "ix_message_conversations_last", "message_conversations", ["status", "last_message_at"]
    )
    op.create_table(
        "conversation_messages",
        _identifiant("id_conversation_messages"),
        sa.Column("id_message_conversations", sa.Integer, nullable=False),
        sa.Column("direction", sa.String(3), nullable=False),
        sa.Column("external_message_id", sa.String(190)),
        sa.Column("author_name", sa.String(160)),
        sa.Column("body", sa.Text),
        sa.Column(
            "attachments_json",
            JSONB,
            comment="Nature des pieces jointes ; leurs adresses chez Meta expirent.",
        ),
        sa.Column(
            "id_users_sender",
            sa.Integer,
            comment="Qui a repondu depuis IAGORA. Vide : recu, ou ecrit chez Meta.",
        ),
        sa.Column("send_status", sa.String(10), nullable=False),
        sa.Column("send_error", sa.Text),
        sa.Column("simulated", sa.Boolean, nullable=False, server_default=sa.false()),
        _quand("occurred_at", obligatoire=True),
        _quand("deleted_at", comment="Retire par son auteur : le texte est efface."),
        _quand("created_at", defaut=True),
        sa.PrimaryKeyConstraint("id_conversation_messages", name="pk_conversation_messages"),
        _lien_conversation("fk_conversation_messages_conversation"),
        sa.ForeignKeyConstraint(
            ["id_users_sender"], ["users.id_users"], name="fk_conversation_messages_sender"
        ),
        sa.CheckConstraint("direction IN ('in', 'out')", name="direction"),
        sa.CheckConstraint(
            "send_status IN ('received', 'sending', 'sent', 'failed')",
            name="send_status",
        ),
        comment="Messages d'un fil.",
    )
    op.create_index(
        "ix_conversation_messages_fil",
        "conversation_messages",
        ["id_message_conversations", "occurred_at"],
    )
    op.create_index(
        "uq_conversation_messages_external",
        "conversation_messages",
        ["external_message_id"],
        unique=True,
        postgresql_where=sa.text("external_message_id IS NOT NULL"),
    )
    op.create_table(
        "message_ai_generations",
        _identifiant("id_message_ai_generations"),
        sa.Column("id_message_conversations", sa.Integer, nullable=False),
        sa.Column("id_users_requested", sa.Integer, nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("model_id", sa.String(180)),
        sa.Column("draft", sa.Text),
        sa.Column("error_message", sa.Text),
        sa.Column("prompt_tokens", sa.Integer),
        sa.Column("completion_tokens", sa.Integer),
        sa.Column("cost_usd", sa.Numeric(12, 6)),
        _quand("created_at", defaut=True),
        sa.PrimaryKeyConstraint("id_message_ai_generations", name="pk_message_ai_generations"),
        _lien_conversation("fk_message_ai_generations_conversation"),
        sa.ForeignKeyConstraint(
            ["id_users_requested"], ["users.id_users"], name="fk_message_ai_generations_user"
        ),
        sa.CheckConstraint("status IN ('done', 'failed')", name="status"),
        comment="Brouillons de reponse demandes a un modele.",
    )
    op.create_index(
        "ix_message_ai_generations_conversation",
        "message_ai_generations",
        ["id_message_conversations", "created_at"],
    )

    for rang, (code, libelle, description) in enumerate(DROITS, start=1):
        op.execute(
            sa.text(
                "INSERT INTO permissions (code, label, description, sort_order) "
                "SELECT :code, :libelle, :description, coalesce(max(sort_order), 0) + :pas "
                "FROM permissions"
            ).bindparams(code=code, libelle=libelle, description=description, pas=rang * 10)
        )

    op.add_column("notification_events", sa.Column("id_message_conversations", sa.Integer))
    op.create_foreign_key(
        "fk_notification_events_conversation",
        "notification_events",
        "message_conversations",
        ["id_message_conversations"],
        ["id_message_conversations"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_notification_events_id_message_conversations",
        "notification_events",
        ["id_message_conversations"],
    )
    # Seules les personnes qui peuvent répondre sont prévenues.
    op.execute(
        sa.text(
            "UPDATE notification_event_types SET is_active = true, action_route = :adresse, "
            "id_permissions = (SELECT id_permissions FROM permissions "
            "WHERE code = 'reply_messages') WHERE code IN :codes"
        ).bindparams(sa.bindparam("codes", TYPES, expanding=True), adresse=ADRESSE)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE notification_event_types SET is_active = false, "
            "action_route = '/messages', id_permissions = NULL WHERE code IN :codes"
        ).bindparams(sa.bindparam("codes", TYPES, expanding=True))
    )
    op.drop_index("ix_notification_events_id_message_conversations", "notification_events")
    op.drop_constraint(
        "fk_notification_events_conversation", "notification_events", type_="foreignkey"
    )
    op.drop_column("notification_events", "id_message_conversations")
    codes = tuple(code for code, _, _ in DROITS)
    for requete in (
        "DELETE FROM user_permissions WHERE id_permissions IN "
        "(SELECT id_permissions FROM permissions WHERE code IN :codes)",
        "DELETE FROM permissions WHERE code IN :codes",
    ):
        op.execute(sa.text(requete).bindparams(sa.bindparam("codes", codes, expanding=True)))
    for table in ("message_ai_generations", "conversation_messages", "message_conversations"):
        op.drop_table(table)
    # La révision 0039 contient encore les tables du prototype (0013) : recréées vides, les
    # conversations inventées ne reviennent pas.
    context.script.get_revision("0013").module.upgrade()
