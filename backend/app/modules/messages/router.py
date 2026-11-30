"""Routes FastAPI du module Messagerie unifiée & Réponse assistée (module 12)."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse

from app.core.deps import SessionDep
from app.core.pagination import Page, PageParams, page_params
from app.modules.messages import service
from app.modules.messages.schemas import (
    AiDraftGenerateRequest,
    ConversationHistoryItemRead,
    ConversationRead,
    InboxResponse,
    MessagesAnalyticsRead,
    ReplyCreate,
    SyncResultRead,
)
from app.modules.users.deps import CurrentUser

router = APIRouter(prefix="/messages", tags=["messagerie"])

Params = Annotated[PageParams, Depends(page_params)]


@router.get(
    "/conversations",
    response_model=InboxResponse,
    summary="Lister les conversations unifiées et leurs compteurs",
)
async def lister_conversations(
    session: SessionDep,
    _utilisateur: CurrentUser,
    status: str | None = Query(None, description="Filtre statut : all | pending | replied"),
    channel: str | None = Query(None, description="Filtre canal : all | dm | comment | mention"),
    platform: str | None = Query(None, description="Filtre plateforme : all | instagram | facebook"),
    q: str | None = Query(None, description="Recherche par nom de contact ou contenu de message"),
) -> InboxResponse:
    return await service.lister_conversations(
        session,
        status_filter=status,
        channel_filter=channel,
        platform_filter=platform,
        q=q,
    )


@router.post(
    "/conversations/{id_conversation}/view",
    response_model=ConversationRead,
    summary="Marquer une conversation vue en interne (mode discret, sans mark_seen)",
)
async def marquer_vue_interne(
    id_conversation: int,
    session: SessionDep,
    _utilisateur: CurrentUser,
) -> ConversationRead:
    return await service.marquer_vue_interne(session, id_conversation)


@router.post(
    "/conversations/{id_conversation}/reply",
    response_model=ConversationRead,
    summary="Valider et envoyer une réponse humaine (contrôle fenêtre Meta E-03)",
)
async def envoyer_reponse(
    id_conversation: int,
    corps: ReplyCreate,
    session: SessionDep,
    utilisateur: CurrentUser,
) -> ConversationRead:
    return await service.envoyer_reponse(session, id_conversation, corps.body, utilisateur)


@router.post(
    "/conversations/{id_conversation}/ai-draft",
    response_model=ConversationRead,
    summary="Générer à la demande un brouillon IA persisté en base (E-02)",
)
async def generer_brouillon_ia(
    id_conversation: int,
    session: SessionDep,
    utilisateur: CurrentUser,
    corps: AiDraftGenerateRequest | None = None,
) -> ConversationRead:
    model_id = corps.model_id if corps else None
    return await service.generer_brouillon_ia(
        session,
        id_conversation,
        utilisateur,
        model_id=model_id,
    )


@router.post(
    "/simulate-incoming",
    response_model=ConversationRead,
    summary="Simuler un message entrant (Webhook Meta, 0 token consommé)",
)
async def simuler_message_entrant(
    session: SessionDep,
    _utilisateur: CurrentUser,
) -> ConversationRead:
    return await service.simuler_message_entrant(session)


@router.post(
    "/sync",
    response_model=SyncResultRead,
    summary="Synchroniser la boîte de réception avec Meta Graph API",
)
async def synchroniser_meta(
    session: SessionDep,
    _utilisateur: CurrentUser,
) -> SyncResultRead:
    return await service.synchroniser_meta(session)


@router.get(
    "/analytics",
    response_model=MessagesAnalyticsRead,
    summary="Statistiques & Analyse omnicanale (KPIs, coûts IA, plateformes, origines)",
)
async def analytiques(
    session: SessionDep,
    _utilisateur: CurrentUser,
    date_start: date | None = Query(None, description="Date de début (YYYY-MM-DD)"),
    date_end: date | None = Query(None, description="Date de fin (YYYY-MM-DD)"),
    model_id: str | None = Query(None, description="Modèle IA sélectionné pour l'estimation des coûts"),
) -> MessagesAnalyticsRead:
    return await service.calculer_analytiques(
        session,
        date_start=date_start,
        date_end=date_end,
        model_id=model_id,
    )


@router.get(
    "/history",
    response_model=Page[ConversationHistoryItemRead],
    summary="Historique paginé des conversations",
)
async def historique(
    session: SessionDep,
    _utilisateur: CurrentUser,
    params: Params,
) -> Page[ConversationHistoryItemRead]:
    items, total = await service.lister_historique(session, params)
    return Page[ConversationHistoryItemRead].build(items, total, params)


@router.get(
    "/webhook",
    response_class=PlainTextResponse,
    summary="Vérification Webhook Meta (hub.challenge)",
)
async def verifier_webhook_meta(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
) -> PlainTextResponse:
    if hub_mode == "subscribe" and hub_challenge:
        return PlainTextResponse(hub_challenge)
    return PlainTextResponse("OK")


@router.post(
    "/webhook",
    summary="Réception d'un événement Webhook Meta (Messenger / Instagram)",
)
async def recevoir_webhook_meta(
    payload: dict[str, Any],
    session: SessionDep,
) -> dict[str, int | str]:
    created = await service.ingerer_webhook_meta(session, payload)
    return {"status": "ok", "ingested": created}
