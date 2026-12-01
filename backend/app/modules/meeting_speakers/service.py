"""Règles métier des intervenants : lecture, photo, reprise d'une personne."""

import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.downloads import HostResolver, resolve_host
from app.core.errors import ApiError, NotFoundError
from app.core.pagination import PageParams
from app.core.storage import Stockage
from app.modules.media import service as media_service
from app.modules.media.constants import PERSON_NATURE_CODE
from app.modules.meeting_speakers.models import MeetingSpeaker, MeetingSpeakerStatus
from app.modules.meeting_speakers.schemas import SpeakerCard, SpeakerRead
from app.modules.users.models import User

logger = logging.getLogger(__name__)

# `media_references.label` est plus court que le nom d'une personne.
REFERENCE_LABEL_MAX = 120


class SaveOutcome(StrEnum):
    CREATED = "created"
    UPDATED = "updated"
    UNCHANGED = "unchanged"


@dataclass(frozen=True)
class SpeakerData:
    """Ce qu'un relevé sait d'une personne. La photo n'en fait jamais partie."""

    code: str
    full_name: str
    honorific: str | None
    organizations: list[str]
    roles: list[str]
    name_variants: list[str]
    is_name_partial: bool
    status_code: str


async def list_speakers(
    session: AsyncSession,
    storage: Stockage,
    params: PageParams,
    search: str | None = None,
    status_code: str | None = None,
) -> tuple[list[SpeakerRead], int]:
    """Une page de personnes, par ordre alphabétique."""
    conditions = []
    if search and search.strip():
        pattern = f"%{_escape_like(search.strip())}%"
        conditions.append(
            or_(
                MeetingSpeaker.full_name.ilike(pattern, escape="\\"),
                MeetingSpeaker.code.ilike(pattern, escape="\\"),
            )
        )
    if status_code:
        conditions.append(
            MeetingSpeaker.id_meeting_speaker_statuses
            == select(MeetingSpeakerStatus.id_meeting_speaker_statuses)
            .where(MeetingSpeakerStatus.code == status_code)
            .scalar_subquery()
        )
    total = (
        await session.execute(select(func.count()).select_from(MeetingSpeaker).where(*conditions))
    ).scalar_one()
    speakers = (
        await session.execute(
            select(MeetingSpeaker)
            .where(*conditions)
            .order_by(func.lower(MeetingSpeaker.full_name), MeetingSpeaker.id_meeting_speakers)
            .offset(params.offset)
            .limit(params.size)
        )
    ).scalars()
    return await _read_speakers(session, storage, speakers.all()), total


async def get_speaker(
    session: AsyncSession, storage: Stockage, id_meeting_speakers: int
) -> SpeakerRead:
    """Fiche d'une personne.

    Raises:
        NotFoundError: personne inconnue.
    """
    speaker = await _load(session, id_meeting_speakers)
    return (await _read_speakers(session, storage, [speaker]))[0]


async def list_cards(
    session: AsyncSession, storage: Stockage, speaker_ids: Collection[int]
) -> dict[int, SpeakerCard]:
    """Vignettes des personnes demandées, indexées par identifiant."""
    if not speaker_ids:
        return {}
    speakers = (
        await session.execute(
            select(MeetingSpeaker).where(MeetingSpeaker.id_meeting_speakers.in_(speaker_ids))
        )
    ).scalars()
    return {
        read.id_meeting_speakers: SpeakerCard.model_validate(read.model_dump())
        for read in await _read_speakers(session, storage, speakers.all())
    }


async def check_speaker_ids(session: AsyncSession, speaker_ids: Collection[int]) -> None:
    """Refuse un identifiant qui ne désigne personne.

    Raises:
        ApiError: `unknown_speaker`.
    """
    if not speaker_ids:
        return
    known = set(
        (
            await session.execute(
                select(MeetingSpeaker.id_meeting_speakers).where(
                    MeetingSpeaker.id_meeting_speakers.in_(speaker_ids)
                )
            )
        ).scalars()
    )
    unknown = sorted(set(speaker_ids) - known)
    if unknown:
        raise ApiError(
            "unknown_speaker",
            f"Intervenant inconnu : {', '.join(str(i) for i in unknown)}.",
            422,
        )


async def set_photo(
    session: AsyncSession,
    storage: Stockage,
    id_meeting_speakers: int,
    url: str,
    by: User,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    resolve: HostResolver = resolve_host,
) -> SpeakerRead:
    """Rapatrie l'image servie à cette adresse et en fait la photo de la personne.

    La première photo crée une référence de nature « personne » ; les suivantes
    remplacent son image. Une référence retirée à l'écran n'est pas ressuscitée :
    une nouvelle prend sa place.

    Raises:
        NotFoundError: personne inconnue.
        ApiError: adresse refusée ou injoignable, fichier qui n'est pas une image.
    """
    # Verrou : deux saisies simultanées ne doivent pas créer deux références.
    speaker = await _load(session, id_meeting_speakers, lock=True)
    current = speaker.id_media_references
    if current is not None and await media_service.list_reference_images(
        session, storage, [current]
    ):
        await media_service.replace_reference_image(
            session, storage, current, url, by, transport=transport, resolve=resolve
        )
    else:
        reference = await media_service.create_reference_from_url(
            session,
            storage,
            url,
            PERSON_NATURE_CODE,
            speaker.full_name[:REFERENCE_LABEL_MAX],
            by,
            transport=transport,
            resolve=resolve,
        )
        speaker.id_media_references = reference.id_media_references
        await session.flush()
    logger.info("Photo de l'intervenant %s enregistrée", id_meeting_speakers)
    return (await _read_speakers(session, storage, [speaker]))[0]


