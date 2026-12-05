"""Logique métier du module Notifications (module 04, lot NT2).

Écriture : `emettre` enregistre un événement et une ligne par destinataire, dans la transaction
de l'appelant ; `solder` marque lues les alertes d'un objet traité (la notification suit
l'objet). Aucune des deux ne valide la transaction.

Lecture : le titre, le texte et le bouton sont calculés depuis le type et les valeurs de
l'événement ; rien n'est stocké. La liste d'une personne reste de quelques centaines de lignes :
filtres et recherche portent sur le texte produit, ici.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.core.pagination import PageParams
from app.modules.messages.models import Conversation
from app.modules.notifications import textes
from app.modules.notifications.constants import (
    PRIORITE_CRITIQUE,
    PRIORITE_INFO,
    SOURCE_INTERNAL,
    SOURCE_PLATFORM,
    TYPE_ANCIENNE,
)
from app.modules.notifications.models import (
    Notification,
    NotificationAudience,
    NotificationEvent,
    NotificationEventType,
    NotificationPriority,
    NotificationView,
)
from app.modules.notifications.schemas import (
    NotificationRead,
    NotificationStatsRead,
    NotificationTypeRead,
)
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.constants import DROIT_RELIRE, DROIT_VALIDER_LES_SIENNES
from app.modules.social_accounts.models import SocialAccount
from app.modules.users.models import Permission, User, UserPermission

# Les liens qu'un événement peut porter, du plus précis au plus général.
_LIENS = (
    ("id_publications", "publication_cycle"),
    ("id_social_accounts", "social_account"),
    ("id_webinars", "webinar"),
    ("id_newsletter_sends", "newsletter_send"),
    ("id_message_conversations", "message_conversation"),
)


# ---------------------------------------------------------------------------
# Émission
# ---------------------------------------------------------------------------


async def _actifs(session: AsyncSession, *conditions: Any) -> list[int]:
    return list(
        (
            await session.execute(
                select(User.id_users)
                .where(User.deleted_at.is_(None), User.is_active.is_(True), *conditions)
                .order_by(User.id_users)
            )
        )
        .scalars()
        .all()
    )


def _titulaires(code: str | None = None, id_permissions: int | None = None) -> Any:
    requete = select(UserPermission.id_users)
    if id_permissions is not None:
        return requete.where(
            UserPermission.id_permissions == id_permissions, UserPermission.deleted_at.is_(None)
        )
    return requete.join(
        Permission, Permission.id_permissions == UserPermission.id_permissions
    ).where(Permission.code == code, UserPermission.deleted_at.is_(None))


async def _destinataires(
    session: AsyncSession,
    type_: NotificationEventType,
    audience: str,
    *,
    acteur: int | None,
    auteur: int | None,
    concerne: int | None,
) -> list[int]:
    """Les comptes actifs que l'événement concerne (module 04, § 2.2 ; D18, D33)."""
    if type_.id_permissions is not None:
        return await _actifs(
            session, User.id_users.in_(_titulaires(id_permissions=type_.id_permissions))
        )
    if audience == "all_users":
        # D33 : la personne qui a agi reçoit aussi l'information.
        return await _actifs(session)
    if audience in ("author", "subject_user"):
        personne = concerne if audience == "subject_user" else (auteur or acteur)
        return await _actifs(session, User.id_users == personne) if personne else []
    relecteurs = User.id_users.in_(_titulaires(DROIT_RELIRE))
    if audience != "validators":
        return await _actifs(session, relecteurs)
    autres = [relecteurs] if auteur is None else [relecteurs, User.id_users != auteur]
    trouves = await _actifs(session, *autres)
    if trouves or auteur is None or auteur != acteur:
        return trouves
    # Équipe d'une personne : l'auteur relit lui-même s'il en a le droit.
    return await _actifs(
        session,
        User.id_users == auteur,
        relecteurs,
        User.id_users.in_(_titulaires(DROIT_VALIDER_LES_SIENNES)),
    )


