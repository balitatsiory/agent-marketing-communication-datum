"""Tables cibles du module Publications (lot P1) : publication, cibles, médias et journaux.

Neuf tables, selon la conception (« Module Publications ») :

- référentiels : `publication_statuses`, `delivery_statuses`, `publication_event_types`,
  `delivery_event_types` ;
- contenu et état : `publications` (le contenu commun), `publication_targets` (un compte visé :
  sa légende, sa date, son statut), `publication_media` (les médias, dans l'ordre du carrousel) ;
- journaux en ajout seul : `history_publications` et `history_publication_targets`. Un
  déclencheur (`refuser_reecriture`, migration 0009) refuse toute modification ou suppression.

Ces tables vivent à côté de `publication_workflows` (modèle `Publication`, module actuel) jusqu'au
lot P5, qui retire l'ancien. Les classes portent donc d'autres noms (`PublicationRecord`, …) : P5
les renommera quand l'ancienne table aura disparu.

Les contraintes et commentaires sont déclarés ici À L'IDENTIQUE de la migration 0021 :
`alembic check` échoue sur le moindre écart. Les noms de clés étrangères sont donnés à la main :
la convention dépasse 63 caractères sur plusieurs tables.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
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
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.referentials import models as _referentiels  # noqa: F401  (table `formats`)


def _pk(commentaire: str = "Identifiant.") -> Mapped[int]:
    return mapped_column(Integer, Identity(always=False), primary_key=True, comment=commentaire)


def _created() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de creation (UTC).",
    )


def _updated() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )


# ---------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------


class PublicationStatus(Base):
    """Statut courant d'une publication entière."""

    __tablename__ = "publication_statuses"
    __table_args__ = (
        UniqueConstraint("code", name="uq_publication_statuses_code"),
        {"comment": "Statuts courants d'une publication entiere. Vocabulaire ferme et affiche."},
    )

    id_publication_statuses: Mapped[int] = _pk()
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(120), comment="Libelle affiche.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class DeliveryStatus(Base):
    """Statut courant d'une cible : une publication sur un compte."""

    __tablename__ = "delivery_statuses"
    __table_args__ = (
        UniqueConstraint("code", name="uq_delivery_statuses_code"),
        {"comment": "Statuts courants d'une cible, c'est-a-dire une publication sur un compte."},
    )

    id_delivery_statuses: Mapped[int] = _pk()
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(120), comment="Libelle affiche.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class PublicationEventType(Base):
    """Vocabulaire du journal de la publication."""

    __tablename__ = "publication_event_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_publication_event_types_code"),
        {"comment": "Vocabulaire du journal de la publication."},
    )

    id_publication_event_types: Mapped[int] = _pk()
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(120), comment="Libelle affiche.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class DeliveryEventType(Base):
    """Vocabulaire du journal d'une cible."""

    __tablename__ = "delivery_event_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_delivery_event_types_code"),
        {"comment": "Vocabulaire du journal d'une cible."},
    )

    id_delivery_event_types: Mapped[int] = _pk()
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(120), comment="Libelle affiche.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


# ---------------------------------------------------------------------------
# Contenu, cibles et médias
# ---------------------------------------------------------------------------


