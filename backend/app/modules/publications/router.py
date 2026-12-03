"""Routes du module Publications et cycle de validation.

Chaque geste d'écriture exige son droit (PUB-1) :

- rédiger, soumettre : `create_publications` ;
- approuver ou demander une correction : `review_publications` ;
- programmer, lancer maintenant, relancer, importer : `publish_publications` ;
- commenter : `read_publications`.

Les routes ne vérifient que le droit. Les règles qui dépendent de la publication
(auteur, statut, `validate_own_publications`) sont appliquées par le service.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.deps import SessionDep
from app.core.errors import PermissionDeniedError
from app.core.pagination import Page, PageParams, page_params
from app.core.storage import Stockage, get_stockage
from app.modules.publications import service
from app.modules.publications.constants import (
    DROIT_CREER,
    DROIT_LIRE,
    DROIT_PUBLIER,
    DROIT_RELIRE,
)
from app.modules.publications.schemas import (
    ApprovePublicationInput,
    CommentInput,
    PublicationCreate,
    PublicationDetailRead,
    PublicationImportResultRead,
    PublicationOptionsRead,
    PublicationStatsRead,
    PublicationSummaryRead,
    PublicationUpdate,
    SubmitValidationInput,
    ValidatorOptionRead,
    WithdrawInput,
)
from app.modules.users.deps import CurrentUser, codes_de, require
from app.modules.users.models import User

router = APIRouter(prefix="/publications", tags=["publications"])

Params = Annotated[PageParams, Depends(page_params)]
StockageDep = Annotated[Stockage, Depends(get_stockage)]

Redacteur = Annotated[User, Depends(require(DROIT_CREER))]
Relecteur = Annotated[User, Depends(require(DROIT_RELIRE))]
Programmateur = Annotated[User, Depends(require(DROIT_PUBLIER))]
Commentateur = Annotated[User, Depends(require(DROIT_LIRE))]


def _un_des_droits(*codes: str):  # type: ignore[no-untyped-def]
    """Dépendance qui accepte l'un des droits donnés."""

    async def verificateur(session: SessionDep, utilisateur: CurrentUser) -> User:
        if not set(await codes_de(session, utilisateur.id_users)) & set(codes):
            liste = " » ou « ".join(codes)
            raise PermissionDeniedError(f"Ce geste demande le droit « {liste} ».")
        return utilisateur

    return verificateur


# Approuver (relire) ou lancer maintenant une publication prête (programmer).
Approbateur = Annotated[User, Depends(_un_des_droits(DROIT_RELIRE, DROIT_PUBLIER))]
# Modifier le contenu (rédiger) ou seulement la date (programmer).
Modificateur = Annotated[User, Depends(_un_des_droits(DROIT_CREER, DROIT_PUBLIER))]
# Retirer : l'auteur avant l'approbation, ou qui programme. Le service tranche.
Retireur = Annotated[User, Depends(_un_des_droits(DROIT_CREER, DROIT_PUBLIER))]


@router.get(
    "/validators",
    response_model=list[ValidatorOptionRead],
    summary="Lister les validateurs disponibles",
)
async def lister_validateurs(
    session: SessionDep,
    utilisateur: CurrentUser,
) -> list[ValidatorOptionRead]:
    return await service.lister_validateurs(session, utilisateur)


@router.get(
    "/stats",
    response_model=PublicationStatsRead,
    summary="Statistiques globales des publications et date de dernière importation",
)
async def statistiques(
    session: SessionDep,
    _: CurrentUser,
) -> PublicationStatsRead:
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
async def importer(
    session: SessionDep,
    utilisateur: Programmateur,
) -> PublicationImportResultRead:
    return await service.importer_depuis_plateformes(session, utilisateur)