async def emettre(
    session: AsyncSession,
    code: str,
    *,
    valeurs: Mapping[str, object],
    acteur: int | None = None,
    auteur: int | None = None,
    concerne: int | None = None,
    id_webinars: int | None = None,
    id_publications: int | None = None,
    id_publication_targets: int | None = None,
    id_social_accounts: int | None = None,
    id_newsletter_sends: int | None = None,
    id_message_conversations: int | None = None,
) -> int:
    """Enregistre un événement et prévient ses destinataires. Renvoie leur nombre.

    Un type inactif n'émet rien : il le sera quand son module le branchera.

    Raises:
        ValueError: type inconnu.
        textes.ValeursManquantesError: la phrase du type n'a pas toutes ses valeurs.
    """
    ligne = (
        await session.execute(
            select(NotificationEventType, NotificationAudience.code)
            .join(
                NotificationAudience,
                NotificationAudience.id_notification_audiences
                == NotificationEventType.id_notification_audiences,
            )
            .where(NotificationEventType.code == code)
        )
    ).first()
    if ligne is None:
        raise ValueError(f"Type de notification inconnu : {code}.")
    type_, audience = ligne
    if not type_.is_active:
        return 0
    # Avant tout : jamais de texte à trous, même s'il n'y a personne à prévenir.
    textes.texte(type_.message_template, valeurs)
    destinataires = await _destinataires(
        session, type_, audience, acteur=acteur, auteur=auteur, concerne=concerne
    )
    if not destinataires:
        return 0
    evenement = NotificationEvent(
        id_notification_event_types=type_.id_notification_event_types,
        id_users_actor=acteur,
        id_webinars=id_webinars,
        id_publications=id_publications,
        id_publication_targets=id_publication_targets,
        id_social_accounts=id_social_accounts,
        id_newsletter_sends=id_newsletter_sends,
        id_message_conversations=id_message_conversations,
        payload_json=dict(valeurs),
    )
    session.add(evenement)
    await session.flush()
    session.add_all(
        Notification(id_notification_events=evenement.id_notification_events, id_users=destinataire)
        for destinataire in destinataires
    )
    await session.flush()
    return len(destinataires)


async def _marquer_lues(
    session: AsyncSession, identifiants: Sequence[int], *, sauf_archivees: bool = False
) -> int:
    """Marque lues ces notifications. Renvoie le nombre de lignes écrites.

    Args:
        sauf_archivees: ne rien écrire sur une notification archivée entre-temps.
    """
    if not identifiants:
        return 0
    maintenant = datetime.now(UTC)
    requete = insert(NotificationView).values(
        [
            {"id_notifications": i, "seen_at": maintenant, "read_at": maintenant}
            for i in identifiants
        ]
    )
    ecrites = await session.execute(
        requete.on_conflict_do_update(
            index_elements=["id_notifications"],
            set_={
                "seen_at": func.coalesce(NotificationView.seen_at, maintenant),
                "read_at": func.coalesce(NotificationView.read_at, maintenant),
            },
            where=NotificationView.archived_at.is_(None) if sauf_archivees else None,
        ).returning(NotificationView.id_notifications)
    )
    return len(ecrites.all())


def _objet(**objets: int | None) -> list[Any]:
    """Les conditions qui désignent l'objet d'un événement.

    Raises:
        ValueError: aucun objet désigné (on viserait tout).
    """
    conditions = [
        getattr(NotificationEvent, nom) == valeur
        for nom, valeur in objets.items()
        if valeur is not None
    ]
    if not conditions:
        raise ValueError("Désigner l'objet visé par les notifications.")
    return conditions


