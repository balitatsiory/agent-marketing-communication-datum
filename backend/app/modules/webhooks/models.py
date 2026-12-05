"""Table du module Webhooks."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class WebhookEvent(Base):
    """Un événement reçu, enregistré avant tout traitement."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_webhook_events_event_key"),
        Index("ix_webhook_events_received_at", "received_at"),
        {"comment": "Evenements recus des plateformes, enregistres avant d'etre traites."},
    )

    id_webhook_events: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True
    )
    source: Mapped[str] = mapped_column(String(20), comment="Qui appelle.")
    object_type: Mapped[str] = mapped_column(String(40), comment="page, instagram, etc.")
    account_external_id: Mapped[str | None] = mapped_column(
        String(64), comment="Page ou compte Instagram concerne, tel que Meta le nomme."
    )
    event_key: Mapped[str] = mapped_column(
        String(64), comment="Empreinte de l'evenement : un nouvel envoi du meme ne s'ajoute pas."
    )
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
