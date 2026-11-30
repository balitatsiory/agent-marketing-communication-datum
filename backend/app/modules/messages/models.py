"""Tables SQLAlchemy du module Messagerie unifiée & Réponse assistée (module 12).

Trois tables :
- `message_conversations` : fils de discussion Instagram/Facebook (DM, commentaires, mentions)
  avec suivi temps réel de la fenêtre Meta (E-03), lecture discrète (sans mark_seen),
  et brouillon IA persisté en base (E-02).
- `conversation_messages` : historique des messages reçus et envoyés (validés humainement).
- `message_ai_generations` : journal des générations IA à la demande (modèle, tokens, coût).
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.messages.constants import (
    AI_STATES,
    CHANNELS_MESSAGERIE,
    ORIGINS_CONVERSATION,
    PLATFORMS_MESSAGERIE,
    SENDER_TYPES,
    STATUSES_CONVERSATION,
)


class MessageConversation(Base):
    """Fil de discussion unifié Instagram / Facebook."""

    __tablename__ = "message_conversations"
    __table_args__ = (
        CheckConstraint(
            "platform IN ('" + "', '".join(PLATFORMS_MESSAGERIE) + "')",
            name="platform_valide",
        ),
        CheckConstraint(
            "channel IN ('" + "', '".join(CHANNELS_MESSAGERIE) + "')",
            name="channel_valide",
        ),
        CheckConstraint(
            "status IN ('" + "', '".join(STATUSES_CONVERSATION) + "')",
            name="status_valide",
        ),
        CheckConstraint(
            "origin_code IN ('" + "', '".join(ORIGINS_CONVERSATION) + "')",
            name="origin_code_valide",
        ),
        CheckConstraint(
            "ai_state IN ('" + "', '".join(AI_STATES) + "')",
            name="ai_state_valide",
        ),
        Index("ix_message_conversations_status_last", "status", text("last_message_at DESC")),
        Index("ix_message_conversations_platform_channel", "platform", "channel"),
        {
            "comment": (
                "Fils de discussion unifies Instagram et Facebook (DM, commentaires, mentions) "
                "avec fenetre de reponse Meta (E-03), lecture discrete et brouillon IA persiste (E-02)."
            )
        },
    )

    id_message_conversations: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_thread_id: Mapped[str | None] = mapped_column(String(160))
    id_social_accounts: Mapped[int | None] = mapped_column(
        ForeignKey(
            "social_accounts.id_social_accounts",
            name="fk_message_conversations_id_social_accounts",
        )
    )
    platform: Mapped[str] = mapped_column(String(20))
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    contact_name: Mapped[str] = mapped_column(String(160))
    contact_handle: Mapped[str | None] = mapped_column(String(160))
    contact_initials: Mapped[str] = mapped_column(String(8))
    avatar_tone: Mapped[str] = mapped_column(String(32), server_default=text("'slate'"))
    internal_viewed: Mapped[bool] = mapped_column(Boolean, server_default=func.false())
    id_users_assigned: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_message_conversations_id_users_assigned")
    )
    assigned_agent_name: Mapped[str | None] = mapped_column(String(160))
    origin_code: Mapped[str] = mapped_column(String(30), server_default=text("'organic'"))
    origin_label: Mapped[str] = mapped_column(String(160))
    window_duration_seconds: Mapped[int] = mapped_column(Integer, server_default=text("86400"))
    window_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ai_state: Mapped[str] = mapped_column(String(20), server_default=text("'none'"))
    ai_model_used: Mapped[str | None] = mapped_column(String(180))
    ai_draft: Mapped[str | None] = mapped_column(Text)
    ai_confidence: Mapped[int | None] = mapped_column(Integer)
    ai_tokens_used: Mapped[int | None] = mapped_column(Integer)
    ai_cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    ai_sources_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    ai_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConversationMessage(Base):
    """Message individuel dans un fil de discussion."""

    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint(
            "sender_type IN ('" + "', '".join(SENDER_TYPES) + "')",
            name="sender_type_valide",
        ),
        Index(
            "ix_conversation_messages_conv_created",
            "id_message_conversations",
            "created_at",
        ),
        {
            "comment": (
                "Messages individuels (prospect entrant ou reponse humaine validee) "
                "rattaches a une conversation unifiee."
            )
        },
    )

    id_conversation_messages: Mapped[int] = mapped_column(Integer, primary_key=True)
    id_message_conversations: Mapped[int] = mapped_column(
        ForeignKey(
            "message_conversations.id_message_conversations",
            name="fk_conversation_messages_id_message_conversations",
            ondelete="CASCADE",
        )
    )
    external_message_id: Mapped[str | None] = mapped_column(String(160))
    sender_type: Mapped[str] = mapped_column(String(20))
    id_users_sender: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_conversation_messages_id_users_sender")
    )
    sender_name: Mapped[str | None] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    is_comment: Mapped[bool] = mapped_column(Boolean, server_default=func.false())
    sent_via_meta: Mapped[bool] = mapped_column(Boolean, server_default=func.false())
    meta_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageAiGeneration(Base):
    """Journal des générations IA à la demande pour suivi des tokens et coûts."""

    __tablename__ = "message_ai_generations"
    __table_args__ = (
        Index("ix_message_ai_generations_created_at", text("created_at DESC")),
        {
            "comment": (
                "Journal des appels IA a la demande sur la messagerie unifiee "
                "(modele utilise, tokens consommes, cout estime en USD)."
            )
        },
    )

    id_message_ai_generations: Mapped[int] = mapped_column(Integer, primary_key=True)
    id_message_conversations: Mapped[int] = mapped_column(
        ForeignKey(
            "message_conversations.id_message_conversations",
            name="fk_message_ai_generations_id_message_conversations",
            ondelete="CASCADE",
        )
    )
    model_id: Mapped[str] = mapped_column(String(180))
    tokens_used: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default=text("0"))
    confidence: Mapped[int] = mapped_column(Integer, server_default=text("90"))
    draft: Mapped[str] = mapped_column(Text)
    sources_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    id_users_triggered_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_message_ai_generations_id_users_triggered_by")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