async def solder(
    session: AsyncSession,
    codes: Iterable[str],
    *,
    id_webinars: int | None = None,
    id_publications: int | None = None,
    id_publication_targets: int | None = None,
    id_social_accounts: int | None = None,
    id_newsletter_sends: int | None = None,
    id_message_conversations: int | None = None,
    id_users: int | None = None,
) -> None:
    """Marque lues, chez leurs destinataires, les notifications d'un objet désormais traité.

    Les anciennes lignes reprises visant le même objet sont soldées avec.

    Raises:
        ValueError: aucun objet désigné (on solderait tout).
    """
    conditions = _objet(
        id_webinars=id_webinars,
        id_publications=id_publications,
        id_publication_targets=id_publication_targets,
        id_social_accounts=id_social_accounts,
        id_newsletter_sends=id_newsletter_sends,
        id_message_conversations=id_message_conversations,
    )
    if id_users is not None:
        conditions.append(Notification.id_users == id_users)
    identifiants = (
        await session.execute(
            select(Notification.id_notifications)
            .join(
                NotificationEvent,
                NotificationEvent.id_notification_events == Notification.id_notification_events,
            )
            .join(
                NotificationEventType,
                NotificationEventType.id_notification_event_types
                == NotificationEvent.id_notification_event_types,
            )
            .where(NotificationEventType.code.in_([*codes, TYPE_ANCIENNE]), *conditions)
        )
    ).scalars()
    await _marquer_lues(session, list(identifiants.all()))


async def deja_signale(
    session: AsyncSession,
    code: str,
    *,
    depuis: datetime | None = None,
    valeur: tuple[str, str] | None = None,
    id_publications: int | None = None,
    id_social_accounts: int | None = None,
    id_newsletter_sends: int | None = None,
    id_message_conversations: int | None = None,
) -> bool:
    """Ce cas a-t-il déjà été signalé ? (« chaque cas signalé une fois », D39).

    Args:
        depuis: ne compter que les événements plus récents (le cas s'est refermé entre-temps).
        valeur: (nom, texte) que l'événement doit porter, pour distinguer deux cas d'un objet.
    """
    conditions = _objet(
        id_publications=id_publications,
        id_social_accounts=id_social_accounts,
        id_newsletter_sends=id_newsletter_sends,
        id_message_conversations=id_message_conversations,
    )
    if depuis is not None:
        conditions.append(NotificationEvent.occurred_at > depuis)
    if valeur is not None:
        conditions.append(NotificationEvent.payload_json[valeur[0]].astext == valeur[1])
    trouve = await session.execute(
        select(NotificationEvent.id_notification_events)
        .join(
            NotificationEventType,
            NotificationEventType.id_notification_event_types
            == NotificationEvent.id_notification_event_types,
        )
        .where(NotificationEventType.code == code, *conditions)
        .limit(1)
    )
    return trouve.first() is not None


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Lue:
    """Une notification prête à l'affichage, avec ce que les filtres regardent."""

    fiche: NotificationRead
    priorite: str


def _initiales(utilisateur: User) -> str:
    initiales = f"{utilisateur.first_name[:1]}{utilisateur.last_name[:1]}".upper()
    return initiales or utilisateur.email[:2].upper()


async def _lire(session: AsyncSession, id_users: int, *conditions: Any) -> list[_Lue]:
    """Les notifications d'une personne : les critiques non lues d'abord, puis par date."""
    lignes = (
        await session.execute(
            select(
                Notification,
                NotificationEvent,
                NotificationEventType,
                NotificationPriority.code,
                NotificationView,
                User,
                SocialPlatform.code,
            )
            .join(
                NotificationEvent,
                NotificationEvent.id_notification_events == Notification.id_notification_events,
            )
            .join(
                NotificationEventType,
                NotificationEventType.id_notification_event_types
                == NotificationEvent.id_notification_event_types,
            )
            .join(
                NotificationPriority,
                NotificationPriority.id_notification_priorities
                == NotificationEventType.id_notification_priorities,
            )
            .outerjoin(
                NotificationView,
                NotificationView.id_notifications == Notification.id_notifications,
            )
            .outerjoin(User, User.id_users == NotificationEvent.id_users_actor)
            .outerjoin(
                Conversation,
                Conversation.id_message_conversations == NotificationEvent.id_message_conversations,
            )
            .outerjoin(
                SocialAccount,
                SocialAccount.id_social_accounts
                == func.coalesce(
                    NotificationEvent.id_social_accounts, Conversation.id_social_accounts
                ),
            )
            .outerjoin(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(Notification.id_users == id_users, *conditions)
            .order_by(Notification.created_at.desc(), Notification.id_notifications.desc())
            .execution_options(populate_existing=True)
        )
    ).all()
    lues = [_fiche(*ligne) for ligne in lignes]
    # Tri stable : l'ordre par date est gardé dans chaque groupe (règle 8).
    return sorted(lues, key=lambda x: not (x.priorite == PRIORITE_CRITIQUE and not x.fiche.is_read))


def _fiche(
    notification: Notification,
    evenement: NotificationEvent,
    type_: NotificationEventType,
    priorite: str,
    vue: NotificationView | None,
    acteur: User | None,
    reseau: str | None,
) -> _Lue:
    valeurs: dict[str, Any] = dict(evenement.payload_json)
    valeurs.update({nom: getattr(evenement, nom) for nom, _ in _LIENS})
    ancienne = type_.code == TYPE_ANCIENNE
    # Une ancienne ligne garde son titre, son texte et son origine.
    titre = str(valeurs.get("title") or type_.label) if ancienne else type_.label
    source = (
        str(valeurs.get("source_scope") or type_.source_scope) if ancienne else type_.source_scope
    )
    try:
        corps = (str(valeurs.get("body") or "") if ancienne else "") or textes.corps(
            type_.message_template, valeurs
        )
    except textes.ValeursManquantesError:
        # Une ancienne ligne sans texte : elle reste lisible plutôt que de bloquer la liste.
        corps = titre
    adresse = textes.adresse(type_.action_route, valeurs)
    objet = next(
        ((genre, valeurs[nom]) for nom, genre in _LIENS if valeurs.get(nom) is not None),
        (None, None),
    )
    demande_une_action = (
        bool(valeurs.get("requires_action")) if ancienne else priorite != PRIORITE_INFO
    )
    return _Lue(
        priorite=priorite,
        fiche=NotificationRead(
            id_notifications=notification.id_notifications,
            id_users_recipient=notification.id_users,
            id_users_actor=evenement.id_users_actor,
            actor_name=acteur.nom_affiche if acteur else None,
            actor_initials=_initiales(acteur) if acteur else None,
            notification_type=type_.code,
            notification_type_label=type_.label,
            priority=priorite,
            source_scope=source,
            platform_code=reseau or (valeurs.get("platform_code") if ancienne else None),
            title=titre,
            body=corps,
            requires_action=demande_une_action,
            action_label=type_.action_label if adresse else None,
            action_url=adresse,
            entity_type=objet[0],
            entity_id=objet[1],
            is_seen=vue is not None and vue.seen_at is not None,
            is_read=vue is not None and vue.read_at is not None,
            is_archived=vue is not None and vue.archived_at is not None,
            read_at=vue.read_at if vue else None,
            created_at=notification.created_at,
        ),
    )


def _non_archivee() -> Any:
    return NotificationView.archived_at.is_(None)


async def lister(
    session: AsyncSession,
    id_users: int,
    params: PageParams,
    *,
    q: str | None = None,
    source: str | None = None,
    types: Sequence[str] | None = None,
    platforms: Sequence[str] | None = None,
    unread_only: bool = False,
    requires_action: bool = False,
    seen_only: bool = False,
    archived: bool = False,
) -> tuple[list[NotificationRead], int]:
    """La liste filtrée. Les lignes affichées sont marquées vues (règle 3)."""
    rangement = NotificationView.archived_at.is_not(None) if archived else _non_archivee()
    fiches = [x.fiche for x in await _lire(session, id_users, rangement)]
    if unread_only:
        fiches = [f for f in fiches if not f.is_read]
    if requires_action:
        fiches = [f for f in fiches if f.requires_action and not f.is_read]
    if seen_only:
        fiches = [f for f in fiches if f.is_seen]
    if source in (SOURCE_INTERNAL, SOURCE_PLATFORM):
        fiches = [f for f in fiches if f.source_scope == source]
    if types:
        fiches = [f for f in fiches if f.notification_type in types]
    if platforms:
        fiches = [
            f
            for f in fiches
            if f.platform_code in platforms
            or (SOURCE_INTERNAL in platforms and f.source_scope == SOURCE_INTERNAL)
        ]
    if q and q.strip():
        motif = q.strip().casefold()
        fiches = [f for f in fiches if motif in f.title.casefold() or motif in f.body.casefold()]
    page = fiches[params.offset : params.offset + params.size]
    await _marquer_vues(session, [f.id_notifications for f in page if not f.is_seen])
    return page, len(fiches)


async def _marquer_vues(session: AsyncSession, identifiants: Sequence[int]) -> None:
    if not identifiants:
        return
    maintenant = datetime.now(UTC)
    requete = insert(NotificationView).values(
        [{"id_notifications": i, "seen_at": maintenant} for i in identifiants]
    )
    await session.execute(
        requete.on_conflict_do_update(
            index_elements=["id_notifications"],
            set_={"seen_at": func.coalesce(NotificationView.seen_at, maintenant)},
        )
    )
    await session.commit()


def _a_compter(id_users: int) -> Any:
    """Une ligne par notification de la personne, avec ce que les compteurs regardent.

    Aucune phrase n'est produite : les compteurs du menu sont lus à chaque écran.
    """
    ancienne = NotificationEventType.code == TYPE_ANCIENNE
    valeurs = NotificationEvent.payload_json
    return (
        select(
            Notification.id_notifications.label("id"),
            Notification.created_at.label("creee"),
            NotificationEventType.code.label("code"),
            NotificationPriority.code.label("priorite"),
            case(
                (
                    ancienne,
                    func.coalesce(
                        valeurs["source_scope"].astext, NotificationEventType.source_scope
                    ),
                ),
                else_=NotificationEventType.source_scope,
            ).label("source"),
            case(
                (
                    ancienne,
                    func.coalesce(SocialPlatform.code, valeurs["platform_code"].astext),
                ),
                else_=SocialPlatform.code,
            ).label("reseau"),
            case(
                (ancienne, func.coalesce(valeurs["requires_action"].astext == "true", False)),
                else_=NotificationPriority.code != PRIORITE_INFO,
            ).label("action"),
            NotificationView.archived_at.is_not(None).label("archivee"),
            NotificationView.read_at.is_not(None).label("lue"),
        )
        .join(
            NotificationEvent,
            NotificationEvent.id_notification_events == Notification.id_notification_events,
        )
        .join(
            NotificationEventType,
            NotificationEventType.id_notification_event_types
            == NotificationEvent.id_notification_event_types,
        )
        .join(
            NotificationPriority,
            NotificationPriority.id_notification_priorities
            == NotificationEventType.id_notification_priorities,
        )
        .outerjoin(
            NotificationView,
            NotificationView.id_notifications == Notification.id_notifications,
        )
        .outerjoin(
            Conversation,
            Conversation.id_message_conversations == NotificationEvent.id_message_conversations,
        )
        .outerjoin(
            SocialAccount,
            SocialAccount.id_social_accounts
            == func.coalesce(NotificationEvent.id_social_accounts, Conversation.id_social_accounts),
        )
        .outerjoin(
            SocialPlatform,
            SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
        )
        .where(Notification.id_users == id_users)
        .subquery()
    )


async def statistiques(session: AsyncSession, id_users: int) -> NotificationStatsRead:
    """Compteurs des notifications non archivées. Le compteur du menu : les non lues (D36)."""
    mes = _a_compter(id_users)
    colonnes = (mes.c.code, mes.c.source, mes.c.reseau, mes.c.action, mes.c.archivee, mes.c.lue)
    # Une seule requête : les archivées et les autres viennent du même instantané.
    groupes = (await session.execute(select(*colonnes, func.count()).group_by(*colonnes))).all()

    total = non_lues = actions = internes = plateformes = archivees = 0
    par_type: dict[str, int] = {}
    par_reseau: dict[str, int] = {}
    recus: set[str] = set()
    for code, source, reseau, action, archivee, lue, nombre in groupes:
        recus.add(code)
        if archivee:
            archivees += nombre
            continue
        total += nombre
        non_lues += 0 if lue else nombre
        actions += nombre if action and not lue else 0
        internes += nombre if source == SOURCE_INTERNAL else 0
        plateformes += nombre if source == SOURCE_PLATFORM else 0
        par_type[code] = par_type.get(code, 0) + nombre
        cle = reseau or SOURCE_INTERNAL
        par_reseau[cle] = par_reseau.get(cle, 0) + nombre

    # Seules les cinq premières actions en attente sont rédigées.
    premieres: Any = (
        await session.execute(
            select(mes.c.id)
            .where(mes.c.action, ~mes.c.lue, ~mes.c.archivee)
            .order_by((mes.c.priorite != PRIORITE_CRITIQUE), mes.c.creee.desc(), mes.c.id.desc())
            .limit(5)
        )
    ).scalars()
    identifiants: list[int] = list(premieres.all())
    en_attente = (
        await _lire(session, id_users, Notification.id_notifications.in_(identifiants))
        if identifiants
        else []
    )
    # Les filtres proposés : les types qu'on peut recevoir, et ceux qu'on a déjà reçus,
    # archivés compris.
    types = (
        await session.execute(
            select(NotificationEventType.code, NotificationEventType.label)
            .where(
                NotificationEventType.is_active.is_(True)
                | NotificationEventType.code.in_(list(recus))
            )
            .order_by(
                NotificationEventType.source_module,
                NotificationEventType.id_notification_event_types,
            )
        )
    ).all()
    return NotificationStatsRead(
        total=total,
        unread=non_lues,
        action_required=actions,
        internal_count=internes,
        platform_count=plateformes,
        archived=archivees,
        by_type=par_type,
        by_platform=par_reseau,
        types=[NotificationTypeRead(code=code, label=label) for code, label in types],
        pending_actions=[x.fiche for x in en_attente],
    )


# ---------------------------------------------------------------------------
# Suivi par le destinataire
# ---------------------------------------------------------------------------


async def _suivi(session: AsyncSession, id_notifications: int, id_users: int) -> NotificationView:
    """La ligne de suivi de ma notification, créée au besoin.

    Raises:
        NotFoundError: notification inconnue, ou celle d'une autre personne.
    """
    notification = (
        await session.get(Notification, id_notifications)
        if 0 < id_notifications <= 2_147_483_647
        else None
    )
    if notification is None or notification.id_users != id_users:
        raise NotFoundError("Notification introuvable.")
    await session.execute(
        insert(NotificationView)
        .values(id_notifications=id_notifications, seen_at=datetime.now(UTC))
        .on_conflict_do_nothing(index_elements=["id_notifications"])
    )
    return (
        await session.execute(
            select(NotificationView)
            .where(NotificationView.id_notifications == id_notifications)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()


async def _rendre(session: AsyncSession, id_notifications: int, id_users: int) -> NotificationRead:
    await session.commit()
    lues = await _lire(session, id_users, Notification.id_notifications == id_notifications)
    return lues[0].fiche


async def marquer_lue(
    session: AsyncSession, id_notifications: int, id_users: int, *, lue: bool = True
) -> NotificationRead:
    suivi = await _suivi(session, id_notifications, id_users)
    maintenant = datetime.now(UTC)
    suivi.seen_at = suivi.seen_at or maintenant
    suivi.read_at = (suivi.read_at or maintenant) if lue else None
    return await _rendre(session, id_notifications, id_users)


async def archiver(
    session: AsyncSession, id_notifications: int, id_users: int, *, archivee: bool = True
) -> NotificationRead:
    """Range sans supprimer (règles 5 et 9), ou ressort une notification rangée."""
    suivi = await _suivi(session, id_notifications, id_users)
    maintenant = datetime.now(UTC)
    suivi.seen_at = suivi.seen_at or maintenant
    suivi.archived_at = (suivi.archived_at or maintenant) if archivee else None
    return await _rendre(session, id_notifications, id_users)


async def tout_marquer_lu(session: AsyncSession, id_users: int) -> int:
    non_lues = [
        x.fiche.id_notifications
        for x in await _lire(session, id_users, _non_archivee(), NotificationView.read_at.is_(None))
    ]
    marquees = await _marquer_lues(session, non_lues, sauf_archivees=True)
    await session.commit()
    return marquees
