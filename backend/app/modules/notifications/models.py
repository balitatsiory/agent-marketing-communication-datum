"""Tables du module Notifications."""

from datetime import datetime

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
    Text,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.notifications.constants import SOURCES_VALIDES, TYPES_NOTIFICATION_VALIDES


class Notification(Base):
    """Notification interne ou issue d'une plateforme destinée à un utilisateur."""

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "source_scope IN ('" + "', '".join(SOURCES_VALIDES) + "')",
            name="source_scope_valide",
        ),
        CheckConstraint(
            "notification_type IN ('" + "', '".join(TYPES_NOTIFICATION_VALIDES) + "')",
            name="notification_type_valide",
        ),
        Index("ix_notifications_recipient_created", "id_users_recipient", "created_at"),
        Index("ix_notifications_recipient_unread", "id_users_recipient", "is_read"),
        Index("ix_notifications_entity", "entity_type", "entity_id"),
        {
            "comment": (
                "Notifications internes (validations, corrections, equipe) et "
                "plateformes (echecs, publications, commentaires, comptes)."
            )
        },
    )

    id_notifications: Mapped[int] = mapped_column(Integer, primary_key=True)
    id_users_recipient: Mapped[int] = mapped_column(
        ForeignKey("users.id_users", ondelete="CASCADE"),
        nullable=False,
    )
    id_users_actor: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", ondelete="SET NULL"),
        nullable=True,
    )
    notification_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_scope: Mapped[str] = mapped_column(String(20), nullable=False)
    platform_code: Mapped[str | None] = mapped_column(String(40), nullable=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    requires_action: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=func.false()
    )
    action_label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    action_url: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=func.false())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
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