async def set_description(
    session: AsyncSession, storage: Stockage, id_meeting_speakers: int, description: str | None
) -> SpeakerRead:
    """Enregistre la présentation d'une personne. Un texte vide l'efface.

    Raises:
        NotFoundError: personne inconnue.
    """
    speaker = await _load(session, id_meeting_speakers)
    speaker.description = description or None
    await session.flush()
    logger.info("Description de l'intervenant %s enregistrée", id_meeting_speakers)
    return (await _read_speakers(session, storage, [speaker]))[0]


async def save_imported_speaker(
    session: AsyncSession, data: SpeakerData, details: dict[str, Any]
) -> tuple[int, SaveOutcome]:
    """Crée la personne, ou met sa fiche à jour d'après le relevé.

    Retrouvée par son code : rejouer un import ne la double pas. La photo et la
    description ne sont jamais touchées.
    """
    id_status = (
        await session.execute(
            select(MeetingSpeakerStatus.id_meeting_speaker_statuses).where(
                MeetingSpeakerStatus.code == data.status_code
            )
        )
    ).scalar_one()
    values: dict[str, Any] = {
        "id_meeting_speaker_statuses": id_status,
        "full_name": data.full_name,
        "honorific": data.honorific,
        "organizations_json": data.organizations,
        "roles_json": data.roles,
        "name_variants_json": data.name_variants,
        "is_name_partial": data.is_name_partial,
    }
    speaker = (
        await session.execute(select(MeetingSpeaker).where(MeetingSpeaker.code == data.code))
    ).scalar_one_or_none()
    if speaker is None:
        speaker = MeetingSpeaker(code=data.code, import_details_json=details, **values)
        session.add(speaker)
        await session.flush()
        return speaker.id_meeting_speakers, SaveOutcome.CREATED

    merged = {**(speaker.import_details_json or {}), **details}
    changed = [name for name, value in values.items() if getattr(speaker, name) != value]
    for name in changed:
        setattr(speaker, name, values[name])
    if merged != speaker.import_details_json:
        speaker.import_details_json = merged
    await session.flush()
    outcome = SaveOutcome.UPDATED if changed else SaveOutcome.UNCHANGED
    return speaker.id_meeting_speakers, outcome


async def get_import_details(session: AsyncSession, id_meeting_speakers: int) -> dict[str, Any]:
    """Ce que les imports ont noté sur une personne.

    Raises:
        NotFoundError: personne inconnue.
    """
    return dict((await _load(session, id_meeting_speakers)).import_details_json or {})


async def set_import_details(
    session: AsyncSession, id_meeting_speakers: int, details: dict[str, Any]
) -> None:
    """Remplace ces notes.

    Raises:
        NotFoundError: personne inconnue.
    """
    speaker = await _load(session, id_meeting_speakers)
    speaker.import_details_json = details
    await session.flush()


async def _load(
    session: AsyncSession, id_meeting_speakers: int, lock: bool = False
) -> MeetingSpeaker:
    query = select(MeetingSpeaker).where(MeetingSpeaker.id_meeting_speakers == id_meeting_speakers)
    if lock:
        query = query.with_for_update(key_share=True)
    speaker = (await session.execute(query)).scalar_one_or_none()
    if speaker is None:
        raise NotFoundError("Intervenant introuvable.")
    return speaker


async def _read_speakers(
    session: AsyncSession, storage: Stockage, speakers: Sequence[MeetingSpeaker]
) -> list[SpeakerRead]:
    """Compose les lectures avec leur état et leur photo, en deux requêtes."""
    if not speakers:
        return []
    statuses = {
        status.id_meeting_speaker_statuses: status
        for status in (await session.execute(select(MeetingSpeakerStatus))).scalars()
    }
    images = await media_service.list_reference_images(
        session,
        storage,
        [s.id_media_references for s in speakers if s.id_media_references is not None],
    )
    reads = []
    for speaker in speakers:
        status = statuses[speaker.id_meeting_speaker_statuses]
        id_reference = speaker.id_media_references
        image = images.get(id_reference) if id_reference is not None else None
        reads.append(
            SpeakerRead(
                id_meeting_speakers=speaker.id_meeting_speakers,
                code=speaker.code,
                description=speaker.description,
                full_name=speaker.full_name,
                honorific=speaker.honorific,
                organizations=speaker.organizations_json,
                roles=speaker.roles_json,
                name_variants=speaker.name_variants_json,
                is_name_partial=speaker.is_name_partial,
                status_code=status.code,
                status_label=status.label,
                id_media_references=id_reference if image else None,
                id_media=image.id_media if image else None,
                photo_url=image.url if image else None,
            )
        )
    return reads


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