class PublicationRecord(Base):
    """Une publication : le contenu commun à tous les comptes visés."""

    __tablename__ = "publications"
    __table_args__ = (
        Index("ix_publications_status", "id_publication_statuses"),
        {
            "comment": (
                "Contenu commun a tous les comptes vises. Le statut courant est une copie de "
                "la derniere ligne du journal."
            )
        },
    )

    id_publications: Mapped[int] = _pk()
    id_publication_statuses: Mapped[int] = mapped_column(
        ForeignKey("publication_statuses.id_publication_statuses", name="fk_publications_status"),
        comment="Statut courant.",
    )
    id_formats: Mapped[int] = mapped_column(
        ForeignKey("formats.id_formats", name="fk_publications_format"),
        comment="Format de la publication, commun a tous les comptes vises.",
    )
    title: Mapped[str] = mapped_column(String(255), comment="Titre, pour retrouver la publication.")
    id_users_created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id_users", name="fk_publications_author"),
        comment="Auteur de la publication, copie de l'auteur de sa premiere ligne de journal.",
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class PublicationTarget(Base):
    """Un compte visé par une publication : sa légende, sa date et son statut courant."""

    __tablename__ = "publication_targets"
    __table_args__ = (
        UniqueConstraint(
            "id_publications",
            "id_social_accounts",
            name="uq_publication_targets_publication_account",
        ),
        UniqueConstraint("id_social_posts", name="uq_publication_targets_social_post"),
        Index(
            "ix_publication_targets_due",
            "id_delivery_statuses",
            "current_scheduled_at_denormalized",
        ),
        {
            "comment": (
                "Un compte reseau vise par une publication : sa legende, sa date et son "
                "statut courant."
            )
        },
    )

    id_publication_targets: Mapped[int] = _pk()
    id_publications: Mapped[int] = mapped_column(
        ForeignKey("publications.id_publications", name="fk_publication_targets_publication"),
        comment="Publication visee.",
    )
    id_social_accounts: Mapped[int] = mapped_column(
        ForeignKey("social_accounts.id_social_accounts", name="fk_publication_targets_account"),
        comment="Compte reseau vise.",
    )
    id_generation_proposals: Mapped[int | None] = mapped_column(
        ForeignKey(
            "generation_proposals.id_generation_proposals", name="fk_publication_targets_proposal"
        ),
        comment="Texte propose par l'IA dont la legende est tiree, s'il y en a un.",
    )
    description_publication_targets: Mapped[str | None] = mapped_column(
        Text, comment="Legende de ce compte, hashtags compris."
    )
    current_scheduled_at_denormalized: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment=(
            "Date de depart courante (UTC), copie de la derniere programmation du journal. "
            "Exigee a la soumission : un brouillon peut ne pas en avoir encore."
        ),
    )
    id_delivery_statuses: Mapped[int] = mapped_column(
        ForeignKey("delivery_statuses.id_delivery_statuses", name="fk_publication_targets_status"),
        comment="Statut courant de la cible.",
    )
    id_social_posts: Mapped[int | None] = mapped_column(
        ForeignKey("social_posts.id_social_posts", name="fk_publication_targets_post"),
        comment="Post paru sur le reseau, une fois la publication partie.",
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class PublicationMedia(Base):
    """Un média d'une publication, à sa place dans le carrousel."""

    __tablename__ = "publication_media"
    __table_args__ = (
        UniqueConstraint(
            "id_publications", "carousel_position", name="uq_publication_media_position"
        ),
        UniqueConstraint("id_publications", "id_media", name="uq_publication_media_media"),
        CheckConstraint("carousel_position >= 1", name="position_positive"),
        {"comment": "Medias d'une publication, dans l'ordre du carrousel."},
    )

    id_publication_media: Mapped[int] = _pk()
    id_publications: Mapped[int] = mapped_column(
        ForeignKey("publications.id_publications", name="fk_publication_media_publication"),
        comment="Publication.",
    )
    id_media: Mapped[int] = mapped_column(
        ForeignKey("media.id_media", name="fk_publication_media_media"),
        comment="Fichier de la Mediatheque.",
    )
    carousel_position: Mapped[int] = mapped_column(
        SmallInteger, comment="Place dans le carrousel, a partir de 1."
    )


# ---------------------------------------------------------------------------
# Journaux en ajout seul
# ---------------------------------------------------------------------------


class PublicationHistory(Base):
    """Une ligne du journal de la publication. Jamais modifiée, jamais supprimée."""

    __tablename__ = "history_publications"
    __table_args__ = (
        Index("ix_history_publications_publication", "id_publications", "created_at"),
        {
            "comment": (
                "Journal en ajout seul de la publication entiere. Toute modification ou "
                "suppression est refusee par declencheur."
            )
        },
    )

    id_history_publications: Mapped[int] = _pk()
    id_publications: Mapped[int] = mapped_column(
        ForeignKey("publications.id_publications", name="fk_history_publications_publication"),
        comment="Publication concernee.",
    )
    id_publication_event_types: Mapped[int] = mapped_column(
        ForeignKey(
            "publication_event_types.id_publication_event_types",
            name="fk_history_publications_event_type",
        ),
        comment="Ce qui s'est passe.",
    )
    id_publication_statuses: Mapped[int] = mapped_column(
        ForeignKey(
            "publication_statuses.id_publication_statuses", name="fk_history_publications_status"
        ),
        comment="Statut de la publication apres l'evenement.",
    )
    created_at: Mapped[datetime] = _created()
    id_users_changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_history_publications_user"),
        comment="Qui a agi. Vide : le systeme (planificateur, connecteur).",
    )
    commentaires_users: Mapped[str | None] = mapped_column(
        Text, comment="Commentaire saisi (motif d'un retrait, correction demandee, etc.)."
    )


class PublicationTargetHistory(Base):
    """Une ligne du journal d'une cible. Jamais modifiée, jamais supprimée."""

    __tablename__ = "history_publication_targets"
    __table_args__ = (
        Index("ix_history_publication_targets_target", "id_publication_targets", "created_at"),
        {
            "comment": (
                "Journal en ajout seul d'une cible, ecrit surtout par le planificateur. Toute "
                "modification ou suppression est refusee par declencheur."
            )
        },
    )

    id_history_publication_targets: Mapped[int] = _pk()
    id_publication_targets: Mapped[int] = mapped_column(
        ForeignKey("publication_targets.id_publication_targets", name="fk_history_targets_target"),
        comment="Cible concernee.",
    )
    id_delivery_event_types: Mapped[int] = mapped_column(
        ForeignKey(
            "delivery_event_types.id_delivery_event_types", name="fk_history_targets_event_type"
        ),
        comment="Ce qui s'est passe.",
    )
    id_delivery_statuses: Mapped[int] = mapped_column(
        ForeignKey("delivery_statuses.id_delivery_statuses", name="fk_history_targets_status"),
        comment="Statut de la cible apres l'evenement.",
    )
    new_scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Nouvelle date de depart, pour une programmation."
    )
    new_description_publication_targets: Mapped[str | None] = mapped_column(
        Text, comment="Nouvelle legende, pour une modification de la legende."
    )
    created_at: Mapped[datetime] = _created()
    id_users_changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_history_targets_user"),
        comment="Qui a agi. Vide : le systeme (planificateur, connecteur).",
    )
    commentaires_users: Mapped[str | None] = mapped_column(Text, comment="Commentaire saisi.")
    error_message_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Erreur renvoyee par le reseau, telle que recue, pour un echec."
    )
