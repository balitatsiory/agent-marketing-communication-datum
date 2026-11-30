"""Module 12 — Messagerie unifiée & Réponse assistée (Meta Graph API + IA à la demande).

Trois tables : message_conversations, conversation_messages, message_ai_generations.

Révision : 0013
Révision précédente : 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PLATFORMS_MESSAGERIE = ("instagram", "facebook")
CHANNELS_MESSAGERIE = ("dm", "comment", "mention")
STATUSES_CONVERSATION = ("pending", "replied")
ORIGINS_CONVERSATION = (
    "organic",
    "click_to_direct",
    "comment_private_reply",
    "story_mention",
)
AI_STATES = ("none", "generating", "ready", "error")
SENDER_TYPES = ("user", "agent")


def upgrade() -> None:
    op.create_table(
        "message_conversations",
        sa.Column("id_message_conversations", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("external_thread_id", sa.String(160), nullable=True),
        sa.Column("id_social_accounts", sa.Integer, nullable=True),
        sa.Column("platform", sa.String(20), nullable=False),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("contact_name", sa.String(160), nullable=False),
        sa.Column("contact_handle", sa.String(160), nullable=True),
        sa.Column("contact_initials", sa.String(8), nullable=False),
        sa.Column("avatar_tone", sa.String(32), nullable=False, server_default=sa.text("'slate'")),
        sa.Column("internal_viewed", sa.Boolean, nullable=False, server_default=sa.func.false()),
        sa.Column("id_users_assigned", sa.Integer, nullable=True),
        sa.Column("assigned_agent_name", sa.String(160), nullable=True),
        sa.Column("origin_code", sa.String(30), nullable=False, server_default=sa.text("'organic'")),
        sa.Column("origin_label", sa.String(160), nullable=False),
        sa.Column("window_duration_seconds", sa.Integer, nullable=False, server_default=sa.text("86400")),
        sa.Column("window_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ai_state", sa.String(20), nullable=False, server_default=sa.text("'none'")),
        sa.Column("ai_model_used", sa.String(180), nullable=True),
        sa.Column("ai_draft", sa.Text, nullable=True),
        sa.Column("ai_confidence", sa.Integer, nullable=True),
        sa.Column("ai_tokens_used", sa.Integer, nullable=True),
        sa.Column("ai_cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("ai_sources_json", postgresql.JSONB, nullable=True),
        sa.Column("ai_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_replied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_message_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id_message_conversations", name="pk_message_conversations"),
        sa.ForeignKeyConstraint(
            ["id_social_accounts"],
            ["social_accounts.id_social_accounts"],
            name="fk_message_conversations_id_social_accounts",
        ),
        sa.ForeignKeyConstraint(
            ["id_users_assigned"],
            ["users.id_users"],
            name="fk_message_conversations_id_users_assigned",
        ),
        sa.CheckConstraint(
            "platform IN ('" + "', '".join(PLATFORMS_MESSAGERIE) + "')",
            name="platform_valide",
        ),
        sa.CheckConstraint(
            "channel IN ('" + "', '".join(CHANNELS_MESSAGERIE) + "')",
            name="channel_valide",
        ),
        sa.CheckConstraint(
            "status IN ('" + "', '".join(STATUSES_CONVERSATION) + "')",
            name="status_valide",
        ),
        sa.CheckConstraint(
            "origin_code IN ('" + "', '".join(ORIGINS_CONVERSATION) + "')",
            name="origin_code_valide",
        ),
        sa.CheckConstraint(
            "ai_state IN ('" + "', '".join(AI_STATES) + "')",
            name="ai_state_valide",
        ),
        comment=(
            "Fils de discussion unifies Instagram et Facebook (DM, commentaires, mentions) "
            "avec fenetre de reponse Meta (E-03), lecture discrete et brouillon IA persiste (E-02)."
        ),
    )
    op.create_index(
        "ix_message_conversations_status_last",
        "message_conversations",
        ["status", sa.text("last_message_at DESC")],
    )
    op.create_index(
        "ix_message_conversations_platform_channel",
        "message_conversations",
        ["platform", "channel"],
    )

    op.create_table(
        "conversation_messages",
        sa.Column("id_conversation_messages", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("id_message_conversations", sa.Integer, nullable=False),
        sa.Column("external_message_id", sa.String(160), nullable=True),
        sa.Column("sender_type", sa.String(20), nullable=False),
        sa.Column("id_users_sender", sa.Integer, nullable=True),
        sa.Column("sender_name", sa.String(160), nullable=True),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("is_comment", sa.Boolean, nullable=False, server_default=sa.func.false()),
        sa.Column("sent_via_meta", sa.Boolean, nullable=False, server_default=sa.func.false()),
        sa.Column("meta_error", sa.Text, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id_conversation_messages", name="pk_conversation_messages"),
        sa.ForeignKeyConstraint(
            ["id_message_conversations"],
            ["message_conversations.id_message_conversations"],
            name="fk_conversation_messages_id_message_conversations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["id_users_sender"],
            ["users.id_users"],
            name="fk_conversation_messages_id_users_sender",
        ),
        sa.CheckConstraint(
            "sender_type IN ('" + "', '".join(SENDER_TYPES) + "')",
            name="sender_type_valide",
        ),
        comment=(
            "Messages individuels (prospect entrant ou reponse humaine validee) "
            "rattaches a une conversation unifiee."
        ),
    )
    op.create_index(
        "ix_conversation_messages_conv_created",
        "conversation_messages",
        ["id_message_conversations", "created_at"],
    )

    op.create_table(
        "message_ai_generations",
        sa.Column("id_message_ai_generations", sa.Integer, sa.Identity(always=False), nullable=False),
        sa.Column("id_message_conversations", sa.Integer, nullable=False),
        sa.Column("model_id", sa.String(180), nullable=False),
        sa.Column("tokens_used", sa.Integer, nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False, server_default=sa.text("0")),
        sa.Column("confidence", sa.Integer, nullable=False, server_default=sa.text("90")),
        sa.Column("draft", sa.Text, nullable=False),
        sa.Column("sources_json", postgresql.JSONB, nullable=True),
        sa.Column("id_users_triggered_by", sa.Integer, nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.PrimaryKeyConstraint("id_message_ai_generations", name="pk_message_ai_generations"),
        sa.ForeignKeyConstraint(
            ["id_message_conversations"],
            ["message_conversations.id_message_conversations"],
            name="fk_message_ai_generations_id_message_conversations",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["id_users_triggered_by"],
            ["users.id_users"],
            name="fk_message_ai_generations_id_users_triggered_by",
        ),
        comment=(
            "Journal des appels IA a la demande sur la messagerie unifiee "
            "(modele utilise, tokens consommes, cout estime en USD)."
        ),
    )
    op.create_index(
        "ix_message_ai_generations_created_at",
        "message_ai_generations",
        [sa.text("created_at DESC")],
    )


def downgrade() -> None:
    op.drop_index("ix_message_ai_generations_created_at", table_name="message_ai_generations")
    op.drop_table("message_ai_generations")
    op.drop_index("ix_conversation_messages_conv_created", table_name="conversation_messages")
    op.drop_table("conversation_messages")
    op.drop_index("ix_message_conversations_platform_channel", table_name="message_conversations")
    op.drop_index("ix_message_conversations_status_last", table_name="message_conversations")
    op.drop_table("message_conversations")
