"""Ce que la messagerie doit regarder de temps en temps (M5)."""

import logging
import math
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.core.errors import ApiError
from app.core.security import decrypt_token
from app.modules.messages import constants as c
from app.modules.messages import meta
from app.modules.messages.models import Conversation, ConversationMessage
from app.modules.messages.traitement import nommer, traiter_en_attente, valeurs_de_notification
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import FENETRE_BIENTOT_FERMEE, FENETRE_EXPIREE
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.jetons import ID_DETENTEUR_DU_JETON
from app.modules.social_accounts.models import SocialAccount, SocialAccountToken

logger = logging.getLogger(__name__)

# Au-delà, une fenêtre fermée est de l'histoire ancienne : on ne la signale plus.
ANCIENNETE_MAX = timedelta(days=7)
# Préfixe des contacts créés pour les essais : Meta ne les connaît pas.
CONTACT_D_ESSAI = "essai-"


async def clore_les_envois_abandonnes(session: AsyncSession, maintenant: datetime) -> int:
    lignes = await session.execute(
        update(ConversationMessage)
        .where(
            ConversationMessage.send_status == c.EN_COURS,
            ConversationMessage.occurred_at <= maintenant - c.ENVOI_ABANDONNE,
        )
        .values(send_status=c.ECHEC, send_error=meta.INCERTAIN)
        .returning(ConversationMessage.id_conversation_messages)
    )
    return len(lignes.all())


async def signaler_les_fenetres(session: AsyncSession, maintenant: datetime) -> int:
    """Fenêtres bientôt fermées, puis fermées, des messages privés restés sans réponse."""
    seuil = maintenant + timedelta(hours=get_settings().MESSAGING_WINDOW_WARNING_HOURS)
    lignes = (
        await session.execute(
            select(Conversation, SocialPlatform.code)
            .join(
                SocialAccount, SocialAccount.id_social_accounts == Conversation.id_social_accounts
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(
                Conversation.status == c.A_REPONDRE,
                Conversation.window_expires_at <= seuil,
                Conversation.window_expires_at > maintenant - ANCIENNETE_MAX,
            )
            .order_by(Conversation.window_expires_at)
        )
    ).all()
    signales = 0
    for conversation, reseau in lignes:
        fin = conversation.window_expires_at
        assert fin is not None
        fermee = fin <= maintenant
        code = FENETRE_EXPIREE if fermee else FENETRE_BIENTOT_FERMEE
        if await notifications.deja_signale(
            session,
            code,
            id_message_conversations=conversation.id_message_conversations,
            valeur=("window", fin.isoformat()),
        ):
            continue
        valeurs = {
            **valeurs_de_notification(conversation, reseau),
            "window": fin.isoformat(),
        }
        if fermee:
            await notifications.solder(
                session,
                [FENETRE_BIENTOT_FERMEE],
                id_message_conversations=conversation.id_message_conversations,
            )
        else:
            valeurs["hours"] = max(1, math.ceil((fin - maintenant).total_seconds() / 3600))
        signales += bool(
            await notifications.emettre(
                session,
                code,
                valeurs=valeurs,
                id_message_conversations=conversation.id_message_conversations,
            )
        )
    return signales


async def completer_les_noms(session: AsyncSession, limite: int = 20) -> int:
    """Demande à Meta le nom des personnes qui ont écrit en privé. Lecture seule chez Meta.

    À appeler hors de toute écriture en cours : valide après chaque nom, pour ne tenir aucune
    conversation verrouillée pendant l'appel suivant (le webhook doit répondre vite).
    """
    lignes = (
        await session.execute(
            select(Conversation, SocialAccount, SocialPlatform, SocialAccountToken)
            .join(
                SocialAccount, SocialAccount.id_social_accounts == Conversation.id_social_accounts
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .join(
                SocialAccountToken,
                SocialAccountToken.id_social_accounts == ID_DETENTEUR_DU_JETON,
            )
            .where(
                Conversation.channel == c.CANAL_PRIVE,
                Conversation.contact_name.is_(None),
                Conversation.contact_external_id.is_not(None),
                ~Conversation.contact_external_id.startswith(CONTACT_D_ESSAI),
                SocialAccountToken.superseded_at.is_(None),
                SocialAccountToken.revoked_at.is_(None),
            )
            # Les jamais demandés d'abord : un nom que Meta ne donne pas ne bloque personne.
            .order_by(
                Conversation.name_checked_at.asc().nulls_first(),
                Conversation.last_message_at.desc(),
            )
            .limit(limite)
        )
    ).all()
    nommes = 0
    async with httpx.AsyncClient(timeout=meta.DELAI_SECONDES) as client:
        for conversation, compte, reseau, jeton in lignes:
            conversation.name_checked_at = datetime.now(UTC)
            try:
                clair = decrypt_token(jeton.access_token_encrypted)
            except ApiError:
                await session.commit()
                continue
            nom = await meta.nom_du_contact(
                client,
                meta.Compte(
                    reseau=reseau.code,
                    id_externe=compte.account_external_id,
                    jeton=clair,
                    base=(reseau.api_base_url or "https://graph.facebook.com").rstrip("/"),
                    version=(reseau.api_version or "v22.0").strip("/"),
                ),
                conversation.contact_external_id or "",
            )
            if nom:
                await nommer(session, conversation, nom)
                nommes += 1
            await session.commit()
    return nommes


async def completer_les_noms_apres_un_appel() -> None:
    """Après la réponse à Meta : le nom d'un nouveau contact s'affiche sans attendre la veille."""
    try:
        async with SessionFactory() as session:
            await completer_les_noms(session)
    except Exception as erreur:
        logger.error("Noms des contacts non relevés (%s).", type(erreur).__name__)


async def passer(session: AsyncSession, maintenant: datetime | None = None) -> int:
    """Reprend les événements en attente et signale les fenêtres. Ne valide pas.

    Returns:
        Le nombre de fenêtres signalées.
    """
    maintenant = maintenant or datetime.now(UTC)
    await traiter_en_attente(session)
    await clore_les_envois_abandonnes(session, maintenant)
    return await signaler_les_fenetres(session, maintenant)