@router.get("", response_model=Page[PublicationSummaryRead], summary="Lister les publications")
async def lister(
    session: SessionDep,
    _: CurrentUser,
    params: Params,
    stockage: StockageDep,
    statuses: list[str] | None = Query(None, alias="status", description="Filtrer par statut(s)."),
    networks: list[str] | None = Query(
        None, alias="network", description="Filtrer par réseau(x)."
    ),
    formats: list[str] | None = Query(None, alias="format", description="Filtrer par format(s)."),
    source: str | None = Query(
        None, description="Filtrer par source (workflow : créées dans IAGORA, cycle, platform)."
    ),
    author: str | None = Query(None, description="Filtrer par auteur ou compte."),
    period: str | None = Query(
        None, description="Fenêtre temporelle (7d, 30d, 90d, 365d, all)."
    ),
    include_withdrawn: bool = Query(
        False, description="Inclure les publications retirées / archivées."
    ),
    q: str | None = Query(None, description="Recherche plein texte."),
    sort: str = Query("recent", description="Tri : recent, views, reactions, comments."),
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


@router.post(
    "",
    response_model=PublicationDetailRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer une publication (brouillon ou envoyée à la validation)",
)
async def creer(
    corps: PublicationCreate,
    session: SessionDep,
    utilisateur: Redacteur,
    reponse: Response,
) -> PublicationDetailRead:
    pub = await service.creer(session, corps, utilisateur)
    reponse.headers["Location"] = f"/api/v1/publications/{pub.id_publications}"
    return pub


@router.get(
    "/{id_publications}",
    response_model=PublicationDetailRead,
    summary="Lire le détail d'une publication et son journal de validation",
)
async def obtenir(
    id_publications: int,
    session: SessionDep,
    utilisateur: CurrentUser,
) -> PublicationDetailRead:
    return await service.obtenir(session, id_publications, utilisateur)


@router.patch(
    "/{id_publications}",
    response_model=PublicationDetailRead,
    summary="Modifier une publication",
)
async def modifier(
    id_publications: int,
    corps: PublicationUpdate,
    session: SessionDep,
    utilisateur: Modificateur,
) -> PublicationDetailRead:
    return await service.modifier(session, id_publications, corps, utilisateur)


@router.post(
    "/{id_publications}/submit",
    response_model=PublicationDetailRead,
    summary="Envoyer ou renvoyer une publication à la validation",
)
async def soumettre(
    id_publications: int,
    session: SessionDep,
    utilisateur: Redacteur,
    corps: SubmitValidationInput | None = None,
) -> PublicationDetailRead:
    payload = corps or SubmitValidationInput()
    return await service.soumettre(
        session,
        id_publications,
        utilisateur,
        id_users_validator=payload.id_users_validator,
        comment=payload.comment,
    )


@router.post(
    "/{id_publications}/request-changes",
    response_model=PublicationDetailRead,
    summary="Suggérer une correction (en commentaire) et notifier l'auteur",
)
async def suggerer_correction(
    id_publications: int,
    corps: CommentInput,
    session: SessionDep,
    utilisateur: Relecteur,
) -> PublicationDetailRead:
    return await service.suggerer_correction(session, id_publications, utilisateur, corps.comment)


@router.post(
    "/{id_publications}/comments",
    response_model=PublicationDetailRead,
    summary="Ajouter un commentaire dans le fil de la publication",
)
async def ajouter_commentaire(
    id_publications: int,
    corps: CommentInput,
    session: SessionDep,
    utilisateur: Commentateur,
) -> PublicationDetailRead:
    return await service.ajouter_commentaire(session, id_publications, utilisateur, corps.comment)


@router.post(
    "/{id_publications}/approve",
    response_model=PublicationDetailRead,
    summary="Approuver, programmer ou confirmer et publier une publication",
)
async def approuver(
    id_publications: int,
    session: SessionDep,
    utilisateur: Approbateur,
    corps: ApprovePublicationInput | None = None,
) -> PublicationDetailRead:
    payload = corps or ApprovePublicationInput()
    return await service.approuver(session, id_publications, utilisateur, payload)


@router.post(
    "/{id_publications}/withdraw",
    response_model=PublicationDetailRead,
    summary="Retirer une publication avant son envoi (définitif)",
)
async def retirer(
    id_publications: int,
    session: SessionDep,
    utilisateur: Retireur,
    corps: WithdrawInput | None = None,
) -> PublicationDetailRead:
    payload = corps or WithdrawInput()
    return await service.retirer(session, id_publications, utilisateur, payload.comment)


@router.post(
    "/{id_publications}/retry",
    response_model=PublicationDetailRead,
    summary="Relancer l'envoi d'une publication dont l'envoi a échoué",
)
async def relancer(
    id_publications: int,
    session: SessionDep,
    utilisateur: Programmateur,
) -> PublicationDetailRead:
    return await service.relancer(session, id_publications, utilisateur)
