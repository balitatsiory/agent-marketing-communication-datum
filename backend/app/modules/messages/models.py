"""Tables du module Messagerie."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.messages import constants as c


def _parmi(colonne: str, valeurs: tuple[str, ...]) -> str:
    return f"{colonne} IN ('" + "', '".join(valeurs) + "')"


class Conversation(Base):
    """Un fil : les messages privés d'une personne, ou un commentaire et ses réponses."""

    __tablename__ = "message_conversations"
    __table_args__ = (
        CheckConstraint(_parmi("channel", c.CANAUX), name="channel"),
        CheckConstraint(_parmi("status", c.STATUTS), name="status"),
        UniqueConstraint(
            "id_social_accounts", "channel", "external_thread_id", name="uq_message_conversations"
        ),
        Index("ix_message_conversations_last", "status", "last_message_at"),
        {"comment": "Fils de messagerie Facebook et Instagram."},
    )

    id_message_conversations: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    id_social_accounts: Mapped[int] = mapped_column(
        ForeignKey("social_accounts.id_social_accounts", name="fk_message_conversations_account")
    )
    channel: Mapped[str] = mapped_column(String(10))
    external_thread_id: Mapped[str] = mapped_column(
        String(190), comment="Personne (message prive) ou commentaire d'origine."
    )
    external_post_id: Mapped[str | None] = mapped_column(
        String(190), comment="Publication commentee ou citant le compte."
    )
    contact_external_id: Mapped[str | None] = mapped_column(String(64))
    contact_name: Mapped[str | None] = mapped_column(String(160))
    status: Mapped[str] = mapped_column(String(10), server_default=text(f"'{c.A_REPONDRE}'"))
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    window_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Messages prives seulement."
    )
    first_replied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    viewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Ouverte dans IAGORA ; rien n'est signale au reseau."
    )
    name_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Derniere demande du nom a Meta."
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConversationMessage(Base):
    """Un message d'un fil, reçu ou envoyé."""

    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint(_parmi("direction", c.SENS), name="direction"),
        CheckConstraint(_parmi("send_status", c.ETATS_ENVOI), name="send_status"),
        Index("ix_conversation_messages_fil", "id_message_conversations", "occurred_at"),
        Index(
            "uq_conversation_messages_external",
            "external_message_id",
            unique=True,
            postgresql_where=text("external_message_id IS NOT NULL"),
        ),
        {"comment": "Messages d'un fil."},
    )

    id_conversation_messages: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    id_message_conversations: Mapped[int] = mapped_column(
        ForeignKey(
            "message_conversations.id_message_conversations",
            name="fk_conversation_messages_conversation",
            ondelete="CASCADE",
        )
    )
    direction: Mapped[str] = mapped_column(String(3))
    external_message_id: Mapped[str | None] = mapped_column(String(190))
    author_name: Mapped[str | None] = mapped_column(String(160))
    body: Mapped[str | None] = mapped_column(Text)
    attachments_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB, comment="Nature des pieces jointes ; leurs adresses chez Meta expirent."
    )
    id_users_sender: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_conversation_messages_sender"),
        comment="Qui a repondu depuis IAGORA. Vide : recu, ou ecrit chez Meta.",
    )
    send_status: Mapped[str] = mapped_column(String(10))
    send_error: Mapped[str | None] = mapped_column(Text)
    simulated: Mapped[bool] = mapped_column(Boolean, server_default=func.false())
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Retire par son auteur : le texte est efface."
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MessageAiGeneration(Base):
    """Un brouillon de réponse demandé à un modèle. Jamais envoyé sans une personne."""

    __tablename__ = "message_ai_generations"
    __table_args__ = (
        CheckConstraint(_parmi("status", c.ETATS_BROUILLON), name="status"),
        Index("ix_message_ai_generations_conversation", "id_message_conversations", "created_at"),
        {"comment": "Brouillons de reponse demandes a un modele."},
    )

    id_message_ai_generations: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    id_message_conversations: Mapped[int] = mapped_column(
        ForeignKey(
            "message_conversations.id_message_conversations",
            name="fk_message_ai_generations_conversation",
            ondelete="CASCADE",
        )
    )
    id_users_requested: Mapped[int] = mapped_column(
        ForeignKey("users.id_users", name="fk_message_ai_generations_user")
    )
    status: Mapped[str] = mapped_column(String(10))
    model_id: Mapped[str | None] = mapped_column(String(180))
    draft: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 6))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
