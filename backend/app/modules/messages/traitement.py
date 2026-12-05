"""Des événements reçus aux conversations (M2, M4) et aux notifications (M5).

Un événement est d'abord enregistré (module webhooks), puis traité ici. Un traitement qui
échoue est repris par la veille ; le contenu des messages n'est jamais écrit dans les journaux.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.messages import constants as c
from app.modules.messages import lecture
from app.modules.messages.models import Conversation, ConversationMessage
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import (
    FENETRE_BIENTOT_FERMEE,
    FENETRE_EXPIREE,
    MESSAGE_ENTRANT,
)
from app.modules.notifications.models import NotificationEvent
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import SocialAccount
from app.modules.webhooks.models import WebhookEvent

logger = logging.getLogger(__name__)

_RESEAU_DE = {"page": "facebook", "instagram": "instagram"}
LIBELLES_RESEAUX = {"facebook": "Facebook", "instagram": "Instagram"}
# Se lit après « de », « à » et « avec » dans les phrases des avis.
CONTACT_INCONNU = "quelqu'un"
# Retrait ou correction d'un message pas encore enregistré : à reprendre après lui.
_A_REPRENDRE = "message pas encore reçu"


async def compte_raccorde(
    session: AsyncSession, reseau: str, id_externe: str
) -> SocialAccount | None:
    trouve = await session.execute(
        select(SocialAccount)
        .join(
            SocialPlatform, SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms
        )
        .where(
            SocialPlatform.code == reseau,
            SocialAccount.account_external_id == id_externe,
            SocialAccount.deleted_at.is_(None),
        )
        .order_by(SocialAccount.id_social_accounts)
        .limit(1)
    )
    return trouve.scalar_one_or_none()


async def _fil(
    session: AsyncSession, id_compte: int, evenement: lecture.Evenement, *, creer: bool
) -> Conversation | None:
    cle = (
        Conversation.id_social_accounts == id_compte,
        Conversation.channel == evenement.canal,
        Conversation.external_thread_id == evenement.fil,
    )
    if creer:
        await session.execute(
            insert(Conversation)
            .values(
                id_social_accounts=id_compte,
                channel=evenement.canal,
                external_thread_id=evenement.fil,
                last_message_at=evenement.quand,
            )
            .on_conflict_do_nothing(constraint="uq_message_conversations")
        )
    trouve = await session.execute(
        select(Conversation).where(*cle).with_for_update().execution_options(populate_existing=True)
    )
    return trouve.scalar_one_or_none()


async def _dernier_envoi(session: AsyncSession, id_conversation: int) -> int:
    return int(
        await session.scalar(
            select(func.coalesce(func.max(ConversationMessage.id_conversation_messages), 0)).where(
                ConversationMessage.id_message_conversations == id_conversation,
                ConversationMessage.direction == c.SORTANT,
                ConversationMessage.send_status == c.ENVOYE,
            )
        )
        or 0
    )


async def recalculer(session: AsyncSession, conversation: Conversation) -> None:
    """Le fil attend une réponse si la dernière parole est au contact.

    Répondu : les avis qui demandaient d'agir sont soldés.
    """
    await session.flush()
    entrant, sortant = (
        await session.execute(
            select(
                func.max(
                    case(
                        (
                            ConversationMessage.direction == c.ENTRANT,
                            ConversationMessage.occurred_at,
                        )
                    )
                ),
                func.max(
                    case(
                        (
                            (ConversationMessage.direction == c.SORTANT)
                            & (ConversationMessage.send_status == c.ENVOYE),
                            ConversationMessage.occurred_at,
                        )
                    )
                ),
            ).where(
                ConversationMessage.id_message_conversations
                == conversation.id_message_conversations
            )
        )
    ).one()
    repondu = sortant is not None and (entrant is None or sortant >= entrant)
    conversation.status = c.REPONDUE if repondu else c.A_REPONDRE
    conversation.last_inbound_at = entrant
    conversation.window_expires_at = (
        entrant + c.FENETRE if conversation.channel == c.CANAL_PRIVE and entrant else None
    )
    dernier = max((x for x in (entrant, sortant) if x is not None), default=None)
    if dernier is not None:
        conversation.last_message_at = dernier
    if sortant is not None and conversation.first_replied_at is None:
        conversation.first_replied_at = sortant
    await session.flush()
    if repondu:
        await notifications.solder(
            session,
            [MESSAGE_ENTRANT, FENETRE_BIENTOT_FERMEE, FENETRE_EXPIREE],
            id_message_conversations=conversation.id_message_conversations,
        )


def valeurs_de_notification(conversation: Conversation, reseau: str) -> dict[str, object]:
    return {
        "sender": conversation.contact_name or CONTACT_INCONNU,
        "platform": LIBELLES_RESEAUX.get(reseau, reseau),
    }


async def prevenir(session: AsyncSession, conversation: Conversation, reseau: str) -> None:
    """Un avis par tour de parole : dix messages d'affilée n'en font pas dix."""
    tour = str(await _dernier_envoi(session, conversation.id_message_conversations))
    if await notifications.deja_signale(
        session,
        MESSAGE_ENTRANT,
        id_message_conversations=conversation.id_message_conversations,
        valeur=("tour", tour),
    ):
        return
    await notifications.emettre(
        session,
        MESSAGE_ENTRANT,
        valeurs={**valeurs_de_notification(conversation, reseau), "tour": tour},
        id_message_conversations=conversation.id_message_conversations,
    )


async def nommer(session: AsyncSession, conversation: Conversation, nom: str) -> None:
    """Pose le nom du contact, y compris dans les avis déjà écrits sans lui."""
    conversation.contact_name = nom[:160]
    avis = (
        await session.execute(
            select(NotificationEvent).where(
                NotificationEvent.id_message_conversations == conversation.id_message_conversations
            )
        )
    ).scalars()
    for evenement in avis:
        if evenement.payload_json.get("sender") == CONTACT_INCONNU:
            evenement.payload_json = {**evenement.payload_json, "sender": nom[:160]}
    await session.flush()


async def _retirer_ou_corriger(session: AsyncSession, evenement: lecture.Evenement) -> bool:
    """Faux si le message visé n'est pas enregistré."""
    connu = await session.scalar(
        select(ConversationMessage.id_conversation_messages)
        .where(ConversationMessage.external_message_id == evenement.message_id)
        .limit(1)
    )
    if connu is None:
        return False
    retrait = evenement.action == lecture.RETRAIT
    changements: dict[str, object] = (
        {"body": None, "attachments_json": None, "deleted_at": datetime.now(UTC)}
        if retrait
        else {"body": evenement.texte}
    )
    await session.execute(
        update(ConversationMessage)
        .where(
            ConversationMessage.external_message_id == evenement.message_id,
            ConversationMessage.deleted_at.is_(None),
        )
        .values(**changements)
    )
    return True


