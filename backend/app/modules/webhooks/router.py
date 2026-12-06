"""Routes publiques appelées par les plateformes. Aucune session : la preuve est la signature."""

import hmac
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Query, Request, status
from fastapi.responses import PlainTextResponse

from app.core.config import get_settings
from app.core.deps import SessionDep
from app.core.errors import ApiError
from app.modules.messages.traitement import traiter_en_attente
from app.modules.messages.veille import completer_les_noms_apres_un_appel
from app.modules.webhooks import service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["webhooks"])

# Meta regroupe jusqu'à 1 000 événements ; au-delà de 2 Mo, ce n'est pas lui.
CORPS_MAX = 2 * 1024 * 1024


def _non_configure() -> ApiError:
    return ApiError(
        "webhook_not_configured",
        "Le webhook Meta n'est pas configuré sur ce serveur.",
        status.HTTP_503_SERVICE_UNAVAILABLE,
    )


@router.get("/meta", response_class=PlainTextResponse, summary="Vérification de l'adresse par Meta")
async def verifier(
    mode: str | None = Query(None, alias="hub.mode"),
    jeton: str | None = Query(None, alias="hub.verify_token"),
    defi: str | None = Query(None, alias="hub.challenge", max_length=200),
) -> PlainTextResponse:
    """Meta présente le jeton choisi dans son tableau de bord ; on renvoie son défi."""
    attendu = get_settings().META_WEBHOOK_VERIFY_TOKEN
    if attendu is None or not attendu.get_secret_value():
        raise _non_configure()
    if (
        mode != "subscribe"
        or defi is None
        or not hmac.compare_digest((jeton or "").encode(), attendu.get_secret_value().encode())
    ):
        raise ApiError("webhook_verification_refused", "Vérification refusée.", 403)
    return PlainTextResponse(defi)


def _trop_volumineux() -> ApiError:
    return ApiError("payload_too_large", "Appel trop volumineux.", 413)


async def _lire_corps(request: Request) -> bytes:
    """Le corps brut, lu par morceaux.

    La route est publique et la signature ne se vérifie qu'après : on s'arrête dès la limite,
    sans attendre d'avoir tout en mémoire (la longueur annoncée peut manquer ou mentir).
    """
    annonce = request.headers.get("content-length", "0")
    if annonce.isdigit() and int(annonce) > CORPS_MAX:
        raise _trop_volumineux()
    corps = bytearray()
    async for morceau in request.stream():
        corps.extend(morceau)
        if len(corps) > CORPS_MAX:
            raise _trop_volumineux()
    return bytes(corps)


@router.post("/meta", summary="Réception des événements Meta (appel signé)")
async def recevoir(
    request: Request, session: SessionDep, taches: BackgroundTasks
) -> dict[str, str]:
    secret = get_settings().META_APP_SECRET
    if secret is None or not secret.get_secret_value():
        raise _non_configure()
    corps = await _lire_corps(request)
    signature = request.headers.get("x-hub-signature-256")
    if not service.signature_valide(corps, signature, secret.get_secret_value()):
        logger.warning("Webhook Meta refusé : signature absente ou fausse.")
        raise ApiError("invalid_signature", "Signature refusée.", 403)
    try:
        charge = json.loads(corps)
    except ValueError as erreur:
        raise ApiError("invalid_payload", "Contenu illisible.", 400) from erreur
    if not isinstance(charge, dict):
        raise ApiError("invalid_payload", "Contenu illisible.", 400)
    ajoutes = await service.enregistrer(session, charge)
    # Gardés d'abord : un traitement en panne ne les perd pas, la veille le reprendra.
    await session.commit()
    if ajoutes:
        try:
            await traiter_en_attente(session)
            await session.commit()
            if get_settings().ENVIRONMENT != "test":
                taches.add_task(completer_les_noms_apres_un_appel)
        except Exception as erreur:
            await session.rollback()
            logger.error("Messagerie : traitement différé (%s).", type(erreur).__name__)
    logger.info("Webhook Meta « %s » : %s événement(s) nouveau(x).", charge.get("object"), ajoutes)
    return {"status": "ok"}
