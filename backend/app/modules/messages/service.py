"""Consulter la messagerie (M2), répondre (M3, M4) et demander un brouillon (M6)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import decrypt_token
from app.modules.ai_models import openrouter_client
from app.modules.ai_models import service as ai_service
from app.modules.messages import constants as c
from app.modules.messages import meta, schemas
from app.modules.messages.models import Conversation, ConversationMessage, MessageAiGeneration
from app.modules.messages.traitement import LIBELLES_RESEAUX, prevenir, recalculer
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import MODELE_IA_INDISPONIBLE
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.jetons import id_detenteur_du_jeton
from app.modules.social_accounts.models import SocialAccount, SocialAccountToken
from app.modules.users.models import User

# En simulation, un texte qui porte ce mot échoue au premier envoi et part à la relance.
MOT_D_ECHEC_SIMULE = "#echec"
_MESSAGES_DU_BROUILLON = 12


def _filtrer(
    requete: Select[Any],
    *,
    statut: str | None,
    canal: str | None,
    reseau: str | None,
    q: str | None,
) -> Select[Any]:
    if statut:
        requete = requete.where(Conversation.status == statut)
    if canal:
        requete = requete.where(Conversation.channel == canal)
    if reseau:
        requete = requete.where(SocialPlatform.code == reseau)
    if q and q.strip():
        motif = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        cite = select(ConversationMessage.id_message_conversations).where(
            ConversationMessage.body.ilike(motif, escape="\\")
        )
        requete = requete.where(
            or_(
                Conversation.contact_name.ilike(motif, escape="\\"),
                Conversation.id_message_conversations.in_(cite),
            )
        )
    return requete


def _avec_compte(*colonnes: Any) -> Select[Any]:
    return (
        select(*colonnes)
        .select_from(Conversation)
        .join(SocialAccount, SocialAccount.id_social_accounts == Conversation.id_social_accounts)
        .join(
            SocialPlatform,
            SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
        )
    )


def _apercu(message: ConversationMessage | None) -> str | None:
    if message is None:
        return None
    if message.deleted_at is not None:
        return "Message retiré"
    if message.body:
        return message.body[:140]
    return "Pièce jointe" if message.attachments_json else None


def _resume(
    conversation: Conversation,
    compte: SocialAccount,
    reseau: str,
    dernier: ConversationMessage | None,
    brouillon: MessageAiGeneration | None = None,
) -> dict[str, Any]:
    return {
        "id": conversation.id_message_conversations,
        "platform": reseau,
        "channel": conversation.channel,
        "status": conversation.status,
        "account_name": compte.account_display_name,
        "contact_name": conversation.contact_name,
        "preview": _apercu(dernier),
        "last_direction": dernier.direction if dernier else None,
        "last_message_at": conversation.last_message_at,
        "window_expires_at": conversation.window_expires_at,
        "viewed": conversation.viewed_at is not None,
        "ai_draft_ready": brouillon is not None and brouillon.status == c.BROUILLON_PRET,
        "ai_tokens": (brouillon.prompt_tokens or 0) + (brouillon.completion_tokens or 0)
        if brouillon
        else 0,
    }


async def _derniers_brouillons(
    session: AsyncSession, identifiants: list[int]
) -> dict[int, MessageAiGeneration]:
    """Le dernier brouillon demandé de chaque fil."""
    lignes = await session.execute(
        select(MessageAiGeneration)
        .where(MessageAiGeneration.id_message_conversations.in_(identifiants))
        .distinct(MessageAiGeneration.id_message_conversations)
        .order_by(
            MessageAiGeneration.id_message_conversations,
            MessageAiGeneration.id_message_ai_generations.desc(),
        )
    )
    return {x.id_message_conversations: x for x in lignes.scalars()}


async def _compteurs(session: AsyncSession) -> schemas.Compteurs:
    lignes = (
        await session.execute(
            _avec_compte(
                Conversation.status, Conversation.channel, SocialPlatform.code, func.count()
            ).group_by(Conversation.status, Conversation.channel, SocialPlatform.code)
        )
    ).all()
    compte: dict[str, int] = dict.fromkeys(schemas.Compteurs.model_fields, 0)
    for statut, canal, reseau, nombre in lignes:
        for cle in ("total", statut, canal, reseau):
            if cle in compte:
                compte[cle] += int(nombre)
    return schemas.Compteurs(**compte)


async def lister(
    session: AsyncSession,
    *,
    statut: str | None = None,
    canal: str | None = None,
    reseau: str | None = None,
    q: str | None = None,
    page: int = 1,
    size: int = 50,
) -> schemas.ConversationsPage:
    filtres: dict[str, str | None] = {"statut": statut, "canal": canal, "reseau": reseau, "q": q}
    total = await session.scalar(_filtrer(_avec_compte(func.count()), **filtres))
    lignes = (
        await session.execute(
            _filtrer(_avec_compte(Conversation, SocialAccount, SocialPlatform.code), **filtres)
            .order_by(
                Conversation.last_message_at.desc(), Conversation.id_message_conversations.desc()
            )
            .offset((page - 1) * size)
            .limit(size)
        )
    ).all()
    identifiants = [ligne[0].id_message_conversations for ligne in lignes]
    derniers = {
        message.id_message_conversations: message
        for message in (
            await session.execute(
                select(ConversationMessage)
                .where(ConversationMessage.id_message_conversations.in_(identifiants))
                .distinct(ConversationMessage.id_message_conversations)
                .order_by(
                    ConversationMessage.id_message_conversations,
                    ConversationMessage.occurred_at.desc(),
                    ConversationMessage.id_conversation_messages.desc(),
                )
            )
        ).scalars()
    }
    brouillons = await _derniers_brouillons(session, identifiants)
    return schemas.ConversationsPage(
        items=[
            schemas.ConversationResume(
                **_resume(
                    conv,
                    compte,
                    code,
                    derniers.get(conv.id_message_conversations),
                    brouillons.get(conv.id_message_conversations),
                )
            )
            for conv, compte, code in lignes
        ],
        total=int(total or 0),
        page=page,
        size=size,
        counts=await _compteurs(session),
        simulation=get_settings().MESSAGING_SIMULATION,
    )


async def _charger(
    session: AsyncSession, id_conversation: int, *, verrou: bool = False
) -> tuple[Conversation, SocialAccount, SocialPlatform]:
    # Relire la base même si l'objet est déjà chargé : un message a pu arriver entre-temps.
    requete = (
        _avec_compte(Conversation, SocialAccount, SocialPlatform)
        .where(Conversation.id_message_conversations == id_conversation)
        .execution_options(populate_existing=True)
    )
    if verrou:
        requete = requete.with_for_update(of=Conversation)
    ligne = (await session.execute(requete)).first()
    if ligne is None:
        raise ApiError("conversation_not_found", "Conversation introuvable.", 404)
    return ligne[0], ligne[1], ligne[2]


async def _messages(session: AsyncSession, id_conversation: int) -> list[ConversationMessage]:
    return list(
        (
            await session.execute(
                select(ConversationMessage)
                .where(ConversationMessage.id_message_conversations == id_conversation)
                .order_by(
                    ConversationMessage.occurred_at, ConversationMessage.id_conversation_messages
                )
            )
        )
        .scalars()
        .all()
    )


async def _jeton(session: AsyncSession, compte: SocialAccount) -> str | None:
    chiffre = await session.scalar(
        select(SocialAccountToken.access_token_encrypted)
        .where(
            SocialAccountToken.id_social_accounts == id_detenteur_du_jeton(compte),
            SocialAccountToken.superseded_at.is_(None),
            SocialAccountToken.revoked_at.is_(None),
        )
        .limit(1)
    )
    return decrypt_token(chiffre) if chiffre else None


async def _empechement(
    session: AsyncSession, conversation: Conversation, compte: SocialAccount
) -> tuple[str, str] | None:
    """(code, phrase) de ce qui empêche de répondre maintenant."""
    fin = conversation.window_expires_at
    if conversation.channel == c.CANAL_PRIVE and (fin is None or fin <= datetime.now(UTC)):
        return (
            "window_closed",
            "La fenêtre de réponse de 24 heures est fermée : Meta n'accepte plus de message "
            "tant que la personne n'a pas réécrit.",
        )
    if compte.deleted_at is not None:
        return "account_unavailable", "Le compte de cette conversation n'est plus raccordé."
    if not get_settings().MESSAGING_SIMULATION and not await _jeton(session, compte):
        return "account_unavailable", "Le compte n'a plus de jeton : reconnectez-le."
    return None


async def _brouillon(
    session: AsyncSession, conversation: Conversation
) -> schemas.BrouillonRead | None:
    dernier = (
        await session.execute(
            select(MessageAiGeneration)
            .where(
                MessageAiGeneration.id_message_conversations
                == conversation.id_message_conversations
            )
            .order_by(MessageAiGeneration.id_message_ai_generations.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if dernier is None:
        return None
    return schemas.BrouillonRead(
        status=dernier.status,
        draft=dernier.draft,
        error_message=dernier.error_message,
        model_id=dernier.model_id,
        total_tokens=(dernier.prompt_tokens or 0) + (dernier.completion_tokens or 0),
        cost_usd=float(dernier.cost_usd or 0),
        created_at=dernier.created_at,
        outdated=bool(
            conversation.last_inbound_at and conversation.last_inbound_at > dernier.created_at
        ),
    )


async def obtenir(session: AsyncSession, id_conversation: int) -> schemas.ConversationRead:
    conversation, compte, reseau = await _charger(session, id_conversation)
    messages = await _messages(session, id_conversation)
    auteurs = {m.id_users_sender for m in messages if m.id_users_sender}
    noms = {
        u.id_users: f"{u.first_name} {u.last_name}".strip()
        for u in (await session.execute(select(User).where(User.id_users.in_(auteurs)))).scalars()
    }
    empechement = await _empechement(session, conversation, compte)
    return schemas.ConversationRead(
        **_resume(
            conversation,
            compte,
            reseau.code,
            messages[-1] if messages else None,
            (await _derniers_brouillons(session, [id_conversation])).get(id_conversation),
        ),
        messages=[
            schemas.MessageRead(
                id=m.id_conversation_messages,
                direction=m.direction,
                author_name=(
                    m.author_name
                    if m.direction == c.ENTRANT
                    else noms.get(m.id_users_sender or 0, compte.account_display_name)
                ),
                body=m.body,
                attachments=[schemas.PieceJointe(**p) for p in m.attachments_json or []],
                send_status=m.send_status,
                send_error=m.send_error,
                simulated=m.simulated,
                occurred_at=m.occurred_at,
                deleted=m.deleted_at is not None,
            )
            for m in messages
        ],
        ai=await _brouillon(session, conversation),
        max_length=c.LONGUEURS_MAX[(reseau.code, conversation.channel)],
        reply_blocked_reason=empechement[1] if empechement else None,
    )


async def marquer_vue(session: AsyncSession, id_conversation: int) -> schemas.ConversationRead:
    """Ouverte dans IAGORA. Rien n'est envoyé au réseau : la personne ne voit pas « vu »."""
    conversation, _, _ = await _charger(session, id_conversation)
    conversation.viewed_at = conversation.viewed_at or datetime.now(UTC)
    await session.flush()
    return await obtenir(session, id_conversation)


