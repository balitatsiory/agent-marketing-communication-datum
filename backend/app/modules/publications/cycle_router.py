"""Routes du cycle de vie des publications (lot P2), sous `/publications-v2`.

`/publications` porte la liste (`catalogue_router.py`) ; le cycle garde son préfixe.
`/publications` porte la liste (`catalogue_router.py`), le cycle garde son préfixe.
la connexion, sauf la création.

L'adresse publique des médias se pose ici, d'après le stockage de la requête : le service ne
connaît pas le stockage.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.core.deps import SessionDep
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Stockage, get_stockage
from app.modules.publications import cycle_service as service
from app.modules.publications.constants import DROIT_CREER
from app.modules.publications.cycle_schemas import (
    ApprobationInput,
    CibleUpdate,
    CommentaireInput,
    MotifInput,
    ProgrammationInput,
    PublicationCycleCreate,
    PublicationCycleRead,
    PublicationCycleSummaryRead,
    PublicationCycleUpdate,
    RelanceInput,
)
from app.modules.users.deps import CurrentUser, require
from app.modules.users.models import User

router = APIRouter(prefix="/publications-v2", tags=["publications-v2"])

Params = Annotated[PageParams, Depends(page_params)]
Redacteur = Annotated[User, Depends(require(DROIT_CREER))]
StockageDep = Annotated[Stockage, Depends(get_stockage)]


def _avec_adresses(publication: PublicationCycleRead, stockage: Stockage) -> PublicationCycleRead:
    """Pose l'adresse publique de chaque média."""
    for media in publication.media:
        if media.storage_key:
            media.url = stockage.url_publique(media.storage_key)
    return publication


@router.get("", response_model=Page[PublicationCycleSummaryRead], summary="Lister les publications")
async def lister(
    session: SessionDep,
    utilisateur: CurrentUser,
    params: Params,
    status_code: Annotated[str | None, Query(alias="status")] = None,
    mine: Annotated[
        bool, Query(description="Seulement les publications dont je suis l'auteur.")
    ] = False,
) -> Page[PublicationCycleSummaryRead]:
    return await service.lister(session, utilisateur, params, statut=status_code, miennes=mine)


@router.post(
    "",
    response_model=PublicationCycleRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer une publication (brouillon, ou envoyée à la validation avec `submit`)",
)
async def creer(
    data: PublicationCycleCreate,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(await service.creer(session, data, utilisateur), stockage)


@router.get(
    "/{id_publications}", response_model=PublicationCycleRead, summary="Lire une publication"
)
async def lire(
    id_publications: int,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(await service.lire(session, id_publications, utilisateur), stockage)


@router.patch(
    "/{id_publications}",
    response_model=PublicationCycleRead,
    summary="Modifier titre, format, médias et comptes (brouillon ou publication à corriger)",
)
async def modifier(
    id_publications: int,
    data: PublicationCycleUpdate,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.modifier(session, id_publications, data, utilisateur), stockage
    )


@router.patch(
    "/{id_publications}/targets/{id_publication_targets}",
    response_model=PublicationCycleRead,
    summary="Modifier la légende ou la date d'un compte visé, selon l'étape",
)
async def modifier_cible(
    id_publications: int,
    id_publication_targets: int,
    data: CibleUpdate,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.modifier_cible(
            session, id_publications, id_publication_targets, data, utilisateur
        ),
        stockage,
    )


@router.post(
    "/{id_publications}/submit",
    response_model=PublicationCycleRead,
    summary="Envoyer à la validation (première soumission ou nouvelle soumission après correction)",
)
async def soumettre(
    id_publications: int,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(await service.soumettre(session, id_publications, utilisateur), stockage)


@router.post(
    "/{id_publications}/request-changes",
    response_model=PublicationCycleRead,
    summary="Demander une correction",
)
async def demander_correction(
    id_publications: int,
    data: CommentaireInput,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.demander_correction(session, id_publications, utilisateur, data.comment),
        stockage,
    )


@router.post(
    "/{id_publications}/reject",
    response_model=PublicationCycleRead,
    summary="Refuser une publication en relecture (définitif)",
)
async def refuser(
    id_publications: int,
    data: CommentaireInput,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.refuser(session, id_publications, utilisateur, data.comment), stockage
    )


@router.post(
    "/{id_publications}/approve",
    response_model=PublicationCycleRead,
    summary="Approuver (409 si la publication a changé depuis la lecture)",
)
async def approuver(
    id_publications: int,
    data: ApprobationInput,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.approuver(session, id_publications, utilisateur, data), stockage
    )


@router.post(
    "/{id_publications}/schedule",
    response_model=PublicationCycleRead,
    summary="Programmer à la main une publication approuvée",
)
async def programmer(
    id_publications: int,
    data: ProgrammationInput,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.programmer(session, id_publications, utilisateur, data), stockage
    )


@router.post(
    "/{id_publications}/cancel",
    response_model=PublicationCycleRead,
    summary="Annuler avant l'envoi (définitif)",
)
async def annuler(
    id_publications: int,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
    data: MotifInput | None = None,
) -> PublicationCycleRead:
    motif = data.comment if data else None
    return _avec_adresses(
        await service.annuler(session, id_publications, utilisateur, motif), stockage
    )


@router.post(
    "/{id_publications}/targets/{id_publication_targets}/cancel",
    response_model=PublicationCycleRead,
    summary="Annuler un seul compte avant l'envoi",
)
async def annuler_cible(
    id_publications: int,
    id_publication_targets: int,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
    data: MotifInput | None = None,
) -> PublicationCycleRead:
    motif = data.comment if data else None
    return _avec_adresses(
        await service.annuler_cible(
            session, id_publications, id_publication_targets, utilisateur, motif
        ),
        stockage,
    )


@router.post(
    "/{id_publications}/targets/{id_publication_targets}/retry",
    response_model=PublicationCycleRead,
    summary="Relancer un compte en échec",
)
async def relancer_cible(
    id_publications: int,
    id_publication_targets: int,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
    data: RelanceInput | None = None,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.relancer_cible(
            session, id_publications, id_publication_targets, utilisateur, data or RelanceInput()
        ),
        stockage,
    )


@router.post(
    "/{id_publications}/comments",
    response_model=PublicationCycleRead,
    summary="Ajouter un commentaire au journal",
)
async def commenter(
    id_publications: int,
    data: CommentaireInput,
    session: SessionDep,
    utilisateur: CurrentUser,
    stockage: StockageDep,
) -> PublicationCycleRead:
    return _avec_adresses(
        await service.commenter(session, id_publications, utilisateur, data.comment), stockage
    )
