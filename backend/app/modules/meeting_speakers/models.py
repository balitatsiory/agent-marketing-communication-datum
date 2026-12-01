"""Tables du module Intervenants.

`meeting_speaker_statuses` et `meeting_speakers`. Le rattachement aux webinaires
(`webinar_meeting_speakers`) vit dans le module Webinaires.

Les contraintes et commentaires sont déclarés ici À L'IDENTIQUE des migrations
0014 et 0015 (description) : `alembic check` échoue sur le moindre écart. Seuls
les déclencheurs `updated_at` vivent uniquement dans la migration.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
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


def _timestamp(comment: str) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), comment=comment)


def _text_list(comment: str) -> Mapped[list[str]]:
    return mapped_column(JSONB, server_default=text("'[]'::jsonb"), comment=comment)


class MeetingSpeakerStatus(Base):
    """Fiabilité d'une personne relevée."""

    __tablename__ = "meeting_speaker_statuses"
    __table_args__ = (
        UniqueConstraint("code", name="uq_meeting_speaker_statuses_code"),
        {
            "comment": (
                "Fiabilite d'un intervenant : confirme, ou a valider apres un releve automatique."
            )
        },
    )

    id_meeting_speaker_statuses: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche dans l'interface.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _timestamp("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _timestamp("Date de derniere modification (UTC).")


class MeetingSpeaker(Base):
    """Une personne intervenue dans un événement."""

    __tablename__ = "meeting_speakers"
    __table_args__ = (
        UniqueConstraint("code", name="uq_meeting_speakers_code"),
        UniqueConstraint("id_media_references", name="uq_meeting_speakers_id_media_references"),
        {"comment": "Personnes intervenues dans les evenements de Datum Academy."},
    )

    id_meeting_speakers: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant de l'intervenant."
    )
    id_meeting_speaker_statuses: Mapped[int] = mapped_column(
        ForeignKey(
            "meeting_speaker_statuses.id_meeting_speaker_statuses",
            name="fk_meeting_speakers_status",
        ),
        comment="Fiabilite.",
    )
    code: Mapped[str] = mapped_column(
        String(120),
        comment="Identifiant stable, lisible : un nouvel import retrouve la personne par lui.",
    )
    full_name: Mapped[str] = mapped_column(String(160), comment="Nom affiche.")
    honorific: Mapped[str | None] = mapped_column(String(20), comment="Civilite : Pr, Dr.")
    organizations_json: Mapped[list[str]] = _text_list("Organisations citees (liste de textes).")
    roles_json: Mapped[list[str]] = _text_list("Fonctions citees (liste de textes).")
    name_variants_json: Mapped[list[str]] = _text_list(
        "Autres ecritures du nom relevees (liste de textes)."
    )
    is_name_partial: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Vrai quand seul le nom de famille ou le prenom est connu.",
    )
    id_media_references: Mapped[int | None] = mapped_column(
        ForeignKey(
            "media_references.id_media_references",
            name="fk_meeting_speakers_id_media_references_media_references",
            ondelete="SET NULL",
        ),
        comment="Photo : reference media de nature personne. Vide tant qu'aucune n'est saisie.",
    )
    import_details_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Origine du releve et webinaires deja rattaches par l'import."
    )
    created_at: Mapped[datetime] = _timestamp("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _timestamp("Date de derniere modification (UTC).")
    description: Mapped[str | None] = mapped_column(
        Text, comment="Presentation de la personne, saisie a l'ecran. L'import ne l'ecrit pas."
    )