async def _verifier_envoi(
    session: AsyncSession,
    conversation: Conversation,
    compte: SocialAccount,
    reseau: str,
    texte: str,
) -> None:
    empechement = await _empechement(session, conversation, compte)
    if empechement:
        raise ApiError(empechement[0], empechement[1], 422)
    maximum = c.LONGUEURS_MAX[(reseau, conversation.channel)]
    if len(texte) > maximum:
        raise ApiError("reply_too_long", f"{maximum} caractères au plus pour cette réponse.", 422)
    en_cours = await session.scalar(
        select(ConversationMessage.id_conversation_messages)
        .where(
            ConversationMessage.id_message_conversations == conversation.id_message_conversations,
            ConversationMessage.send_status == c.EN_COURS,
            ConversationMessage.occurred_at > datetime.now(UTC) - c.ENVOI_ABANDONNE,
        )
        .limit(1)
    )
    if en_cours is not None:
        raise ApiError("send_in_progress", "Une réponse est déjà en cours d'envoi.", 409)


def _apres_la_question(conversation: Conversation) -> datetime:
    """Maintenant, mais jamais avant le message auquel on répond (horloges différentes)."""
    maintenant = datetime.now(UTC)
    if conversation.last_inbound_at is None:
        return maintenant
    return max(maintenant, conversation.last_inbound_at + timedelta(microseconds=1))


