"""Tables du module Publications et historique de validation."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.publications.constants import (
    ENVOI_STATUTS_VALIDES,
    EVENTS_VALIDES,
    STATUTS_VALIDES,
)
from app.modules.referentials import models as _referentiels  # noqa: F401  (table `formats`)


class Publication(Base):
    """Publication programmée ou en cours de validation."""

    __tablename__ = "publication_workflows"
    __table_args__ = (
        CheckConstraint(
            "status_code IN ('" + "', '".join(STATUTS_VALIDES) + "')",
            name="status_code_valide",
        ),
        CheckConstraint(
            "id_webinars IS NULL OR id_webinar_publication_types IS NOT NULL",
            name="webinar_avec_role",
        ),
        Index("ix_publication_workflows_status", "status_code"),
        Index("ix_publication_workflows_author", "id_users_author"),
        Index("ix_publication_workflows_id_webinars", "id_webinars"),
        {
            "comment": (
                "Publications multi-reseaux et leur cycle de validation "
                "(brouillon, a valider, corrections demandees, programmee, publiee)."
            )
        },
    )

    id_publications: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    captions_by_platform: Mapped[dict[str, str] | None] = mapped_column(JSONB, nullable=True)
    format_code: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("formats.code", name="fk_publication_workflows_format_code_formats"),
        nullable=False,
    )
    status_code: Mapped[str] = mapped_column(String(30), nullable=False, server_default="draft")
    platform_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    hashtags: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    media_items: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    id_users_author: Mapped[int] = mapped_column(
        ForeignKey("users.id_users"),
        nullable=False,
    )
    id_users_validator: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users"),
        nullable=True,
    )
    id_webinars: Mapped[int | None] = mapped_column(
        ForeignKey(
            "webinars.id_webinars",
            name="fk_publication_workflows_id_webinars_webinars",
            ondelete="SET NULL",
        ),
        nullable=True,
        comment="Webinaire auquel la publication est liee, le cas echeant.",
    )
    id_webinar_publication_types: Mapped[int | None] = mapped_column(
        ForeignKey(
            "webinar_publication_types.id_webinar_publication_types",
            name="fk_publication_workflows_webinar_type",
        ),
        nullable=True,
        comment="Role de la publication pour le webinaire lie : promotion, compte rendu...",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PublicationEvent(Base):
    """Étape du journal de validation ou commentaire sur une publication."""

    __tablename__ = "publication_workflow_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('" + "', '".join(EVENTS_VALIDES) + "')",
            name="publication_workflow_event_kind_valide",
        ),
        Index("ix_publication_workflow_events_publication", "id_publications", "created_at"),
        {
            "comment": (
                "Journal de validation d'une publication : soumissions, "
                "suggestions de correction en commentaire, approbations et publications."
            )
        },
    )

    id_publication_events: Mapped[int] = mapped_column(Integer, primary_key=True)
    id_publications: Mapped[int] = mapped_column(
        ForeignKey("publication_workflows.id_publications", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    id_users_author: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class PublicationDelivery(Base):
    """Résultat de l'envoi d'une publication sur un réseau visé."""

    __tablename__ = "publication_workflow_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "id_publications",
            "platform_code",
            name="uq_publication_workflow_deliveries_publication_platform",
        ),
        CheckConstraint(
            "status_code IN ('" + "', '".join(ENVOI_STATUTS_VALIDES) + "')",
            name="status_code_valide",
        ),
        {
            "comment": (
                "Resultat de l'envoi d'une publication sur chaque reseau vise : "
                "une ligne par publication et par reseau."
            )
        },
    )

    id_publication_deliveries: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant de l'envoi."
    )
    id_publications: Mapped[int] = mapped_column(
        ForeignKey(
            "publication_workflows.id_publications",
            name="fk_publication_workflow_deliveries_publication",
            ondelete="CASCADE",
        ),
        nullable=False,
        comment="Publication envoyee.",
    )
    platform_code: Mapped[str] = mapped_column(
        String(40), nullable=False, comment="Reseau vise (code de social_platforms)."
    )
    status_code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default="pending",
        comment=(
            "pending (pas encore envoyee), sending (envoi en cours), published, failed, "
            "unknown (resultat inconnu : a verifier sur le reseau) ou cancelled."
        ),
    )
    id_social_accounts: Mapped[int | None] = mapped_column(
        ForeignKey(
            "social_accounts.id_social_accounts",
            name="fk_publication_workflow_deliveries_account",
        ),
        nullable=True,
        comment="Compte utilise pour l'envoi.",
    )
    external_post_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, comment="Identifiant de la publication sur le reseau."
    )
    permalink: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Adresse de la publication sur le reseau."
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="Raison du dernier echec, en francais."
    )
    attempts: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        server_default="0",
        comment="Nombre de tentatives d'envoi.",
    )
    last_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="Date de la derniere tentative (UTC)."
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="Date de parution sur le reseau (UTC)."
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Date de creation (UTC).",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )
