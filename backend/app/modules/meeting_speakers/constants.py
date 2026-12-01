"""Codes et limites du module Intervenants."""

from enum import StrEnum

# Une personne par ligne : au-delà, la liste d'un webinaire n'est plus lisible.
WEBINAR_SPEAKERS_MAX = 50
# Même plafond que la description d'un média de référence.
DESCRIPTION_MAX = 4000


class SpeakerStatus(StrEnum):
    """Codes de `meeting_speaker_statuses`."""

    CONFIRMED = "confirmed"
    TO_REVIEW = "to_review"
