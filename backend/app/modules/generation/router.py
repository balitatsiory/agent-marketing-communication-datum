"""Routes du module Génération de contenu.

Générer demande le droit de rédiger des publications (décision D5). Chaque route
agit sur une demande : rien n'est généré « dans le vide », tout se retrouve dans
l'historique.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import SessionDep
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Stockage, get_stockage
from app.modules.generation import service
from app.modules.generation.constants import CREATE_PUBLICATIONS
from app.modules.generation.schemas import (
    GenerationOptionsRead,
    GenerationRequestCreate,
    GenerationRequestRead,
    GenerationRequestSummaryRead,
    GenerationRequestUpdate,
    ProposalUpdate,
    PublicationFromRequestInput,
    RunDetailRead,
    VisualGenerationInput,
    VisualImportInput,
    VisualPreviewRead,
)
from app.modules.users.deps import require
from app.modules.users.models import User

router = APIRouter(prefix="/generation", tags=["generation"])

Redacteur = Annotated[User, Depends(require(CREATE_PUBLICATIONS))]
StockageDep = Annotated[Stockage, Depends(get_stockage)]
Params = Annotated[PageParams, Depends(page_params)]


@router.get("/options", response_model=GenerationOptionsRead, summary="Listes de choix")
async def obtenir_options(session: SessionDep, _: Redacteur) -> GenerationOptionsRead:
    return await service.obtenir_options(session)


@router.post(
    "/requests",
    response_model=GenerationRequestRead,
    status_code=status.HTTP_201_CREATED,
    summary="Ouvrir une demande de génération",
)
async def creer_demande(
    corps: GenerationRequestCreate,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
    reponse: Response,
) -> GenerationRequestRead:
    cree = await service.creer_demande(session, utilisateur, corps, stockage)
    reponse.headers["Location"] = f"/api/v1/generation/requests/{cree.id_generation_requests}"
    return cree


@router.get(
    "/requests",
    response_model=Page[GenerationRequestSummaryRead],
    summary="Historique des générations",
)
async def lister_demandes(
    session: SessionDep,
    utilisateur: Redacteur,
    params: Params,
    scope: str = Query("mine", pattern="^(mine|all)$", description="mine ou all."),
    statut: str | None = Query(None, alias="status", pattern="^(in_progress|completed)$"),
    q: str | None = Query(None, max_length=200, description="Cherche dans le sujet."),
    format_code: str | None = Query(None, alias="format", max_length=40),
) -> Page[GenerationRequestSummaryRead]:
    return await service.lister_demandes(
        session,
        utilisateur,
        params,
        toutes=scope == "all",
        statut=statut,
        recherche=q,
        format_code=format_code,
    )


@router.get(
    "/requests/{id_demande}",
    response_model=GenerationRequestRead,
    summary="Une demande avec ses textes, ses visuels et ses essais",
)
async def obtenir_demande(
    id_demande: int, session: SessionDep, utilisateur: Redacteur, stockage: StockageDep
) -> GenerationRequestRead:
    return await service.obtenir_demande(session, id_demande, utilisateur, stockage)


@router.patch(
    "/requests/{id_demande}",
    response_model=GenerationRequestRead,
    summary="Écrire le brief et l'étape atteinte",
)
async def modifier_demande(
    id_demande: int,
    corps: GenerationRequestUpdate,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> GenerationRequestRead:
    return await service.modifier_demande(session, id_demande, utilisateur, corps, stockage)


@router.delete(
    "/requests/{id_demande}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Retirer une demande de l'historique",
)
async def archiver_demande(id_demande: int, session: SessionDep, utilisateur: Redacteur) -> None:
    await service.archiver_demande(session, id_demande, utilisateur)


@router.post(
    "/requests/{id_demande}/texts",
    response_model=GenerationRequestRead,
    summary="Générer un lot de textes",
)
async def generer_textes(
    id_demande: int, session: SessionDep, utilisateur: Redacteur, stockage: StockageDep
) -> GenerationRequestRead:
    return await service.generer_textes(session, id_demande, utilisateur, stockage)


@router.post(
    "/requests/{id_demande}/visuals/preview",
    response_model=VisualPreviewRead,
    summary="Voir le prompt d'une génération de visuel, sans l'appeler",
)
async def apercu_visuel(
    id_demande: int,
    corps: VisualGenerationInput,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> VisualPreviewRead:
    return await service.apercu_visuel(session, id_demande, utilisateur, corps, stockage)


@router.post(
    "/requests/{id_demande}/visuals",
    response_model=GenerationRequestRead,
    summary="Générer des visuels, ou retoucher l'un d'eux",
)
async def generer_visuels(
    id_demande: int,
    corps: VisualGenerationInput,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> GenerationRequestRead:
    return await service.generer_visuels(session, id_demande, utilisateur, corps, stockage)


@router.post(
    "/requests/{id_demande}/visuals/import",
    response_model=GenerationRequestRead,
    summary="Utiliser un fichier de la Médiathèque comme visuel",
)
async def importer_visuel(
    id_demande: int,
    corps: VisualImportInput,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> GenerationRequestRead:
    return await service.importer_visuel(session, id_demande, utilisateur, corps.id_media, stockage)


@router.post(
    "/visuals/{id_visuel}/select",
    response_model=GenerationRequestRead,
    summary="Retenir ce visuel pour la publication",
)
async def retenir_visuel(
    id_visuel: int, session: SessionDep, utilisateur: Redacteur, stockage: StockageDep
) -> GenerationRequestRead:
    return await service.retenir_visuel(session, id_visuel, utilisateur, stockage)


@router.patch(
    "/proposals/{id_proposition}",
    response_model=GenerationRequestRead,
    summary="Corriger un texte ou le retenir pour son réseau",
)
async def modifier_proposition(
    id_proposition: int,
    corps: ProposalUpdate,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> GenerationRequestRead:
    return await service.modifier_proposition(session, id_proposition, utilisateur, corps, stockage)


@router.post(
    "/proposals/{id_proposition}/copy-to-all",
    response_model=GenerationRequestRead,
    summary="Reprendre ce texte pour les autres réseaux",
)
async def copier_proposition_partout(
    id_proposition: int, session: SessionDep, utilisateur: Redacteur, stockage: StockageDep
) -> GenerationRequestRead:
    return await service.copier_proposition_partout(session, id_proposition, utilisateur, stockage)


@router.post(
    "/requests/{id_demande}/publication",
    response_model=GenerationRequestRead,
    summary="Créer la publication à partir des textes et du visuel retenus",
)
async def creer_publication(
    id_demande: int,
    corps: PublicationFromRequestInput,
    session: SessionDep,
    utilisateur: Redacteur,
    stockage: StockageDep,
) -> GenerationRequestRead:
    return await service.creer_publication(session, id_demande, utilisateur, corps, stockage)


@router.get(
    "/runs/{id_essai}",
    response_model=RunDetailRead,
    summary="Un essai avec les prompts tels qu'envoyés",
)
async def obtenir_essai(
    id_essai: int, session: SessionDep, utilisateur: Redacteur
) -> RunDetailRead:
    return await service.obtenir_essai(session, id_essai, utilisateur)
