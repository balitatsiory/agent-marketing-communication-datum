"""Routes du module Intervenants. Aucune règle métier ici."""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Query

from app.core.deps import SessionDep
from app.core.downloads import HostResolver
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Stockage, get_stockage
from app.modules.media.constants import MANAGE_MEDIA, MANAGE_MEDIA_REFERENCE
from app.modules.media.dependencies import get_host_resolver, get_image_link_transport
from app.modules.meeting_speakers import directory, service
from app.modules.meeting_speakers.constants import SpeakerStatus
from app.modules.meeting_speakers.schemas import (
    SpeakerDirectoryItem,
    SpeakerPhotoReplace,
    SpeakerUpdate,
)
from app.modules.users.deps import CurrentUser, require
from app.modules.users.models import User

router = APIRouter(prefix="/meeting-speakers", tags=["intervenants"])

PaginationDep = Annotated[PageParams, Depends(page_params)]
StorageDep = Annotated[Stockage, Depends(get_stockage)]
ReferenceManager = Annotated[User, Depends(require(MANAGE_MEDIA_REFERENCE))]
MediaManager = Annotated[User, Depends(require(MANAGE_MEDIA))]
ImageLinkTransportDep = Annotated[
    httpx.AsyncBaseTransport | None, Depends(get_image_link_transport)
]
HostResolverDep = Annotated[HostResolver, Depends(get_host_resolver)]


@router.get("", response_model=Page[SpeakerDirectoryItem], summary="Lister les intervenants")
async def list_directory(
    session: SessionDep,
    storage: StorageDep,
    pagination: PaginationDep,
    _: CurrentUser,
    search: Annotated[str | None, Query(alias="q", max_length=200)] = None,
    status_code: Annotated[SpeakerStatus | None, Query(alias="status")] = None,
) -> Page[SpeakerDirectoryItem]:
    return await directory.list_directory(session, storage, pagination, search, status_code)


@router.patch(
    "/{id_meeting_speakers}",
    response_model=SpeakerDirectoryItem,
    summary="Modifier la description d'un intervenant",
    description="Demande le droit « manage_media_reference ».",
)
async def set_description(
    id_meeting_speakers: int,
    body: SpeakerUpdate,
    session: SessionDep,
    storage: StorageDep,
    _: ReferenceManager,
) -> SpeakerDirectoryItem:
    speaker = await service.set_description(session, storage, id_meeting_speakers, body.description)
    return await directory.get_directory_item(session, speaker)


@router.post(
    "/{id_meeting_speakers}/photo",
    response_model=SpeakerDirectoryItem,
    summary="Donner à un intervenant la photo servie à une adresse",
    description=(
        "Le serveur rapatrie l'image, en fait un média et une référence de nature "
        "« personne » ; l'adresse saisie n'est pas conservée. Seules les adresses HTTPS "
        "publiques sont acceptées, sans redirection. Demande les droits "
        "« manage_media_reference » et « manage_media »."
    ),
    responses={
        413: {"description": "Image au-delà de la limite de pixels."},
        415: {"description": "L'adresse ne renvoie pas une image lisible."},
        422: {"description": "Adresse refusée ou injoignable, ou image trop lourde."},
    },
)
async def set_photo(
    id_meeting_speakers: int,
    body: SpeakerPhotoReplace,
    session: SessionDep,
    storage: StorageDep,
    by: ReferenceManager,
    _: MediaManager,
    transport: ImageLinkTransportDep,
    resolve: HostResolverDep,
) -> SpeakerDirectoryItem:
    speaker = await service.set_photo(
        session,
        storage,
        id_meeting_speakers,
        body.url,
        by,
        transport=transport,
        resolve=resolve,
    )
    return await directory.get_directory_item(session, speaker)