async def appliquer(
    session: AsyncSession, compte: SocialAccount, reseau: str, evenement: lecture.Evenement
) -> bool:
    """Porte un événement dans son fil. Sans effet si le message y est déjà.

    Returns:
        Faux pour un retrait ou une correction dont le message n'est pas là.
    """
    if evenement.action != lecture.AJOUT:
        return await _retirer_ou_corriger(session, evenement)
    entrant = evenement.sens == c.ENTRANT
    # Ce que le compte écrit sans qu'on lui ait parlé ne fait pas une conversation.
    creer = entrant or evenement.canal == c.CANAL_PRIVE
    conversation = await _fil(session, compte.id_social_accounts, evenement, creer=creer)
    if conversation is None:
        return True
    ajoute = await session.execute(
        insert(ConversationMessage)
        .values(
            id_message_conversations=conversation.id_message_conversations,
            direction=evenement.sens,
            external_message_id=evenement.message_id,
            author_name=evenement.nom if entrant else None,
            body=evenement.texte,
            attachments_json=[{"type": piece} for piece in evenement.pieces] or None,
            send_status=c.RECU if entrant else c.ENVOYE,
            occurred_at=evenement.quand,
        )
        .on_conflict_do_nothing(
            index_elements=["external_message_id"],
            index_where=ConversationMessage.external_message_id.is_not(None),
        )
        .returning(ConversationMessage.id_conversation_messages)
    )
    if ajoute.first() is None:
        return True
    fin_precedente = conversation.window_expires_at
    if entrant:
        conversation.viewed_at = None
        conversation.contact_external_id = conversation.contact_external_id or evenement.contact
        # Le nom ne vaut que pour la personne du fil : d'autres peuvent y répondre.
        if (
            evenement.nom
            and evenement.contact == conversation.contact_external_id
            and not conversation.contact_name
        ):
            await nommer(session, conversation, evenement.nom)
    elif evenement.canal == c.CANAL_PRIVE:
        conversation.contact_external_id = conversation.contact_external_id or evenement.contact
    conversation.external_post_id = conversation.external_post_id or evenement.publication
    await recalculer(session, conversation)
    if fin_precedente is not None and conversation.window_expires_at != fin_precedente:
        # La fenêtre est repartie : les avis sur l'ancienne ne disent plus vrai.
        await notifications.solder(
            session,
            [FENETRE_BIENTOT_FERMEE, FENETRE_EXPIREE],
            id_message_conversations=conversation.id_message_conversations,
        )
    if entrant and conversation.status == c.A_REPONDRE:
        await prevenir(session, conversation, reseau)
    return True


