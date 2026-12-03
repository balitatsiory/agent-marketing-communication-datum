"""Routes de la liste générale des publications, sous `/publications`.

Le cycle de vie (création, validation, programmation, envoi) est sous `/publications-v2`
(`cycle_router.py`).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.deps import SessionDep
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Stockage, get_stockage
from app.modules.publications import catalogue as service
from app.modules.publications.catalogue_schemas import (
    PublicationImportResultRead,
    PublicationOptionsRead,
    PublicationStatsRead,
    PublicationSummaryRead,
)
from app.modules.publications.constants import DROIT_CREER, DROIT_RELIRE
from app.modules.users.deps import CurrentUser, require
from app.modules.users.models import User

router = APIRouter(prefix="/publications", tags=["publications"])

Params = Annotated[PageParams, Depends(page_params)]
StockageDep = Annotated[Stockage, Depends(get_stockage)]
Redacteur = Annotated[User, Depends(require(DROIT_CREER))]
Importateur = Annotated[User, Depends(require(DROIT_RELIRE))]


@router.get(
    "/stats",
    response_model=PublicationStatsRead,
    summary="Statistiques globales des publications et date de dernière importation",
)
async def statistiques(session: SessionDep, _: CurrentUser) -> PublicationStatsRead:
    return await service.statistiques(session)


@router.get(
    "/options",
    response_model=PublicationOptionsRead,
    summary="Réseaux raccordés, webinaires et rôles proposés à l'écran de rédaction",
)
async def options(session: SessionDep, _: Redacteur) -> PublicationOptionsRead:
    return await service.options(session)


@router.post(
    "/import",
    response_model=PublicationImportResultRead,
    summary="Importer les publications depuis tous les comptes connectés (Facebook, Instagram)",
)
async def importer(session: SessionDep, utilisateur: Importateur) -> PublicationImportResultRead:
    return await service.importer_depuis_plateformes(session, utilisateur)


@router.get("", response_model=Page[PublicationSummaryRead], summary="Lister les publications")
async def lister(
    session: SessionDep,
    _: CurrentUser,
    params: Params,
    stockage: StockageDep,
    statuses: Annotated[
        list[str] | None, Query(alias="status", description="Filtrer par statut(s).")
    ] = None,
    networks: Annotated[
        list[str] | None, Query(alias="network", description="Filtrer par réseau(x).")
    ] = None,
    formats: Annotated[
        list[str] | None, Query(alias="format", description="Filtrer par format(s).")
    ] = None,
    source: Annotated[
        str | None,
        Query(description="Filtrer par origine : cycle (créées dans IAGORA) ou platform."),
    ] = None,
    author: Annotated[str | None, Query(description="Filtrer par auteur ou compte.")] = None,
    period: Annotated[
        str | None, Query(description="Fenêtre temporelle (7d, 30d, 90d, 365d, all).")
    ] = None,
    include_withdrawn: Annotated[
        bool, Query(description="Inclure les publications retirées ou annulées.")
    ] = False,
    q: Annotated[str | None, Query(description="Recherche plein texte.")] = None,
    sort: Annotated[str, Query(description="Tri : recent, views, reactions, comments.")] = "recent",
) -> Page[PublicationSummaryRead]:
    items, total = await service.lister(
        session,
        params,
        statuses=statuses,
        networks=networks,
        formats=formats,
        source=source,
        author=author,
        period=period,
        include_withdrawn=include_withdrawn,
        q=q,
        sort=sort,
    )
    for item in items:
        if item.media_storage_key and not item.media_url:
            url = stockage.url_publique(item.media_storage_key)
            item.media_url = url
            if not item.thumbnail_url:
                item.thumbnail_url = url
    return Page[PublicationSummaryRead].build(items, total, params)
