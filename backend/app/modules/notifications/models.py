"""Tables du module Notifications (module 04)."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class NotificationEvent(Base):
    """Ce qui s'est passé, une fois, avec les valeurs qui remplissent la phrase du type."""

    __tablename__ = "notification_events"
    __table_args__ = (
        Index("ix_notification_events_id_publications", "id_publications"),
        Index("ix_notification_events_id_publication_targets", "id_publication_targets"),
        Index("ix_notification_events_id_social_accounts", "id_social_accounts"),
        Index("ix_notification_events_id_message_conversations", "id_message_conversations"),
        {"comment": "Ce qui s'est passe, une fois."},
    )

    id_notification_events: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    id_notification_event_types: Mapped[int] = mapped_column(
        ForeignKey(
            "notification_event_types.id_notification_event_types",
            name="fk_notification_events_type",
        )
    )
    id_users_actor: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_notification_events_actor"),
        comment="Qui a agi. Vide : le systeme.",
    )
    id_webinars: Mapped[int | None] = mapped_column(
        ForeignKey("webinars.id_webinars", name="fk_notification_events_webinar")
    )
    id_publications: Mapped[int | None] = mapped_column(
        ForeignKey("publications.id_publications", name="fk_notification_events_publication")
    )
    id_publication_targets: Mapped[int | None] = mapped_column(
        ForeignKey(
            "publication_targets.id_publication_targets",
            name="fk_notification_events_target",
            ondelete="SET NULL",
        )
    )
    id_social_accounts: Mapped[int | None] = mapped_column(
        ForeignKey(
            "social_accounts.id_social_accounts", name="fk_notification_events_social_account"
        )
    )
    id_newsletter_sends: Mapped[int | None] = mapped_column(
        ForeignKey(
            "newsletter_sends.id_newsletter_sends",
            name="fk_notification_events_newsletter_send",
        )
    )
    id_message_conversations: Mapped[int | None] = mapped_column(
        ForeignKey(
            "message_conversations.id_message_conversations",
            name="fk_notification_events_conversation",
            ondelete="SET NULL",
        )
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        server_default=text("'{}'::jsonb"),
        comment="Valeurs figees qui remplissent la phrase du type.",
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Notification(Base):
    """Un destinataire d'un événement."""

    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("id_notification_events", "id_users", name="uq_notifications_event_user"),
        Index("ix_notifications_user", "id_users", "created_at"),
        {"comment": "Une ligne par destinataire et par evenement."},
    )

    id_notifications: Mapped[int] = mapped_column(Integer, Identity(always=False), primary_key=True)
    id_notification_events: Mapped[int] = mapped_column(
        ForeignKey("notification_events.id_notification_events", name="fk_notifications_event")
    )
    id_users: Mapped[int] = mapped_column(
        ForeignKey("users.id_users", name="fk_notifications_user"), comment="Destinataire."
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NotificationView(Base):
    """Suivi d'une notification par son destinataire. Pas de ligne : jamais affichée."""

    __tablename__ = "notification_views"
    __table_args__ = (
        CheckConstraint("read_at IS NULL OR seen_at IS NOT NULL", name="read_implies_seen"),
        UniqueConstraint("id_notifications", name="uq_notification_views_notification"),
        {"comment": "Suivi par destinataire. Pas de ligne : jamais affichee."},
    )

    id_notification_views: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    id_notifications: Mapped[int] = mapped_column(
        ForeignKey("notifications.id_notifications", name="fk_notification_views_notification")
    )
    seen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Premiere fois affichee dans la liste."
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Premiere fois ouverte."
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Rangee par la personne."
    )


class NotificationPriority(Base):
    """Urgence d'un type de notification."""

    __tablename__ = "notification_priorities"
    __table_args__ = (
        UniqueConstraint("code", name="uq_notification_priorities_code"),
        {"comment": "Urgences d'une notification."},
    )

    id_notification_priorities: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(64))
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="1 = le plus urgent.")


class NotificationAudience(Base):
    """Qui un type de notification concerne."""

    __tablename__ = "notification_audiences"
    __table_args__ = (
        UniqueConstraint("code", name="uq_notification_audiences_code"),
        {"comment": "Qui une notification concerne."},
    )

    id_notification_audiences: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(32))
    label: Mapped[str] = mapped_column(String(64))


class NotificationEventType(Base):
    """Un type d'événement : sa phrase, son urgence, ses destinataires, son bouton."""

    __tablename__ = "notification_event_types"
    __table_args__ = (
        CheckConstraint("source_scope IN ('internal', 'platform')", name="source_scope"),
        UniqueConstraint("code", name="uq_notification_event_types_code"),
        {"comment": "Types d'evenements : leur phrase, leur urgence et leurs destinataires."},
    )

    id_notification_event_types: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    code: Mapped[str] = mapped_column(String(64))
    label: Mapped[str] = mapped_column(String(128), comment="Nom du type et titre affiche.")
    message_template: Mapped[str] = mapped_column(
        String(255), comment="Phrase dont les {variables} viennent des valeurs de l'evenement."
    )
    source_module: Mapped[str] = mapped_column(String(8), comment="Numero du module.")
    source_scope: Mapped[str] = mapped_column(String(20), comment="internal ou platform.")
    id_notification_priorities: Mapped[int] = mapped_column(
        ForeignKey(
            "notification_priorities.id_notification_priorities",
            name="fk_notification_event_types_priority",
        )
    )
    id_notification_audiences: Mapped[int] = mapped_column(
        ForeignKey(
            "notification_audiences.id_notification_audiences",
            name="fk_notification_event_types_audience",
        )
    )
    id_permissions: Mapped[int | None] = mapped_column(
        ForeignKey("permissions.id_permissions", name="fk_notification_event_types_permission"),
        comment="Droit dont les titulaires sont destinataires, a la place de l'audience.",
    )
    action_label: Mapped[str | None] = mapped_column(
        String(80), comment="Texte du bouton. Vide : pas de bouton."
    )
    action_route: Mapped[str | None] = mapped_column(
        String(255), comment="Adresse de l'ecran, avec {variables}."
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default=true(), comment="Faux tant que rien n'emet ce type."
    )