async def _un_plus_ancien_attend(session: AsyncSession, recu: WebhookEvent) -> bool:
    """Un événement antérieur du même compte, peut-être le message visé, reste à traiter."""
    trouve = await session.scalar(
        select(WebhookEvent.id_webhook_events)
        .where(
            WebhookEvent.id_webhook_events < recu.id_webhook_events,
            WebhookEvent.account_external_id == recu.account_external_id,
            WebhookEvent.processed_at.is_(None),
            WebhookEvent.attempts < c.ESSAIS_MAX,
        )
        .limit(1)
    )
    return trouve is not None


async def _traiter(session: AsyncSession, recu: WebhookEvent) -> str | None:
    """Traite un événement ; renvoie pourquoi il a été laissé de côté, le cas échéant."""
    reseau = _RESEAU_DE.get(recu.object_type)
    if reseau is None or recu.account_external_id is None:
        return None
    evenement = lecture.lire(
        recu.object_type, recu.account_external_id, recu.payload_json, recu.received_at
    )
    if evenement is None:
        return None
    compte = await compte_raccorde(session, reseau, recu.account_external_id)
    if compte is None:
        return "compte non raccordé"
    if await appliquer(session, compte, reseau, evenement):
        return None
    if await _un_plus_ancien_attend(session, recu):
        return _A_REPRENDRE
    return "message inconnu"


async def traiter_en_attente(session: AsyncSession, limite: int = 200, *, apres: int = 0) -> int:
    """Traite les événements pas encore traités. Ne valide pas la transaction.

    Chacun dans son point de reprise : un événement illisible n'emporte pas les autres.

    Args:
        apres: ne traiter que les événements enregistrés après celui-ci.

    Returns:
        Le nombre d'événements traités sans erreur.
    """
    attente = (
        (
            await session.execute(
                select(WebhookEvent)
                .where(
                    WebhookEvent.processed_at.is_(None),
                    WebhookEvent.attempts < c.ESSAIS_MAX,
                    WebhookEvent.id_webhook_events > apres,
                )
                .order_by(WebhookEvent.id_webhook_events)
                .limit(limite)
                .with_for_update(skip_locked=True)
            )
        )
        .scalars()
        .all()
    )
    traites = 0
    for recu in attente:
        identifiant = recu.id_webhook_events
        try:
            async with session.begin_nested():
                motif = await _traiter(session, recu)
                if motif != _A_REPRENDRE:
                    recu.processed_at = datetime.now(UTC)
                recu.processing_error = motif
            traites += motif != _A_REPRENDRE
        except Exception as erreur:
            # Le type d'erreur seulement : son message peut citer le contenu reçu.
            logger.error("Événement %s non traité : %s.", identifiant, type(erreur).__name__)
            await session.refresh(recu)
            recu.attempts += 1
            recu.processing_error = type(erreur).__name__
            await session.flush()
    return traites
