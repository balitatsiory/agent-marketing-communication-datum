"""Langues et types de publication.

Elles vivent dans leur propre module : les prompts les lisent aujourd'hui, la
génération, les webinaires et les newsletters les liront ensuite. En faire la
propriété d'un seul créerait une dépendance de tous vers lui.

Les contraintes et commentaires sont déclarés ici À L'IDENTIQUE de la
migration 0017 : `alembic check` échoue sur le moindre écart.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Integer,
    SmallInteger,
    String,
    UniqueConstraint,
    func,
    text,
)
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


class Format(Base):
    """Format de publication : ses bornes de médias et le visuel qu'il demande."""

    __tablename__ = "formats"
    __table_args__ = (
        UniqueConstraint("code", name="uq_formats_code"),
        CheckConstraint("min_media_count >= 0", name="min_media_count_positif"),
        CheckConstraint("max_media_count >= min_media_count", name="bornes_ordonnees"),
        {
            "comment": (
                "Formats de publication et leurs bornes de medias. Un format se desactive, il "
                "ne se supprime pas : les publications passees le referencent."
            )
        },
    )

    id_formats: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(30), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(100), comment="Libelle affiche.")
    min_media_count: Mapped[int] = mapped_column(
        SmallInteger, comment="Nombre minimal de medias. 0 : un texte seul."
    )
    max_media_count: Mapped[int] = mapped_column(
        SmallInteger, comment="Nombre maximal de medias, le meme sur tous les reseaux."
    )
    accepted_media_kinds_json: Mapped[list[str]] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        comment="Natures de fichier acceptees : image, video, document. Vide : aucun media.",
    )
    hint: Mapped[str | None] = mapped_column(
        String(80), comment="Contrainte affichee sous le nom du format."
    )
    image_aspect_ratio: Mapped[str | None] = mapped_column(
        String(10), comment="Rapport demande au modele pour le visuel : 4:5, 1:1, 9:16, 16:9."
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux : le format n'est plus propose."
    )
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="Date de creation (UTC)."
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )


class SocialPlatformFormat(Base):
    """Un format qu'un réseau accepte."""

    __tablename__ = "social_platform_formats"
    __table_args__ = (
        UniqueConstraint(
            "id_social_platforms", "id_formats", name="uq_social_platform_formats_platform_format"
        ),
        CheckConstraint(
            "format_duration_hours IS NULL OR format_duration_hours > 0", name="duree_positive"
        ),
        {"comment": "Formats que chaque reseau accepte. Sert a griser un reseau avant l'erreur."},
    )

    id_social_platform_formats: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_social_platforms: Mapped[int] = mapped_column(
        ForeignKey(
            "social_platforms.id_social_platforms", name="fk_social_platform_formats_platform"
        ),
        comment="Reseau.",
    )
    id_formats: Mapped[int] = mapped_column(
        ForeignKey("formats.id_formats", name="fk_social_platform_formats_format"),
        comment="Format accepte par ce reseau.",
    )
    format_duration_hours: Mapped[int | None] = mapped_column(
        SmallInteger,
        comment="Duree de vie du format sur ce reseau, en heures (une story : 24).",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="Date de creation (UTC)."
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )
