"""Langues et types de publication.

Elles vivent dans leur propre module : les prompts les lisent aujourd'hui, la
génération, les webinaires et les newsletters les liront ensuite. En faire la
propriété d'un seul créerait une dépendance de tous vers lui.

Les contraintes et commentaires sont déclarés ici À L'IDENTIQUE de la
migration 0017 : `alembic check` échoue sur le moindre écart.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Identity, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class Language(Base):
    """Langue d'un contenu."""

    __tablename__ = "languages"
    __table_args__ = (
        UniqueConstraint("code", name="uq_languages_code"),
        {"comment": "Langues proposees pour un contenu. Referentiel commun a plusieurs modules."},
    )

    id_languages: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(String(10), comment="Code ISO : fr, en.")
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche.")
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux : la langue n'est plus proposee."
    )
    sort_order: Mapped[int] = mapped_column(Integer, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="Date de creation (UTC)."
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )


class PublicationType(Base):
    """Nature d'une publication à générer."""

    __tablename__ = "publication_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_publication_types_code"),
        {"comment": "Nature d'une publication a generer."},
    )

    id_publication_types: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(120), comment="Libelle affiche.")
    description: Mapped[str | None] = mapped_column(String(300), comment="Aide contextuelle.")
    requires_event_dates: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Vrai : ce type demande une date et des horaires.",
    )
    requires_registration_url: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Vrai : ce type demande un lien d'inscription.",
    )
    expected_fields_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Champs supplementaires attendus pour ce type."
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux : le type n'est plus propose."
    )
    sort_order: Mapped[int] = mapped_column(Integer, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="Date de creation (UTC)."
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )
