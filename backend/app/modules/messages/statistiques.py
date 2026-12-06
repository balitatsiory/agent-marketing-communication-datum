"""Statistiques, historique et réglage du webhook de la messagerie."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, extract, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.modules.messages import constants as c
from app.modules.messages import schemas
from app.modules.messages.models import Conversation, ConversationMessage, MessageAiGeneration
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import SocialAccount
from app.modules.users.models import User
from app.modules.webhooks.models import WebhookEvent

JOURS_MAX = 366
CHEMIN_WEBHOOK = "/api/v1/webhooks/meta"


def periode(debut: date | None, fin: date | None) -> tuple[date, date]:
    """Les 30 derniers jours si rien n'est demandé.

    Raises:
        ApiError: dates inversées, ou période de plus d'un an.
    """
    fin = fin or datetime.now(UTC).date()
    debut = debut or fin - timedelta(days=29)
    if debut > fin:
        raise ApiError("validation_error", "La date de début suit la date de fin.", 422)
    if (fin - debut).days >= JOURS_MAX:
        raise ApiError("validation_error", "La période ne peut pas dépasser un an.", 422)
    return debut, fin


def _bornes(debut: date, fin: date) -> tuple[datetime, datetime]:
    de = datetime.combine(debut, time.min, tzinfo=UTC)
    return de, datetime.combine(fin + timedelta(days=1), time.min, tzinfo=UTC)


async def analyser(session: AsyncSession, debut: date, fin: date) -> schemas.AnalyticsRead:
    de, a = _bornes(debut, fin)
    maintenant = datetime.now(UTC)

    jour = func.date(func.timezone("UTC", ConversationMessage.occurred_at))
    par_jour = (
        await session.execute(
            select(jour, ConversationMessage.direction, func.count())
            .where(
                ConversationMessage.occurred_at >= de,
                ConversationMessage.occurred_at < a,
                or_(
                    ConversationMessage.direction == c.ENTRANT,
                    ConversationMessage.send_status == c.ENVOYE,
                ),
            )
            .group_by(jour, ConversationMessage.direction)
        )
    ).all()
    recus: dict[date, int] = {}
    envoyes: dict[date, int] = {}
    for quand, sens, nombre in par_jour:
        (recus if sens == c.ENTRANT else envoyes)[quand] = int(nombre)
    jours = [debut + timedelta(days=i) for i in range((fin - debut).days + 1)]

    echecs = int(
        await session.scalar(
            select(func.count()).where(
                ConversationMessage.direction == c.SORTANT,
                ConversationMessage.send_status == c.ECHEC,
                ConversationMessage.occurred_at >= de,
                ConversationMessage.occurred_at < a,
            )
        )
        or 0
    )

    ouvertes = (
        await session.execute(
            select(
                SocialPlatform.code,
                Conversation.channel,
                func.count(),
                func.count(Conversation.first_replied_at),
            )
            .select_from(Conversation)
            .join(
                SocialAccount, SocialAccount.id_social_accounts == Conversation.id_social_accounts
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(Conversation.created_at >= de, Conversation.created_at < a)
            .group_by(SocialPlatform.code, Conversation.channel)
        )
    ).all()
    par_reseau = dict.fromkeys(c.RESEAUX, 0)
    par_canal = dict.fromkeys(c.CANAUX, 0)
    total_ouvertes = total_repondues = 0
    for reseau, canal, nombre, repondues in ouvertes:
        par_reseau[reseau] = par_reseau.get(reseau, 0) + int(nombre)
        par_canal[canal] += int(nombre)
        total_ouvertes += int(nombre)
        total_repondues += int(repondues)

    en_attente = int(
        await session.scalar(select(func.count()).where(Conversation.status == c.A_REPONDRE)) or 0
    )

    premier_recu = (
        select(
            ConversationMessage.id_message_conversations.label("fil"),
            func.min(ConversationMessage.occurred_at).label("premier"),
        )
        .where(ConversationMessage.direction == c.ENTRANT)
        .group_by(ConversationMessage.id_message_conversations)
        .subquery()
    )
    delai = await session.scalar(
        select(
            func.avg(extract("epoch", Conversation.first_replied_at - premier_recu.c.premier)) / 60
        )
        .select_from(Conversation)
        .join(premier_recu, premier_recu.c.fil == Conversation.id_message_conversations)
        .where(
            Conversation.created_at >= de,
            Conversation.created_at < a,
            Conversation.first_replied_at.is_not(None),
            Conversation.first_replied_at >= premier_recu.c.premier,
        )
    )

    expirees = int(
        await session.scalar(
            select(func.count()).where(
                Conversation.channel == c.CANAL_PRIVE,
                Conversation.status == c.A_REPONDRE,
                Conversation.window_expires_at < maintenant,
                Conversation.window_expires_at >= de,
                Conversation.window_expires_at < a,
            )
        )
        or 0
    )

    ia = (
        await session.execute(
            select(
                MessageAiGeneration.status,
                func.count(),
                func.coalesce(func.sum(MessageAiGeneration.prompt_tokens), 0),
                func.coalesce(func.sum(MessageAiGeneration.completion_tokens), 0),
                func.coalesce(func.sum(MessageAiGeneration.cost_usd), 0),
            )
            .where(MessageAiGeneration.created_at >= de, MessageAiGeneration.created_at < a)
            .group_by(MessageAiGeneration.status)
        )
    ).all()
    redigees = refusees = jetons = 0
    cout = 0.0
    for etat, nombre, entree, sortie, prix in ia:
        if etat == c.BROUILLON_PRET:
            redigees += int(nombre)
        else:
            refusees += int(nombre)
        jetons += int(entree or 0) + int(sortie or 0)
        cout += float(prix or 0)
    modeles = (
        await session.execute(
            select(MessageAiGeneration.model_id, func.count())
            .where(
                MessageAiGeneration.created_at >= de,
                MessageAiGeneration.created_at < a,
                MessageAiGeneration.status == c.BROUILLON_PRET,
                MessageAiGeneration.model_id.is_not(None),
            )
            .group_by(MessageAiGeneration.model_id)
            .order_by(func.count().desc())
        )
    ).all()

    return schemas.AnalyticsRead(
        date_start=debut,
        date_end=fin,
        received_count=sum(recus.values()),
        sent_count=sum(envoyes.values()),
        failed_count=echecs,
        opened_count=total_ouvertes,
        replied_count=total_repondues,
        reply_rate_pct=round(100 * total_repondues / total_ouvertes, 1) if total_ouvertes else None,
        pending_count=en_attente,
        avg_first_reply_minutes=round(float(delai), 1) if delai is not None else None,
        expired_unanswered_count=expirees,
        ai=schemas.AnalyticsAi(
            generated_count=redigees,
            failed_count=refusees,
            total_tokens=jetons,
            avg_tokens=round(jetons / (redigees + refusees)) if redigees + refusees else 0,
            total_cost_usd=round(cout, 6),
            avg_cost_usd=round(cout / redigees, 6) if redigees else 0.0,
            models=[schemas.AnalyticsModel(model_id=m, count=int(n)) for m, n in modeles if m],
        ),
        daily=schemas.AnalyticsDaily(
            labels=[j.isoformat() for j in jours],
            received=[recus.get(j, 0) for j in jours],
            sent=[envoyes.get(j, 0) for j in jours],
        ),
        by_platform=par_reseau,
        by_channel=par_canal,
    )


async def historique(session: AsyncSession, *, page: int, size: int) -> schemas.HistoryPage:
    total = int(await session.scalar(select(func.count()).select_from(Conversation)) or 0)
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
            .order_by(
                Conversation.last_message_at.desc(), Conversation.id_message_conversations.desc()
            )
            .offset((page - 1) * size)
            .limit(size)
        )
    ).all()
    ids = [conversation.id_message_conversations for conversation, _ in lignes]

    def premiers(sens: str, ordre: Any, *conditions: Any) -> Select[Any]:
        return (
            select(ConversationMessage)
            .where(
                ConversationMessage.id_message_conversations.in_(ids),
                ConversationMessage.direction == sens,
                ConversationMessage.deleted_at.is_(None),
                ConversationMessage.body.is_not(None),
                *conditions,
            )
            .distinct(ConversationMessage.id_message_conversations)
            .order_by(ConversationMessage.id_message_conversations, ordre)
        )

    recus = {
        m.id_message_conversations: m
        for m in (
            await session.execute(premiers(c.ENTRANT, ConversationMessage.occurred_at.asc()))
        ).scalars()
    }
    envoyes = {
        m.id_message_conversations: m
        for m in (
            await session.execute(
                premiers(
                    c.SORTANT,
                    ConversationMessage.occurred_at.desc(),
                    ConversationMessage.send_status == c.ENVOYE,
                )
            )
        ).scalars()
    }
    auteurs = {m.id_users_sender for m in envoyes.values() if m.id_users_sender}
    noms = {
        u.id_users: f"{u.first_name} {u.last_name}".strip()
        for u in (await session.execute(select(User).where(User.id_users.in_(auteurs)))).scalars()
    }
    items = []
    for conversation, reseau in lignes:
        identifiant = conversation.id_message_conversations
        dernier = envoyes.get(identifiant)
        items.append(
            schemas.HistoryRow(
                id=identifiant,
                platform=reseau,
                channel=conversation.channel,
                status=conversation.status,
                contact_name=conversation.contact_name,
                handled_by=noms.get(dernier.id_users_sender or 0) if dernier else None,
                first_received=(recus[identifiant].body or "")[:300]
                if identifiant in recus
                else None,
                last_sent=(dernier.body or "")[:300] if dernier else None,
                last_message_at=conversation.last_message_at,
            )
        )
    return schemas.HistoryPage(items=items, total=total, page=page, size=size)


async def webhook(session: AsyncSession, *, voir_le_jeton: bool) -> schemas.WebhookInfoRead:
    """Ce qu'il faut renseigner chez Meta, et si Meta appelle bien."""
    reglages = get_settings()
    adresse = reglages.PUBLIC_APP_URL.rstrip("/") + CHEMIN_WEBHOOK
    jeton = reglages.META_WEBHOOK_VERIFY_TOKEN
    configure = jeton is not None and bool(jeton.get_secret_value())
    maintenant = datetime.now(UTC)
    dernier, recents, en_attente = (
        await session.execute(
            select(
                func.max(WebhookEvent.received_at),
                func.count().filter(WebhookEvent.received_at >= maintenant - timedelta(hours=24)),
                func.count().filter(WebhookEvent.processed_at.is_(None)),
            )
        )
    ).one()
    return schemas.WebhookInfoRead(
        callback_url=adresse,
        is_public=adresse.startswith("https://")
        and not any(x in adresse for x in ("localhost", "127.0.0.1")),
        verify_token_configured=configure,
        verify_token=jeton.get_secret_value() if configure and voir_le_jeton and jeton else None,
        can_see_verify_token=voir_le_jeton,
        app_secret_configured=bool(
            reglages.META_APP_SECRET and reglages.META_APP_SECRET.get_secret_value()
        ),
        fields_page=list(c.CHAMPS_PAGE),
        fields_instagram=list(c.CHAMPS_INSTAGRAM),
        permissions=[
            schemas.WebhookPermissions(topic=sujet, permissions=list(droits))
            for sujet, droits in c.DROITS_DU_JETON
        ],
        subscribe_command=c.COMMANDE_ABONNEMENT,
        simulation=reglages.MESSAGING_SIMULATION,
        last_event_at=dernier,
        events_24h=int(recents or 0),
        events_unprocessed=int(en_attente or 0),
    )
