"""Routes de la messagerie unifiée."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.core.deps import SessionDep
from app.modules.messages import constants as c
from app.modules.messages import schemas, service, statistiques
from app.modules.users.deps import codes_de, require
from app.modules.users.models import User

router = APIRouter(prefix="/messages", tags=["messages"])

Lecteur = Annotated[User, Depends(require(c.DROIT_LIRE))]
Repondant = Annotated[User, Depends(require(c.DROIT_REPONDRE))]


@router.get("/conversations", summary="Conversations, les plus récentes d'abord")
async def lister(
    session: SessionDep,
    _: Lecteur,
    status: Literal["pending", "replied"] | None = None,
    channel: Literal["dm", "comment", "mention"] | None = None,
    platform: Literal["facebook", "instagram"] | None = None,
    q: str | None = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=100),
) -> schemas.ConversationsPage:
    return await service.lister(
        session, statut=status, canal=channel, reseau=platform, q=q, page=page, size=size
    )


@router.get("/conversations/{id_conversation}", summary="Un fil et ses messages")
async def obtenir(
    id_conversation: int, session: SessionDep, _: Lecteur
) -> schemas.ConversationRead:
    return await service.obtenir(session, id_conversation)


@router.post("/conversations/{id_conversation}/view", summary="Noter qu'on a ouvert le fil")
async def marquer_vue(
    id_conversation: int, session: SessionDep, _: Lecteur
) -> schemas.ConversationRead:
    return await service.marquer_vue(session, id_conversation)


@router.post("/conversations/{id_conversation}/reply", summary="Répondre")
async def repondre(
    id_conversation: int,
    donnees: schemas.ReponseSaisie,
    session: SessionDep,
    utilisateur: Repondant,
) -> schemas.ConversationRead:
    return await service.repondre(session, id_conversation, donnees.body, utilisateur)


@router.post(
    "/conversations/{id_conversation}/messages/{id_message}/retry",
    summary="Relancer une réponse en échec",
)
async def relancer(
    id_conversation: int, id_message: int, session: SessionDep, utilisateur: Repondant
) -> schemas.ConversationRead:
    return await service.relancer(session, id_conversation, id_message, utilisateur)


@router.post("/conversations/{id_conversation}/ai-draft", summary="Demander un brouillon à l'IA")
async def proposer(
    id_conversation: int, session: SessionDep, utilisateur: Repondant
) -> schemas.ConversationRead:
    return await service.proposer_une_reponse(session, id_conversation, utilisateur)


@router.get("/analytics", summary="Statistiques de la messagerie sur une période")
async def analyser(
    session: SessionDep,
    _: Lecteur,
    date_start: date | None = None,
    date_end: date | None = None,
) -> schemas.AnalyticsRead:
    debut, fin = statistiques.periode(date_start, date_end)
    return await statistiques.analyser(session, debut, fin)


@router.get("/history", summary="Historique des conversations, paginé")
async def historique(
    session: SessionDep,
    _: Lecteur,
    page: int = Query(1, ge=1),
    size: int = Query(5, ge=1, le=50),
) -> schemas.HistoryPage:
    return await statistiques.historique(session, page=page, size=size)


@router.get("/webhook", summary="Ce qu'il faut renseigner chez Meta")
async def webhook(session: SessionDep, utilisateur: Lecteur) -> schemas.WebhookInfoRead:
    """Le jeton de vérification n'est montré qu'à qui gère les comptes réseaux."""
    droits = await codes_de(session, utilisateur.id_users)
    return await statistiques.webhook(session, voir_le_jeton="manage_social_accounts" in droits)