async def _expedier(
    session: AsyncSession,
    id_conversation: int,
    message: ConversationMessage,
    *,
    relance: bool = False,
) -> None:
    """Envoie un message noté « en cours » et déjà validé en base, puis note son sort."""
    conversation, compte, reseau = await _charger(session, id_conversation)
    identifiant: str | None = None
    erreur: str | None = None
    if message.simulated:
        if MOT_D_ECHEC_SIMULE in (message.body or "") and not relance:
            erreur = "Échec simulé : rien n'est parti."
        else:
            identifiant = f"simulation:{uuid.uuid4().hex}"
    else:
        cible = meta.Cible(
            canal=conversation.channel,
            fil=conversation.external_thread_id,
            contact=conversation.contact_external_id,
            publication=conversation.external_post_id,
        )
        expediteur = meta.Compte(
            reseau=reseau.code,
            id_externe=compte.account_external_id,
            jeton=await _jeton(session, compte) or "",
            base=(reseau.api_base_url or "https://graph.facebook.com").rstrip("/"),
            version=(reseau.api_version or "v22.0").strip("/"),
        )
        try:
            async with httpx.AsyncClient(timeout=meta.DELAI_SECONDES) as client:
                identifiant = await meta.envoyer(client, expediteur, cible, message.body or "")
        except (meta.EnvoiRefuseError, meta.EnvoiIncertainError) as echec:
            erreur = str(echec)

    # Reverrouiller avant d'écrire : un événement de Meta peut arriver en même temps.
    conversation, _, reseau = await _charger(session, id_conversation, verrou=True)
    if identifiant is None:
        message.send_status = c.ECHEC
        message.send_error = erreur
    else:
        # L'écho de Meta a pu nous devancer : c'est le même message, on garde le nôtre.
        await session.execute(
            delete(ConversationMessage).where(
                ConversationMessage.external_message_id == identifiant,
                ConversationMessage.id_conversation_messages != message.id_conversation_messages,
            )
        )
        message.external_message_id = identifiant
        message.send_status = c.ENVOYE
        message.send_error = None
    await recalculer(session, conversation)
    # Un message arrivé pendant l'envoi reste à traiter, même si l'écho avait soldé les avis.
    if identifiant is not None and conversation.status == c.A_REPONDRE:
        await prevenir(session, conversation, reseau.code)
    await session.commit()


