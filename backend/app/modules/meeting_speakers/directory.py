"""Annuaire des intervenants : chaque personne avec ses webinaires.

Séparé de `service.py` : le module Webinaires appelle ce dernier, qui ne peut
donc pas l'appeler en retour.
"""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import Page, PageParams
from app.core.storage import Stockage
from app.modules.meeting_speakers import service
from app.modules.meeting_speakers.schemas import SpeakerDirectoryItem, SpeakerRead
from app.modules.webinars import service as webinars_service


async def list_directory(
    session: AsyncSession,
    storage: Stockage,
    params: PageParams,
    search: str | None = None,
    status_code: str | None = None,
) -> Page[SpeakerDirectoryItem]:
    speakers, total = await service.list_speakers(session, storage, params, search, status_code)
    return Page[SpeakerDirectoryItem].build(await _with_webinars(session, speakers), total, params)


async def get_directory_item(session: AsyncSession, speaker: SpeakerRead) -> SpeakerDirectoryItem:
    return (await _with_webinars(session, [speaker]))[0]


async def _with_webinars(
    session: AsyncSession, speakers: Sequence[SpeakerRead]
) -> list[SpeakerDirectoryItem]:
    webinars = await webinars_service.list_webinars_by_speaker(
        session, [speaker.id_meeting_speakers for speaker in speakers]
    )
    return [
        SpeakerDirectoryItem(
            **speaker.model_dump(), webinars=webinars.get(speaker.id_meeting_speakers, [])
        )
        for speaker in speakers
    ]
