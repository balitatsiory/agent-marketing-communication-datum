"""Schémas d'échange du cycle de vie des publications (lot P2)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

# Nombre maximal de comptes visés par une publication.
MAX_CIBLES = 10


class CibleCreate(BaseModel):
    """Un compte visé à la création : sa légende et sa date de départ."""

    model_config = ConfigDict(str_strip_whitespace=True)

    id_social_accounts: int
    description: str | None = Field(default=None, max_length=63_206)
    scheduled_at: datetime | None = Field(
        default=None, description="Date de départ souhaitée (UTC). Exigée à la soumission."
    )
    id_generation_proposals: int | None = Field(
        default=None, description="Texte proposé par l'IA dont la légende est tirée."
    )


class PublicationCycleCreate(BaseModel):
    """Création d'une publication : brouillon, ou soumise tout de suite."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=255)
    format_code: str = Field(min_length=1, max_length=30)
    media_ids: list[int] = Field(
        default_factory=list, max_length=20, description="Fichiers de la Médiathèque, dans l'ordre."
    )
    targets: list[CibleCreate] = Field(min_length=1, max_length=MAX_CIBLES)
    submit: bool = Field(default=False, description="Vrai : envoyée à la validation tout de suite.")
    id_webinars: int | None = Field(
        default=None, description="Webinaire auquel rattacher la publication (W3)."
    )
    webinar_role_code: str | None = Field(default=None, max_length=40)


class PublicationCycleUpdate(BaseModel):
    """Modification du contenu d'un brouillon ou d'une publication à corriger.

    Un champ absent reste tel quel. `targets`, présent, remplace la liste des comptes visés :
    un compte retiré de la liste est annulé, un compte nouveau est ajouté.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=255)
    format_code: str | None = Field(default=None, min_length=1, max_length=30)
    media_ids: list[int] | None = Field(default=None, max_length=20)
    targets: list[CibleCreate] | None = Field(default=None, min_length=1, max_length=MAX_CIBLES)


class CibleUpdate(BaseModel):
    """Légende ou date d'un compte visé, selon l'étape de la publication."""

    model_config = ConfigDict(str_strip_whitespace=True)

    description: str | None = Field(default=None, max_length=63_206)
    scheduled_at: datetime | None = None


class ApprobationInput(BaseModel):
    """Approbation : la version lue par le relecteur, pour détecter une modification entre-temps."""

    version: int = Field(ge=0, description="Version de la publication lue par le relecteur.")
    comment: str | None = Field(default=None, max_length=2000)


class CommentaireInput(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)

    model_config = ConfigDict(str_strip_whitespace=True)


class MotifInput(BaseModel):
    """Motif facultatif d'une annulation."""

    comment: str | None = Field(default=None, max_length=2000)

    model_config = ConfigDict(str_strip_whitespace=True)


class RelanceInput(BaseModel):
    scheduled_at: datetime | None = Field(
        default=None, description="Nouvelle date de départ. Vide : maintenant."
    )


class ProgrammationInput(BaseModel):
    """Programmation à la main d'une publication approuvée sans date à venir."""

    scheduled_at: datetime | None = Field(
        default=None,
        description="Date commune à tous les comptes. Vide : celle déjà posée sur chaque compte.",
    )


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


class AuteurRead(BaseModel):
    id_users: int
    name: str


class EvenementRead(BaseModel):
    """Une ligne de journal, de la publication ou d'une cible."""

    id: int
    event_code: str
    event_label: str
    status_code: str
    status_label: str
    created_at: datetime
    author: AuteurRead | None = Field(
        description="Vide : aucune personne (planificateur ou réseau)."
    )
    comment: str | None = None
    new_scheduled_at: datetime | None = None
    new_description: str | None = None
    error: dict[str, object] | None = None


class CibleRead(BaseModel):
    id_publication_targets: int
    id_social_accounts: int
    account_name: str
    platform_code: str
    platform_label: str
    status_code: str
    status_label: str
    description: str | None
    scheduled_at: datetime | None
    id_generation_proposals: int | None
    id_social_posts: int | None
    events: list[EvenementRead]


class MediaRead(BaseModel):
    id_media: int
    name: str
    kind: str
    position: int
    url: str | None = Field(
        default=None, description="Adresse de lecture, posée par la route d'après le stockage."
    )
    storage_key: str | None = Field(default=None, exclude=True)


class PublicationCycleSummaryRead(BaseModel):
    id_publications: int
    title: str
    format_code: str
    status_code: str
    status_label: str
    author: AuteurRead
    platform_codes: list[str]
    first_scheduled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PublicationCycleRead(PublicationCycleSummaryRead):
    version: int = Field(description="À renvoyer à l'approbation (verrou optimiste).")
    targets: list[CibleRead]
    media: list[MediaRead]
    events: list[EvenementRead]
    allowed_actions: list[str]
    sending_enabled: bool = Field(
        default=False,
        description="Faux : même programmée, la publication ne part pas toute seule.",
    )