async def repondre(
    session: AsyncSession, id_conversation: int, texte: str, utilisateur: User
) -> schemas.ConversationRead:
    """Envoie une réponse écrite ou relue par une personne.

    Le message est enregistré avant l'appel : un envoi interrompu laisse une trace.
    """
    texte = texte.strip()
    if not texte:
        raise ApiError("validation_error", "La réponse est vide.", 422)
    conversation, compte, reseau = await _charger(session, id_conversation, verrou=True)
    await _verifier_envoi(session, conversation, compte, reseau.code, texte)
    message = ConversationMessage(
        id_message_conversations=id_conversation,
        direction=c.SORTANT,
        body=texte,
        id_users_sender=utilisateur.id_users,
        send_status=c.EN_COURS,
        simulated=get_settings().MESSAGING_SIMULATION,
        occurred_at=_apres_la_question(conversation),
    )
    session.add(message)
    await session.commit()
    await _expedier(session, id_conversation, message)
    return await obtenir(session, id_conversation)


async def relancer(
    session: AsyncSession, id_conversation: int, id_message: int, utilisateur: User
) -> schemas.ConversationRead:
    """Reprend l'envoi d'une réponse qui a échoué."""
    conversation, compte, reseau = await _charger(session, id_conversation, verrou=True)
    message = await session.get(ConversationMessage, id_message)
    if message is None or message.id_message_conversations != id_conversation:
        raise ApiError("message_not_found", "Message introuvable.", 404)
    if message.send_status != c.ECHEC:
        raise ApiError("not_retryable", "Seule une réponse en échec se relance.", 409)
    await _verifier_envoi(session, conversation, compte, reseau.code, message.body or "")
    message.send_status = c.EN_COURS
    message.send_error = None
    message.id_users_sender = utilisateur.id_users
    message.simulated = get_settings().MESSAGING_SIMULATION
    message.occurred_at = _apres_la_question(conversation)
    await session.commit()
    await _expedier(session, id_conversation, message, relance=True)
    return await obtenir(session, id_conversation)


async def proposer_une_reponse(
    session: AsyncSession, id_conversation: int, utilisateur: User
) -> schemas.ConversationRead:
    """Demande un brouillon à un modèle. Il n'est envoyé que si une personne l'envoie."""
    conversation, _, reseau = await _charger(session, id_conversation)
    echanges = [
        (m.direction == c.ENTRANT, m.body)
        for m in await _messages(session, id_conversation)
        if m.body and m.deleted_at is None and m.send_status in (c.RECU, c.ENVOYE)
    ][-_MESSAGES_DU_BROUILLON:]
    if not any(entrant for entrant, _ in echanges):
        raise ApiError("nothing_to_answer", "Aucun message écrit à qui répondre.", 422)
    essai = MessageAiGeneration(
        id_message_conversations=id_conversation,
        id_users_requested=utilisateur.id_users,
        status=c.BROUILLON_PRET,
    )
    try:
        reponse = await ai_service.generer_reponse_message(
            session,
            echanges,
            reseau=LIBELLES_RESEAUX.get(reseau.code, reseau.code),
            publique=conversation.channel != c.CANAL_PRIVE,
            longueur_max=c.LONGUEURS_MAX[(reseau.code, conversation.channel)],
        )
    except ApiError as erreur:
        modele = getattr(erreur, "model_name", None)
        essai.status = c.BROUILLON_ECHOUE
        essai.error_message = erreur.message[:2000]
        session.add(essai)
        if isinstance(erreur, openrouter_client.ModeleMuetError) and modele:
            await notifications.emettre(
                session,
                MODELE_IA_INDISPONIBLE,
                valeurs={"model_name": modele},
                acteur=utilisateur.id_users,
            )
        await session.commit()
        raise
    essai.draft = reponse.texte
    essai.model_id = reponse.model_id
    essai.prompt_tokens = reponse.prompt_tokens
    essai.completion_tokens = reponse.completion_tokens
    essai.cost_usd = Decimal(str(reponse.cost_usd))
    session.add(essai)
    await session.commit()
    return await obtenir(session, id_conversation)
