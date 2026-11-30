"""Formats d'entrée et de sortie du module Intervenants."""

from pydantic import BaseModel, Field


class SpeakerCard(BaseModel):
    """Un intervenant tel qu'une fiche webinaire le montre."""

    id_meeting_speakers: int
    full_name: str
    honorific: str | None
    organizations: list[str]
    roles: list[str]
    status_code: str
    status_label: str
    photo_url: str | None = Field(..., description="`null` tant qu'aucune photo n'est saisie.")


class SpeakerWebinar(BaseModel):
    """Un webinaire auquel une personne a participé."""

    id_webinars: int
    title: str


class SpeakerRead(SpeakerCard):
    """La fiche complète d'une personne."""

    code: str
    name_variants: list[str]
    is_name_partial: bool
    id_media_references: int | None = Field(
        ..., description="Référence qui porte la photo. `null` sans photo en service."
    )
    id_media: int | None


class SpeakerDirectoryItem(SpeakerRead):
    webinars: list[SpeakerWebinar]


class SpeakerPhotoReplace(BaseModel):
    """Photo désignée par son adresse sur le web.

    L'adresse sert à rapatrier le fichier puis n'est pas conservée.
    """

    url: str = Field(min_length=1, max_length=2048)
