"""Logique métier du module Publications et workflow de validation avec notifications."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.pagination import PageParams
from app.modules.media.models import Media
from app.modules.notifications import service as notification_service
from app.modules.notifications.constants import (
    SOURCE_INTERNAL,
    TYPE_CORRECTION_SUGGESTED,
    TYPE_PUBLICATION_APPROVED,
    TYPE_TEAM_ACTIVITY,
    TYPE_VALIDATION_REQUEST,
)
from app.modules.platforms.models import SocialPlatform
from app.modules.publications import cycle_resumes
from app.modules.publications.constants import (
    DROIT_CREER,
    DROIT_LIRE,
    DROIT_PUBLIER,
    DROIT_RELIRE,
    DROIT_VALIDER_LES_SIENNES,
    ENVOI_ANNULE,
    ENVOI_ECHEC,
    ENVOI_EN_ATTENTE,
    ENVOI_EN_COURS,
    ENVOI_INCERTAIN,
    ENVOI_PUBLIE,
    EVENT_APPROVED,
    EVENT_CHANGES_REQUESTED,
    EVENT_COMMENT,
    EVENT_CREATED,
    EVENT_MODIFIED,
    EVENT_SCHEDULED,
    EVENT_SUBMITTED,
    EVENT_WITHDRAWN,
    STATUT_APPROVED,
    STATUT_CHANGES_REQUESTED,
    STATUT_DRAFT,
    STATUT_FAILED,
    STATUT_PARTIALLY_PUBLISHED,
    STATUT_PUBLISHED,
    STATUT_REVIEW,
    STATUT_SCHEDULED,
    STATUT_WITHDRAWN,
    STATUTS_FINAUX,
    STATUTS_RETIRABLES,
)
from app.modules.publications.cycle_resumes import SOURCE_CYCLE
from app.modules.publications.models import Publication, PublicationDelivery, PublicationEvent
from app.modules.publications.schemas import (
    AccountImportItemRead,
    AccountOptionRead,
    ApprovePublicationInput,
    PlatformOptionRead,
    PublicationCreate,
    PublicationDeliveryRead,
    PublicationDetailRead,
    PublicationEventRead,
    PublicationImportResultRead,
    PublicationOptionsRead,
    PublicationStatsRead,
    PublicationSummaryRead,
    PublicationUpdate,
    ValidatorOptionRead,
    WebinarOptionRead,
    WebinarRoleOptionRead,
)
from app.modules.referentials import service as referentials_service
from app.modules.social_accounts import service as social_accounts_service
from app.modules.social_accounts.constants import STATUT_DEBRANCHE
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
    SocialPost,
)
from app.modules.users.deps import codes_de
from app.modules.users.models import Permission, User, UserPermission
from app.modules.webinars.models import Webinar, WebinarPublicationType, WebinarStatus

HASHTAG_RE = re.compile(r"#[\wÀ-ÿ-]+")


def _initiales(u: User | None) -> str:
    if u is None:
        return "IA"
    return f"{u.first_name[:1]}{u.last_name[:1]}".upper() or u.email[:2].upper()


def _extraire_hashtags(caption: str, explicites: list[str] | None) -> list[str]:
    if explicites is not None:
        return list(dict.fromkeys(h.strip() for h in explicites if h.strip()))
    return list(dict.fromkeys(HASHTAG_RE.findall(caption)))


async def _charger_utilisateurs(session: AsyncSession, ids: set[int]) -> dict[int, User]:
    if not ids:
        return {}
    rows = (await session.execute(select(User).where(User.id_users.in_(ids)))).scalars().all()
    return {u.id_users: u for u in rows}


async def _ids_avec_droit(session: AsyncSession, code_droit: str) -> set[int]:
    """Identifiants des utilisateurs qui portent ce droit."""
    return set(
        (
            await session.execute(
                select(UserPermission.id_users)
                .join(Permission, Permission.id_permissions == UserPermission.id_permissions)
                .where(Permission.code == code_droit, UserPermission.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )


async def _exiger_validateur(
    session: AsyncSession, id_users_validator: int | None, auteur: User
) -> None:
    """Le validateur choisi doit pouvoir relire (et, si c'est l'auteur, valider les siennes)."""
    if id_users_validator is None:
        return
    cible = await session.get(User, id_users_validator)
    if cible is None or not cible.est_utilisable:
        raise ApiError("validation_error", "Ce validateur n'existe pas.", status_code=422)
    if id_users_validator not in await _ids_avec_droit(session, DROIT_RELIRE):
        raise ApiError(
            "validation_error",
            f"{cible.nom_affiche} n'a pas le droit de relire les publications : "
            "choisissez un autre validateur.",
            status_code=422,
        )
    if id_users_validator == auteur.id_users and id_users_validator not in await _ids_avec_droit(
        session, DROIT_VALIDER_LES_SIENNES
    ):
        raise ApiError(
            "validation_error",
            "Vous ne pouvez pas être votre propre validateur sans le droit de valider "
            "vos publications.",
            status_code=422,
        )


async def _destinataires_validation(
    session: AsyncSession,
    *,
    auteur: User,
    id_users_validator: int | None,
) -> list[int]:
    """Détermine qui doit recevoir la demande de validation (utilisateur B).

    Un validateur précis (déjà contrôlé à la soumission), sinon toute l'équipe qui a le droit
    de relire : une demande de validation ne part pas vers quelqu'un qui ne pourrait pas agir.
    """
    if id_users_validator is not None:
        cible = await session.get(User, id_users_validator)
        if cible is not None and cible.est_utilisable:
            return [cible.id_users]

    relecteurs = await _ids_avec_droit(session, DROIT_RELIRE)
    autres = (
        await session.execute(
            select(User.id_users).where(
                User.deleted_at.is_(None),
                User.is_active.is_(True),
                User.id_users != auteur.id_users,
                User.id_users.in_(relecteurs),
            )
        )
    ).scalars().all()
    if autres:
        return list(autres)
    # Fallback en environnement mono-utilisateur pour permettre de tester le cycle.
    return [auteur.id_users]


async def lister_validateurs(
    session: AsyncSession, courant: User
) -> list[ValidatorOptionRead]:
    """Liste les membres actifs pouvant être sélectionnés comme validateur : ceux qui ont le
    droit de relire (soi-même seulement avec le droit de valider ses publications)."""
    relecteurs = await _ids_avec_droit(session, DROIT_RELIRE)
    siennes = await _ids_avec_droit(session, DROIT_VALIDER_LES_SIENNES)
    rows = [
        u
        for u in (
            await session.execute(
                select(User)
                .where(
                    User.deleted_at.is_(None),
                    User.is_active.is_(True),
                    User.id_users.in_(relecteurs),
                )
                .order_by(User.first_name.asc(), User.last_name.asc())
            )
        )
        .scalars()
        .all()
        if u.id_users != courant.id_users or u.id_users in siennes
    ]
    options = [
        ValidatorOptionRead(
            id_users=u.id_users,
            full_name=u.nom_affiche,
            initials=_initiales(u),
            email=u.email,
            is_self=u.id_users == courant.id_users,
        )
        for u in rows
    ]
    # Mettre les collègues avant soi-même.
    options.sort(key=lambda o: (o.is_self, o.full_name.lower()))
    return options


async def _hydrater_resume(
    session: AsyncSession, publications: Sequence[Publication]
) -> list[PublicationSummaryRead]:
    if not publications:
        return []
    user_ids: set[int] = set()
    pub_ids: list[int] = []
    for p in publications:
        pub_ids.append(p.id_publications)
        user_ids.add(p.id_users_author)
        if p.id_users_validator is not None:
            user_ids.add(p.id_users_validator)

    utilisateurs = await _charger_utilisateurs(session, user_ids)
    counts_rows = (
        await session.execute(
            select(PublicationEvent.id_publications, func.count())
            .where(
                PublicationEvent.id_publications.in_(pub_ids),
                PublicationEvent.comment.is_not(None),
            )
            .group_by(PublicationEvent.id_publications)
        )
    ).all()
    comment_counts = {int(pid): int(cnt) for pid, cnt in counts_rows}

    resumes: list[PublicationSummaryRead] = []
    for p in publications:
        auteur = utilisateurs.get(p.id_users_author)
        validateur = utilisateurs.get(p.id_users_validator) if p.id_users_validator else None
        first_media_url = next(
            (
                str(item["url"])
                for item in (p.media_items or [])
                if isinstance(item, dict) and item.get("url")
            ),
            None,
        )
        resumes.append(
            PublicationSummaryRead(
                id_publications=p.id_publications,
                media_url=first_media_url,
                thumbnail_url=first_media_url,
                title=p.title,
                caption=p.caption,
                format_code=p.format_code,
                status_code=p.status_code,
                platform_codes=list(p.platform_codes or []),
                hashtags=list(p.hashtags or []),
                scheduled_at=p.scheduled_at,
                published_at=p.published_at,
                id_users_author=p.id_users_author,
                author_name=auteur.nom_affiche if auteur else "Utilisateur",
                author_initials=_initiales(auteur),
                id_users_validator=p.id_users_validator,
                validator_name=validateur.nom_affiche if validateur else None,
                comment_count=comment_counts.get(p.id_publications, 0),
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
        )
    return resumes


async def _hydrater_detail(
    session: AsyncSession, pub: Publication, courant: User | None = None
) -> PublicationDetailRead:
    events = (
        await session.execute(
            select(PublicationEvent)
            .where(PublicationEvent.id_publications == pub.id_publications)
            .order_by(
                PublicationEvent.created_at.asc(), PublicationEvent.id_publication_events.asc()
            )
        )
    ).scalars().all()

    user_ids: set[int] = {pub.id_users_author}
    if pub.id_users_validator is not None:
        user_ids.add(pub.id_users_validator)
    for ev in events:
        if ev.id_users_author is not None:
            user_ids.add(ev.id_users_author)
    utilisateurs = await _charger_utilisateurs(session, user_ids)

    resume = (await _hydrater_resume(session, [pub]))[0]
    event_reads = [
        PublicationEventRead(
            id_publication_events=ev.id_publication_events,
            id_publications=ev.id_publications,
            kind=ev.kind,
            label=ev.label,
            comment=ev.comment,
            id_users_author=ev.id_users_author,
            author_name=utilisateurs[ev.id_users_author].nom_affiche
            if ev.id_users_author and ev.id_users_author in utilisateurs
            else "IAGORA",
            author_initials=_initiales(utilisateurs.get(ev.id_users_author))
            if ev.id_users_author
            else "IA",
            created_at=ev.created_at,
        )
        for ev in events
    ]

    envois = (
        await session.execute(
            select(PublicationDelivery)
            .where(PublicationDelivery.id_publications == pub.id_publications)
            .order_by(PublicationDelivery.id_publication_deliveries)
        )
    ).scalars().all()

    titre_webinaire: str | None = None
    code_role: str | None = None
    libelle_role: str | None = None
    if pub.id_webinars is not None:
        webinaire = await session.get(Webinar, pub.id_webinars)
        titre_webinaire = webinaire.title if webinaire else None
    if pub.id_webinar_publication_types is not None:
        role = await session.get(WebinarPublicationType, pub.id_webinar_publication_types)
        if role is not None:
            code_role, libelle_role = role.code, role.label

    actions: list[str] = []
    if courant is not None:
        actions = actions_permises(pub, courant, await _droits(session, courant))

    return PublicationDetailRead(
        **resume.model_dump(),
        captions_by_platform=pub.captions_by_platform,
        media_items=pub.media_items,
        events=event_reads,
        id_webinars=pub.id_webinars,
        webinar_title=titre_webinaire,
        webinar_role_code=code_role,
        webinar_role_label=libelle_role,
        deliveries=[PublicationDeliveryRead.model_validate(e) for e in envois],
        sending_enabled=get_settings().PUBLICATION_SENDING_ENABLED,
        allowed_actions=actions,
    )


async def _obtenir_entite(
    session: AsyncSession, id_publications: int, *, verrouiller: bool = False
) -> Publication:
    """La publication, ou 404. `verrouiller` : la ligne est verrouillée et relue, de sorte que
    le contrôle du statut et l'écriture qui suit voient le même état, même si le répartiteur
    ou un autre utilisateur agit en même temps."""
    if not verrouiller:
        pub = await session.get(Publication, id_publications)
    else:
        pub = (
            await session.execute(
                select(Publication)
                .where(Publication.id_publications == id_publications)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()
    if pub is None or pub.deleted_at is not None:
        raise NotFoundError("Publication introuvable.")
    return pub


async def _statuts_d_envoi(session: AsyncSession, pub: Publication) -> set[str]:
    """États des envois par réseau de la publication."""
    return set(
        (
            await session.execute(
                select(PublicationDelivery.status_code).where(
                    PublicationDelivery.id_publications == pub.id_publications
                )
            )
        )
        .scalars()
        .all()
    )


async def _exiger_aucun_envoi_en_cours(session: AsyncSession, pub: Publication) -> None:
    """409 si un envoi est en train de partir : on n'y touche pas, on réessaie dans un instant."""
    if ENVOI_EN_COURS in await _statuts_d_envoi(session, pub):
        raise ConflictError(
            "Un envoi vers les réseaux est en cours pour cette publication : "
            "réessayez dans un instant."
        )


PERIODES_JOURS: dict[str, int] = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
    "365d": 365,
}


def _normaliser_liste(valeurs: list[str] | None) -> set[str]:
    if not valeurs:
        return set()
    resultat: set[str] = set()
    for v in valeurs:
        for part in v.split(","):
            propre = part.strip()
            if propre:
                resultat.add(propre)
    return resultat


def _date_reference(item: PublicationSummaryRead) -> datetime:
    dt = item.published_at or item.scheduled_at or item.created_at
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


async def _charger_posts_plateformes(
    session: AsyncSession, exclus: set[int] | None = None
) -> list[PublicationSummaryRead]:
    rows = (
        await session.execute(
            select(SocialPost, SocialAccount, SocialPlatform)
            .join(
                SocialAccount,
                SocialAccount.id_social_accounts == SocialPost.id_social_accounts,
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(SocialAccount.deleted_at.is_(None))
        )
    ).all()

    items: list[PublicationSummaryRead] = []
    for post, compte, plateforme in rows:
        if exclus and post.id_social_posts in exclus:
            continue
        est_retiree = (
            post.archived_on_platform_at is not None or post.deleted_on_platform_at is not None
        )
        nom_compte = compte.account_display_name or plateforme.label
        mots = [m for m in nom_compte.split() if m]
        initiales = (
            f"{mots[0][0]}{mots[1][0]}".upper()
            if len(mots) >= 2
            else (nom_compte[:2] or plateforme.code[:2]).upper()
        )
        caption = post.caption or ""
        title = post.title or f"Publication {plateforme.label}"
        items.append(
            PublicationSummaryRead(
                id_publications=-post.id_social_posts,
                source="platform",
                social_post_id=post.id_social_posts,
                social_account_id=compte.id_social_accounts,
                account_display_name=nom_compte,
                permalink=post.permalink,
                media_url=post.media_url,
                thumbnail_url=post.thumbnail_url or post.media_url,
                title=title,
                caption=caption,
                format_code=post.format_code or "image",
                status_code=STATUT_WITHDRAWN if est_retiree else STATUT_PUBLISHED,
                platform_codes=[plateforme.code],
                hashtags=list(post.hashtags or []),
                scheduled_at=None,
                published_at=post.published_at,
                id_users_author=0,
                author_name=nom_compte,
                author_initials=initiales,
                id_users_validator=None,
                validator_name=None,
                view_count=int(post.view_count or 0),
                reaction_count=int(post.reaction_count or 0),
                comment_count=int(post.comment_count or 0),
                share_count=int(post.share_count or 0),
                last_synced_at=post.last_synced_at,
                created_at=post.created_at,
                updated_at=post.last_synced_at or post.created_at,
            )
        )
    return items


async def _charger_toutes_publications(session: AsyncSession) -> list[PublicationSummaryRead]:
    wf_rows = (
        await session.execute(
            select(Publication).where(Publication.deleted_at.is_(None))
        )
    ).scalars().all()
    wf_items = await _hydrater_resume(session, wf_rows)
    cycle_items = await cycle_resumes.charger_resumes(session)
    # Un post déjà rattaché à une publication du cycle ne compte qu'une fois.
    sp_items = await _charger_posts_plateformes(
        session, await cycle_resumes.ids_posts_rattaches(session)
    )
    return [*wf_items, *cycle_items, *sp_items]


async def _derniere_importation(session: AsyncSession) -> datetime | None:
    dernier_sync = (
        await session.execute(
            select(func.max(SocialAccountSync.finished_at)).where(
                SocialAccountSync.sync_kind == "posts",
                SocialAccountSync.sync_outcome.in_(("succeeded", "empty")),
            )
        )
    ).scalar_one_or_none()
    if dernier_sync is not None:
        return dernier_sync

    # Repli : posts importés avant l'ajout de la journalisation `sync_kind='posts'`.
    dernier_post = (
        await session.execute(
            select(func.max(func.coalesce(SocialPost.last_synced_at, SocialPost.created_at)))
        )
    ).scalar_one_or_none()
    return dernier_post


async def lister(
    session: AsyncSession,
    params: PageParams,
    *,
    statuses: list[str] | None = None,
    networks: list[str] | None = None,
    formats: list[str] | None = None,
    source: str | None = None,
    author: str | None = None,
    period: str | None = None,
    include_withdrawn: bool = False,
    q: str | None = None,
    sort: str = "recent",
) -> tuple[list[PublicationSummaryRead], int]:
    toutes = await _charger_toutes_publications(session)

    status_set = _normaliser_liste(statuses)
    network_set = _normaliser_liste(networks)
    format_set = _normaliser_liste(formats)
    terme = (q or "").strip().lower()
    auteur_filtre = (author or "").strip().lower()
    source_filtre = (source or "").strip().lower()
    jours = PERIODES_JOURS.get((period or "").strip().lower())
    seuil_date = datetime.now(UTC) - timedelta(days=jours) if jours else None

    gardees: list[PublicationSummaryRead] = []
    for item in toutes:
        if status_set:
            if item.status_code not in status_set:
                continue
        elif not include_withdrawn and item.status_code == STATUT_WITHDRAWN:
            continue

        if network_set and not any(code in network_set for code in item.platform_codes):
            continue
        if format_set and item.format_code not in format_set:
            continue
        if source_filtre == "workflow" and item.source not in ("workflow", SOURCE_CYCLE):
            continue  # « créées dans IAGORA » : l'ancien circuit et le nouveau cycle
        if source_filtre in ("cycle", "platform") and item.source != source_filtre:
            continue
        if auteur_filtre and item.author_name.lower() != auteur_filtre:
            continue
        if seuil_date is not None and _date_reference(item) < seuil_date:
            continue
        if terme:
            haystack = " ".join(
                [
                    item.title,
                    item.caption,
                    item.author_name,
                    item.account_display_name or "",
                    " ".join(item.hashtags),
                    " ".join(item.platform_codes),
                ]
            ).lower()
            if terme not in haystack:
                continue

        gardees.append(item)

    if sort == "views":
        gardees.sort(key=lambda x: (x.view_count, _date_reference(x)), reverse=True)
    elif sort == "reactions":
        gardees.sort(key=lambda x: (x.reaction_count, _date_reference(x)), reverse=True)
    elif sort == "comments":
        gardees.sort(key=lambda x: (x.comment_count, _date_reference(x)), reverse=True)
    else:
        gardees.sort(key=lambda x: (_date_reference(x), x.id_publications), reverse=True)

    total = len(gardees)
    page_items = gardees[params.offset : params.offset + params.size]
    return page_items, total


async def statistiques(session: AsyncSession) -> PublicationStatsRead:
    toutes = await _charger_toutes_publications(session)

    by_network: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_format: dict[str, int] = {}
    by_source: dict[str, int] = {"workflow": 0, "cycle": 0, "platform": 0}
    auteurs_set: set[str] = set()

    total_deliveries = 0
    total_views = 0
    total_reactions = 0
    total_comments = 0
    total_shares = 0
    withdrawn_count = 0

    for item in toutes:
        if item.status_code == STATUT_WITHDRAWN:
            withdrawn_count += 1
        by_status[item.status_code] = by_status.get(item.status_code, 0) + 1
        by_format[item.format_code] = by_format.get(item.format_code, 0) + 1
        by_source[item.source] = by_source.get(item.source, 0) + 1
        if item.author_name:
            auteurs_set.add(item.author_name)
        for code in item.platform_codes:
            by_network[code] = by_network.get(code, 0) + 1
            total_deliveries += 1
        total_views += item.view_count
        total_reactions += item.reaction_count
        total_comments += item.comment_count
        total_shares += item.share_count

    last_import_at = await _derniere_importation(session)

    connected_count = (
        await session.execute(
            select(func.count())
            .select_from(SocialAccount)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(
                SocialAccount.deleted_at.is_(None),
                SocialPlatform.code.in_(("facebook", "instagram")),
                SocialAccountStatus.code != STATUT_DEBRANCHE,
            )
        )
    ).scalar_one()

    return PublicationStatsRead(
        total_publications=len(toutes),
        total_deliveries=total_deliveries,
        total_views=total_views,
        total_reactions=total_reactions,
        total_comments=total_comments,
        total_shares=total_shares,
        withdrawn_count=withdrawn_count,
        by_network=by_network,
        by_status=by_status,
        by_format=by_format,
        by_source=by_source,
        authors=sorted(auteurs_set, key=str.lower),
        last_import_at=last_import_at,
        connected_accounts_count=int(connected_count),
    )


async def importer_depuis_plateformes(
    session: AsyncSession, utilisateur: User
) -> PublicationImportResultRead:
    """Importe les publications de tous les comptes Facebook et Instagram connectés."""
    comptes = (
        await session.execute(
            select(SocialAccount, SocialPlatform)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(
                SocialAccount.deleted_at.is_(None),
                SocialPlatform.code.in_(("facebook", "instagram")),
                SocialAccountStatus.code != STATUT_DEBRANCHE,
            )
            .order_by(SocialPlatform.sort_order.asc(), SocialAccount.id_social_accounts.asc())
        )
    ).all()

    if not comptes:
        last_import_at = await _derniere_importation(session)
        return PublicationImportResultRead(
            ok=False,
            imported_count=0,
            total_fetched=0,
            accounts_processed=0,
            last_import_at=last_import_at,
            message=(
                "Aucun compte Facebook ou Instagram connecté. "
                "Ajoutez un compte depuis Réseaux & plateformes pour importer vos publications."
            ),
            results=[],
        )

    resultats: list[AccountImportItemRead] = []
    total_importes = 0
    total_lus = 0
    succes = 0

    for compte, plateforme in comptes:
        try:
            res = await social_accounts_service.synchroniser_posts_compte(
                session, compte.id_social_accounts, utilisateur
            )
            if res.ok:
                succes += 1
                total_importes += res.imported_count
                total_lus += res.total_fetched
            resultats.append(
                AccountImportItemRead(
                    id_social_accounts=compte.id_social_accounts,
                    platform_code=plateforme.code,
                    platform_label=plateforme.label,
                    account_display_name=compte.account_display_name,
                    ok=res.ok,
                    imported_count=res.imported_count,
                    total_fetched=res.total_fetched,
                    message=res.message,
                )
            )
        except ApiError as err:
            resultats.append(
                AccountImportItemRead(
                    id_social_accounts=compte.id_social_accounts,
                    platform_code=plateforme.code,
                    platform_label=plateforme.label,
                    account_display_name=compte.account_display_name,
                    ok=False,
                    imported_count=0,
                    total_fetched=0,
                    message=err.message,
                )
            )

    last_import_at = await _derniere_importation(session)
    echecs = len(resultats) - succes
    if succes == 0:
        msg = "L'importation a échoué sur tous les comptes connectés."
    elif echecs == 0:
        msg = (
            f"Importation terminée sur {succes} compte(s) : "
            f"{total_importes} nouvelle(s) publication(s) sur {total_lus} lue(s)."
        )
    else:
        msg = (
            f"Importation partielle ({succes}/{len(resultats)} comptes) : "
            f"{total_importes} nouvelle(s) publication(s) sur {total_lus} lue(s)."
        )

    return PublicationImportResultRead(
        ok=succes > 0,
        imported_count=total_importes,
        total_fetched=total_lus,
        accounts_processed=len(resultats),
        last_import_at=last_import_at,
        message=msg,
        results=resultats,
    )


async def obtenir(
    session: AsyncSession, id_publications: int, courant: User | None = None
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    return await _hydrater_detail(session, pub, courant)


# ---------------------------------------------------------------------------
# Règles communes
# ---------------------------------------------------------------------------


def _exiger_date_future(quand: datetime) -> None:
    """PUB-7 : une date de publication déjà passée n'a pas de sens."""
    reference = quand if quand.tzinfo is not None else quand.replace(tzinfo=UTC)
    if reference <= datetime.now(UTC):
        raise ApiError(
            "validation_error", "La date de publication doit être dans le futur.", status_code=422
        )


async def _code_du_role(session: AsyncSession, id_role: int | None) -> str | None:
    if id_role is None:
        return None
    return (
        await session.execute(
            select(WebinarPublicationType.code).where(
                WebinarPublicationType.id_webinar_publication_types == id_role
            )
        )
    ).scalar_one_or_none()


async def _resoudre_webinaire(
    session: AsyncSession, id_webinars: int | None, code_role: str | None
) -> tuple[int | None, int | None]:
    """PUB-5 : le webinaire lié et le rôle de la publication, ou rien."""
    if id_webinars is None and code_role is None:
        return None, None
    if id_webinars is None:
        raise ApiError("validation_error", "Choisissez le webinaire lié.", status_code=422)
    webinaire = await session.get(Webinar, id_webinars)
    if webinaire is None or webinaire.deleted_at is not None:
        raise ApiError("validation_error", "Ce webinaire n'existe pas.", status_code=422)
    if code_role is None:
        raise ApiError(
            "validation_error",
            "Choisissez le type de publication pour ce webinaire.",
            status_code=422,
        )
    role = (
        await session.execute(
            select(WebinarPublicationType).where(WebinarPublicationType.code == code_role)
        )
    ).scalar_one_or_none()
    if role is None:
        raise ApiError("validation_error", "Type de publication inconnu.", status_code=422)
    return webinaire.id_webinars, role.id_webinar_publication_types


def _taille_lisible(octets: int) -> str:
    if octets < 1024:
        return f"{octets} o"
    if octets < 1024 * 1024:
        return f"{round(octets / 1024)} ko"
    return f"{octets / (1024 * 1024):.1f} Mo".replace(".", ",")


async def _normaliser_medias(
    session: AsyncSession,
    elements: list[dict[str, Any]] | None,
    anciens: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]] | None:
    """PUB-3 : chaque média doit être dans la Médiathèque ; on garde son identifiant.

    Les noms, genres et tailles sont relus dans `media` : ce que le client déclare n'est pas
    cru. Le lien définitif (`publication_media`) viendra avec le lot P3.

    `anciens` : médias déjà enregistrés sur la publication. Un brouillon d'avant la
    Médiathèque peut en garder sans `id_media` ; renvoyés à l'identique, ils sont conservés
    tels quels, pour qu'une simple correction de légende puisse s'enregistrer. Tout nouvel
    élément doit, lui, venir de la Médiathèque.
    """
    if elements is None:
        return None
    heritage = [a for a in (anciens or []) if a.get("id_media") is None]
    identifiants: list[int] = []
    for element in elements:
        brut = element.get("id_media")
        if brut is None and element in heritage:
            continue
        if not isinstance(brut, int) or isinstance(brut, bool):
            raise ApiError(
                "media_not_in_library",
                f"Le fichier « {element.get('name', 'sans nom')} » doit d'abord être déposé "
                "dans la Médiathèque.",
                status_code=422,
            )
        identifiants.append(brut)
    if len(set(identifiants)) != len(identifiants):
        raise ApiError(
            "validation_error", "Un même média ne peut figurer qu'une fois.", status_code=422
        )
    lignes = {
        m.id_media: m
        for m in (
            await session.execute(
                select(Media).where(Media.id_media.in_(identifiants), Media.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    }
    resultat: list[dict[str, Any]] = []
    pour_ordre = iter(identifiants)
    for element in elements:
        if element.get("id_media") is None:
            resultat.append(dict(element))  # ancien élément conservé tel quel
            continue
        identifiant = next(pour_ordre)
        media = lignes.get(identifiant)
        if media is None:
            raise ApiError(
                "media_not_found",
                f"Le média n°{identifiant} n'existe pas dans la Médiathèque.",
                status_code=422,
            )
        genre = (
            "image"
            if media.file_type.startswith("image/")
            else "video"
            if media.file_type.startswith("video/")
            else "document"
        )
        resultat.append(
            {
                "id_media": media.id_media,
                "name": media.display_name,
                "kind": genre,
                "size_label": _taille_lisible(media.size_bytes),
                "width": media.width,
                "height": media.height,
                "duration_seconds": media.video_duration_seconds,
            }
        )
    return resultat


async def synchroniser_envois(session: AsyncSession, pub: Publication) -> list[PublicationDelivery]:
    """Une ligne d'envoi par réseau visé : créée, relancée si le réseau est revenu, annulée
    si le réseau a été retiré. Renvoie les lignes des réseaux visés, dans l'ordre."""
    existants = {
        e.platform_code: e
        for e in (
            await session.execute(
                select(PublicationDelivery).where(
                    PublicationDelivery.id_publications == pub.id_publications
                )
            )
        )
        .scalars()
        .all()
    }
    voulus = list(pub.platform_codes or [])
    for code in voulus:
        envoi = existants.get(code)
        if envoi is None:
            envoi = PublicationDelivery(
                id_publications=pub.id_publications,
                platform_code=code,
                status_code=ENVOI_EN_ATTENTE,
            )
            session.add(envoi)
            existants[code] = envoi
        elif envoi.status_code == ENVOI_ANNULE:
            envoi.status_code = ENVOI_EN_ATTENTE
    for code, envoi in existants.items():
        if code not in voulus and envoi.status_code == ENVOI_EN_ATTENTE:
            envoi.status_code = ENVOI_ANNULE
    await session.flush()
    return [existants[code] for code in voulus]


async def _droits(session: AsyncSession, utilisateur: User) -> frozenset[str]:
    return frozenset(await codes_de(session, utilisateur.id_users))


def _peut_approuver(pub: Publication, utilisateur: User, droits: frozenset[str]) -> bool:
    """`canApprove` : relire, et ne pas être l'auteur sauf droit de valider les siennes."""
    return DROIT_RELIRE in droits and (
        pub.id_users_author != utilisateur.id_users or DROIT_VALIDER_LES_SIENNES in droits
    )


def actions_permises(pub: Publication, utilisateur: User, droits: frozenset[str]) -> list[str]:
    """Ce que cet utilisateur peut faire de cette publication, dans son état actuel.

    L'écran s'en sert pour n'afficher que les boutons permis ; les routes appliquent les
    mêmes règles, donc un bouton caché n'est qu'un confort, jamais la protection.
    """
    statut = pub.status_code
    est_auteur = pub.id_users_author == utilisateur.id_users
    actions: list[str] = []
    if DROIT_LIRE in droits:
        actions.append("comment")
    if est_auteur and DROIT_CREER in droits and statut not in STATUTS_FINAUX:
        actions.append("edit")
        if statut in (STATUT_DRAFT, STATUT_CHANGES_REQUESTED):
            actions.append("submit")
    if DROIT_PUBLIER in droits and statut in (STATUT_APPROVED, STATUT_SCHEDULED, STATUT_FAILED):
        actions.append("reschedule")
    if statut == STATUT_REVIEW:
        if DROIT_RELIRE in droits:
            actions.append("request_changes")
        if _peut_approuver(pub, utilisateur, droits):
            actions.append("approve")
    if DROIT_PUBLIER in droits and statut in (STATUT_APPROVED, STATUT_SCHEDULED):
        actions.append("publish_now")
    if DROIT_PUBLIER in droits and statut in (STATUT_FAILED, STATUT_PARTIALLY_PUBLISHED):
        actions.append("retry")
    auteur_avant_approbation = (
        est_auteur
        and DROIT_CREER in droits
        and statut in (STATUT_DRAFT, STATUT_REVIEW, STATUT_CHANGES_REQUESTED)
    )
    if statut in STATUTS_RETIRABLES and (DROIT_PUBLIER in droits or auteur_avant_approbation):
        actions.append("withdraw")
    return actions


# ---------------------------------------------------------------------------
# Choix proposés à l'écran de rédaction
# ---------------------------------------------------------------------------


async def options(session: AsyncSession) -> PublicationOptionsRead:
    """PUB-5 et PUB-6 : les réseaux réellement raccordés et les vrais webinaires."""
    comptes = (
        await session.execute(
            select(SocialAccount)
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(SocialAccount.deleted_at.is_(None), SocialAccountStatus.code != STATUT_DEBRANCHE)
            .order_by(SocialAccount.id_social_accounts)
        )
    ).scalars().all()
    par_reseau: dict[int, list[AccountOptionRead]] = {}
    for compte in comptes:
        par_reseau.setdefault(compte.id_social_platforms, []).append(
            AccountOptionRead(
                id_social_accounts=compte.id_social_accounts, name=compte.account_display_name
            )
        )
    plateformes = (
        await session.execute(select(SocialPlatform).order_by(SocialPlatform.id_social_platforms))
    ).scalars().all()

    # Tous les webinaires à venir ou en brouillon (ceux qu'on veut promouvoir), puis les 200
    # plus récents parmi les passés et annulés : aucun webinaire éligible n'est écarté.
    base = (
        select(Webinar, WebinarStatus.code)
        .join(WebinarStatus, WebinarStatus.id_webinar_statuses == Webinar.id_webinar_statuses)
        .where(Webinar.deleted_at.is_(None))
    )
    a_venir = (
        await session.execute(
            base.where(WebinarStatus.code.in_(("draft", "scheduled"))).order_by(
                Webinar.starts_at.asc().nulls_first(), Webinar.id_webinars.asc()
            )
        )
    ).all()
    termines = (
        await session.execute(
            base.where(WebinarStatus.code.not_in(("draft", "scheduled")))
            .order_by(Webinar.starts_at.desc().nulls_last(), Webinar.id_webinars.desc())
            .limit(200)
        )
    ).all()
    webinaires = [*a_venir, *termines]
    roles = (
        await session.execute(
            select(WebinarPublicationType).order_by(WebinarPublicationType.sort_order)
        )
    ).scalars().all()

    return PublicationOptionsRead(
        sending_enabled=get_settings().PUBLICATION_SENDING_ENABLED,
        platforms=[
            PlatformOptionRead(
                code=p.code, label=p.label, accounts=par_reseau[p.id_social_platforms]
            )
            for p in plateformes
            if p.id_social_platforms in par_reseau
        ],
        webinars=[
            WebinarOptionRead(
                id_webinars=w.id_webinars, title=w.title, status_code=code, starts_at=w.starts_at
            )
            for w, code in webinaires
        ],
        webinar_roles=[WebinarRoleOptionRead(code=r.code, label=r.label) for r in roles],
    )


# ---------------------------------------------------------------------------
# Cycle de vie
# ---------------------------------------------------------------------------


async def _soumettre_et_notifier(
    session: AsyncSession,
    pub: Publication,
    auteur: User,
    *,
    comment: str | None = None,
    re_soumission: bool = False,
    label: str | None = None,
) -> None:
    pub.status_code = STATUT_REVIEW
    label = label or (
        "Renvoyée à la validation après correction" if re_soumission else "Envoyée à la validation"
    )
    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_SUBMITTED,
            label=label,
            comment=comment,
            id_users_author=auteur.id_users,
        )
    )
    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=auteur.id_users,
        entity_type="publication",
        entity_id=pub.id_publications,
    )
    destinataires = await _destinataires_validation(
        session, auteur=auteur, id_users_validator=pub.id_users_validator
    )
    reseaux = ", ".join(pub.platform_codes) if pub.platform_codes else "réseaux sociaux"
    verbe = (
        "a renvoyé pour validation"
        if re_soumission
        else "a programmé et envoyé à la validation"
    )
    for recipient_id in destinataires:
        await notification_service.creer(
            session,
            id_users_recipient=recipient_id,
            id_users_actor=auteur.id_users,
            notification_type=TYPE_VALIDATION_REQUEST,
            source_scope=SOURCE_INTERNAL,
            platform_code=None,
            title=f"Validation demandée — « {pub.title} »",
            body=f"{auteur.nom_affiche} {verbe} cette publication ({reseaux}).",
            requires_action=True,
            action_label="Voir et valider",
            action_url=f"/publications/{pub.id_publications}",
            entity_type="publication",
            entity_id=pub.id_publications,
        )


async def creer(
    session: AsyncSession, data: PublicationCreate, auteur: User
) -> PublicationDetailRead:
    await referentials_service.exiger_format(session, data.format_code)
    await referentials_service.verifier_formats_acceptes(
        session, data.format_code, list(data.platform_codes)
    )
    if data.scheduled_at is not None:
        _exiger_date_future(data.scheduled_at)
    await _exiger_validateur(session, data.id_users_validator, auteur)
    id_webinars, id_role = await _resoudre_webinaire(
        session, data.id_webinars, data.webinar_role_code
    )
    medias = await _normaliser_medias(session, data.media_items)

    caption = data.caption.strip()
    if not caption and data.captions_by_platform:
        caption = next(
            (v.strip() for v in data.captions_by_platform.values() if v.strip()), ""
        )

    pub = Publication(
        title=data.title.strip(),
        caption=caption,
        captions_by_platform=data.captions_by_platform,
        format_code=data.format_code,
        status_code=STATUT_DRAFT,
        platform_codes=list(dict.fromkeys(data.platform_codes)),
        hashtags=_extraire_hashtags(caption, data.hashtags),
        media_items=medias,
        scheduled_at=data.scheduled_at,
        id_users_author=auteur.id_users,
        id_users_validator=data.id_users_validator,
        id_webinars=id_webinars,
        id_webinar_publication_types=id_role,
    )
    session.add(pub)
    await session.flush()

    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_CREATED,
            label="Publication créée",
            id_users_author=auteur.id_users,
        )
    )

    if data.submit_for_validation:
        await _soumettre_et_notifier(session, pub, auteur, re_soumission=False)

    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, auteur)


async def modifier(
    session: AsyncSession, id_publications: int, data: PublicationUpdate, auteur: User
) -> PublicationDetailRead:
    """Modifie une publication.

    Le contenu (texte, réseaux, médias, format, webinaire) ne se modifie que par son auteur.
    Une publication déjà approuvée ou programmée dont le contenu change repart en
    validation : on ne publie pas autre chose que ce qui a été approuvé (PUB-2). Changer
    seulement la date ne demande pas de nouvelle validation, mais le droit de programmer.
    """
    # Verrou : le statut lu ici est celui sur lequel on écrit, même si le répartiteur ou un
    # relecteur agit en même temps.
    pub = await _obtenir_entite(session, id_publications, verrouiller=True)
    if pub.status_code in STATUTS_FINAUX:
        raise ConflictError("Une publication déjà publiée ou retirée ne peut plus être modifiée.")
    await _exiger_aucun_envoi_en_cours(session, pub)

    droits = await _droits(session, auteur)
    est_auteur = pub.id_users_author == auteur.id_users
    champs = data.model_fields_set
    champs_de_contenu = champs & {
        "title",
        "caption",
        "captions_by_platform",
        "format_code",
        "platform_codes",
        "hashtags",
        "media_items",
        "id_webinars",
        "webinar_role_code",
    }
    date_demandee = "scheduled_at" in champs
    touche_au_contenu = bool(champs_de_contenu) or "id_users_validator" in champs
    if touche_au_contenu and (not est_auteur or DROIT_CREER not in droits):
        raise PermissionDeniedError(
            "Seul l'auteur de la publication peut en modifier le contenu."
        )
    if date_demandee and not (
        DROIT_PUBLIER in droits or (est_auteur and DROIT_CREER in droits)
    ):
        raise PermissionDeniedError(
            f"Reprogrammer demande le droit « {DROIT_PUBLIER} » ou d'être l'auteur."
        )

    # Tout est vérifié avant la première écriture : un refus ne laisse rien de modifié.
    if data.format_code is not None:
        await referentials_service.exiger_format(session, data.format_code)
    if data.format_code is not None or data.platform_codes:
        await referentials_service.verifier_formats_acceptes(
            session,
            data.format_code or pub.format_code,
            list(data.platform_codes or pub.platform_codes),
        )
    if date_demandee and data.scheduled_at is not None and data.scheduled_at != pub.scheduled_at:
        _exiger_date_future(data.scheduled_at)
    if (
        date_demandee
        and data.scheduled_at is None
        and pub.status_code in (STATUT_APPROVED, STATUT_SCHEDULED)
    ):
        raise ApiError(
            "validation_error",
            "Une publication approuvée ou programmée a besoin d'une date : choisissez-en une "
            "nouvelle, ou retirez la publication.",
            status_code=422,
        )
    if "id_users_validator" in champs:
        await _exiger_validateur(session, data.id_users_validator, auteur)
    nouveau_webinaire: tuple[int | None, int | None] | None = None
    if "id_webinars" in champs or "webinar_role_code" in champs:
        # Une moitié omise garde sa valeur enregistrée ; `null` explicite la retire.
        id_effectif = data.id_webinars if "id_webinars" in champs else pub.id_webinars
        if "webinar_role_code" in champs:
            role_effectif = data.webinar_role_code
        elif id_effectif is None:
            role_effectif = None
        else:
            role_effectif = await _code_du_role(session, pub.id_webinar_publication_types)
        nouveau_webinaire = await _resoudre_webinaire(session, id_effectif, role_effectif)
    nouveaux_medias = (
        await _normaliser_medias(session, data.media_items, pub.media_items)
        if "media_items" in champs
        else None
    )

    contenu_modifie = False

    def _changer(attribut: str, valeur: Any) -> None:
        nonlocal contenu_modifie
        if getattr(pub, attribut) != valeur:
            setattr(pub, attribut, valeur)
            contenu_modifie = True

    if data.title is not None:
        _changer("title", data.title.strip())
    if data.caption is not None:
        ancienne_legende = pub.caption
        _changer("caption", data.caption.strip())
        # Les hashtags suivent la légende seulement si elle change et qu'on n'en donne pas.
        if data.hashtags is None and pub.caption != ancienne_legende:
            _changer("hashtags", _extraire_hashtags(pub.caption, None))
    if "captions_by_platform" in champs:
        _changer("captions_by_platform", data.captions_by_platform)
    if data.format_code is not None:
        _changer("format_code", data.format_code)
    if data.platform_codes:
        _changer("platform_codes", list(dict.fromkeys(data.platform_codes)))
    if data.hashtags is not None:
        _changer("hashtags", _extraire_hashtags(pub.caption, data.hashtags))
    if "media_items" in champs:
        _changer("media_items", nouveaux_medias)
    if nouveau_webinaire is not None:
        _changer("id_webinars", nouveau_webinaire[0])
        _changer("id_webinar_publication_types", nouveau_webinaire[1])

    date_modifiee = False
    if date_demandee and data.scheduled_at != pub.scheduled_at:
        pub.scheduled_at = data.scheduled_at
        date_modifiee = True
    if data.id_users_validator is not None:
        pub.id_users_validator = data.id_users_validator
    # Reprogrammer une publication « approuvée » (prête, jamais entrée dans la file) la met
    # en file : sans cela le répartiteur, qui ne lit que « programmée », l'ignorerait.
    if (
        date_modifiee
        and not contenu_modifie
        and pub.scheduled_at is not None
        and pub.status_code == STATUT_APPROVED
    ):
        pub.status_code = STATUT_SCHEDULED
        await synchroniser_envois(session, pub)

    deja_approuvee = pub.status_code in (STATUT_APPROVED, STATUT_SCHEDULED, STATUT_FAILED)
    if contenu_modifie and deja_approuvee:
        session.add(
            PublicationEvent(
                id_publications=pub.id_publications,
                kind=EVENT_MODIFIED,
                label="Contenu modifié après l'approbation",
                id_users_author=auteur.id_users,
            )
        )
        await _soumettre_et_notifier(
            session,
            pub,
            auteur,
            re_soumission=True,
            label="Renvoyée à la validation : le contenu a changé après l'approbation",
        )
    else:
        etiquette = (
            "Publication reprogrammée"
            if date_modifiee and not contenu_modifie
            else "Publication modifiée"
        )
        session.add(
            PublicationEvent(
                id_publications=pub.id_publications,
                kind=EVENT_MODIFIED,
                label=etiquette,
                id_users_author=auteur.id_users,
            )
        )
    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, auteur)


async def soumettre(
    session: AsyncSession,
    id_publications: int,
    auteur: User,
    *,
    id_users_validator: int | None = None,
    comment: str | None = None,
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications, verrouiller=True)
    if pub.id_users_author != auteur.id_users:
        raise PermissionDeniedError("Seul l'auteur peut envoyer sa publication à la validation.")
    if pub.status_code not in (STATUT_DRAFT, STATUT_CHANGES_REQUESTED):
        raise ConflictError("Seul un brouillon ou une publication en correction peut être soumis.")
    if pub.scheduled_at is not None:
        _exiger_date_future(pub.scheduled_at)
    re_soumission = pub.status_code == STATUT_CHANGES_REQUESTED
    # Le validateur retenu (celui demandé, sinon celui déjà choisi) doit pouvoir relire.
    await _exiger_validateur(session, id_users_validator or pub.id_users_validator, auteur)
    if id_users_validator is not None:
        pub.id_users_validator = id_users_validator

    await _soumettre_et_notifier(
        session, pub, auteur, comment=comment, re_soumission=re_soumission
    )
    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, auteur)


async def suggerer_correction(
    session: AsyncSession,
    id_publications: int,
    validateur: User,
    comment: str,
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications, verrouiller=True)
    if pub.status_code != STATUT_REVIEW:
        raise ConflictError("Cette publication n'est pas en attente de validation.")

    texte = comment.strip()
    if not texte:
        raise ApiError("empty_comment", "Le commentaire de correction ne peut pas être vide.")

    pub.status_code = STATUT_CHANGES_REQUESTED
    pub.id_users_validator = validateur.id_users

    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_CHANGES_REQUESTED,
            label="Correction suggérée",
            comment=texte,
            id_users_author=validateur.id_users,
        )
    )
    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=validateur.id_users,
        entity_type="publication",
        entity_id=pub.id_publications,
    )
    await notification_service.creer(
        session,
        id_users_recipient=pub.id_users_author,
        id_users_actor=validateur.id_users,
        notification_type=TYPE_CORRECTION_SUGGESTED,
        source_scope=SOURCE_INTERNAL,
        platform_code=None,
        title=f"Correction suggérée — « {pub.title} »",
        body=f"{validateur.nom_affiche} : « {texte} »",
        requires_action=True,
        action_label="Voir et corriger",
        action_url=f"/publications/{pub.id_publications}",
        entity_type="publication",
        entity_id=pub.id_publications,
    )

    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, validateur)


async def ajouter_commentaire(
    session: AsyncSession,
    id_publications: int,
    auteur: User,
    comment: str,
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    texte = comment.strip()
    if not texte:
        raise ApiError("empty_comment", "Le commentaire ne peut pas être vide.")

    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_COMMENT,
            label="Commentaire",
            comment=texte,
            id_users_author=auteur.id_users,
        )
    )

    # Notifier l'interlocuteur concerné.
    if auteur.id_users != pub.id_users_author:
        destinataires = [pub.id_users_author]
    else:
        destinataires = await _destinataires_validation(
            session, auteur=auteur, id_users_validator=pub.id_users_validator
        )
        destinataires = [uid for uid in destinataires if uid != auteur.id_users]

    for recipient_id in destinataires:
        await notification_service.creer(
            session,
            id_users_recipient=recipient_id,
            id_users_actor=auteur.id_users,
            notification_type=TYPE_TEAM_ACTIVITY,
            source_scope=SOURCE_INTERNAL,
            platform_code=None,
            title=f"Nouveau commentaire — « {pub.title} »",
            body=f"{auteur.nom_affiche} : « {texte} »",
            requires_action=False,
            action_label="Voir la discussion",
            action_url=f"/publications/{pub.id_publications}",
            entity_type="publication",
            entity_id=pub.id_publications,
        )

    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, auteur)


def _horodatage_lisible(quand: datetime) -> str:
    return quand.astimezone(UTC).strftime("%d/%m/%Y à %H:%M UTC")


async def approuver(
    session: AsyncSession,
    id_publications: int,
    validateur: User,
    data: ApprovePublicationInput,
) -> PublicationDetailRead:
    """Approuve une publication en validation, ou lance maintenant une publication prête.

    PUB-4 : approuver n'écrit plus « publiée ». La publication devient « programmée » (elle
    part à l'heure dite) ou « approuvée » (prête, mais l'envoi n'est pas activé). Le statut
    « publiée » est posé par le répartiteur, quand le réseau a répondu.
    """
    pub = await _obtenir_entite(session, id_publications, verrouiller=True)
    await _exiger_aucun_envoi_en_cours(session, pub)
    droits = await _droits(session, validateur)
    maintenant = datetime.now(UTC)
    commentaire = data.comment.strip() if data.comment and data.comment.strip() else None
    if data.publish_now and DROIT_PUBLIER not in droits:
        # « Publier maintenant » écrase la date prévue : toujours réservé à qui programme.
        raise PermissionDeniedError(f"Publier maintenant demande le droit « {DROIT_PUBLIER} ».")
    depuis_la_validation = pub.status_code == STATUT_REVIEW

    if pub.status_code == STATUT_REVIEW:
        if DROIT_RELIRE not in droits:
            raise PermissionDeniedError(f"Approuver demande le droit « {DROIT_RELIRE} ».")
        if not _peut_approuver(pub, validateur, droits):
            raise PermissionDeniedError(
                "Vous ne pouvez pas approuver votre propre publication sans le droit "
                f"« {DROIT_VALIDER_LES_SIENNES} »."
            )
    elif pub.status_code in (STATUT_APPROVED, STATUT_SCHEDULED):
        if not data.publish_now:
            raise ConflictError("Cette publication est déjà approuvée.")
        if DROIT_PUBLIER not in droits:
            raise PermissionDeniedError(f"Publier maintenant demande le droit « {DROIT_PUBLIER} ».")
    else:
        raise ConflictError("Cette publication n'est pas en attente de validation.")

    immediat = data.publish_now or pub.scheduled_at is None
    if not immediat and pub.scheduled_at is not None and pub.scheduled_at <= maintenant:
        raise ConflictError(
            "La date prévue est passée. Choisissez une nouvelle date, ou publiez maintenant."
        )

    envoi_actif = get_settings().PUBLICATION_SENDING_ENABLED
    reseaux = ", ".join(pub.platform_codes) if pub.platform_codes else "réseaux sociaux"
    pub.id_users_validator = validateur.id_users
    if immediat:
        pub.scheduled_at = maintenant
        if envoi_actif:
            pub.status_code = STATUT_SCHEDULED
            etiquette = "Approuvée : l'envoi part dans la minute"
            message = (
                f"{validateur.nom_affiche} a approuvé votre publication : elle part vers "
                f"{reseaux} dans la minute."
            )
        else:
            pub.status_code = STATUT_APPROVED
            etiquette = "Approuvée : prête, mais l'envoi n'est pas activé (rien n'est publié)"
            message = (
                f"{validateur.nom_affiche} a approuvé votre publication. L'envoi vers les "
                "réseaux n'est pas activé : rien n'a été publié."
            )
    else:
        assert pub.scheduled_at is not None  # garanti par `immediat`
        pub.status_code = STATUT_SCHEDULED
        quand = _horodatage_lisible(pub.scheduled_at)
        if envoi_actif:
            etiquette = f"Approuvée et programmée pour le {quand}"
            message = (
                f"{validateur.nom_affiche} a approuvé et programmé votre publication "
                f"pour le {quand}."
            )
        else:
            etiquette = (
                f"Approuvée et programmée pour le {quand} "
                "(envoi non activé : rien ne partira)"
            )
            message = (
                f"{validateur.nom_affiche} a approuvé votre publication pour le {quand}. L'envoi "
                "vers les réseaux n'est pas activé : rien ne partira à cette date."
            )

    envois = await synchroniser_envois(session, pub)
    if depuis_la_validation:
        # Un contenu corrigé après un échec repart : les réseaux en échec sont remis en file.
        # Ceux « à vérifier » restent tels quels (la publication a peut-être paru), et ceux
        # déjà publiés ne bougent pas.
        for envoi in envois:
            if envoi.status_code == ENVOI_ECHEC:
                envoi.status_code = ENVOI_EN_ATTENTE
                envoi.error_message = None
    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=validateur.id_users,
        entity_type="publication",
        entity_id=pub.id_publications,
    )
    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_APPROVED,
            label=etiquette,
            comment=commentaire,
            id_users_author=validateur.id_users,
        )
    )
    await notification_service.creer(
        session,
        id_users_recipient=pub.id_users_author,
        id_users_actor=validateur.id_users,
        notification_type=TYPE_PUBLICATION_APPROVED,
        source_scope=SOURCE_INTERNAL,
        platform_code=None,
        title=f"Publication approuvée — « {pub.title} »",
        body=message,
        requires_action=False,
        action_label="Voir la publication",
        action_url=f"/publications/{pub.id_publications}",
        entity_type="publication",
        entity_id=pub.id_publications,
    )

    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, validateur)


async def retirer(
    session: AsyncSession,
    id_publications: int,
    utilisateur: User,
    comment: str | None = None,
) -> PublicationDetailRead:
    """PUB-8 : abandonne une publication qui n'est pas encore partie.

    Définitif : pour la renvoyer, on en crée une autre. L'auteur peut retirer sa propre
    publication tant qu'elle n'est pas approuvée ; ensuite il faut le droit de publier.
    Une publication déjà parue (même sur un seul réseau) ne se retire pas d'ici : cela
    supprimerait la trace sans rien enlever sur le réseau.
    """
    # Verrou : si le répartiteur envoie cette publication, on attend son résultat au lieu de
    # la déclarer retirée alors qu'elle est partie.
    pub = await _obtenir_entite(session, id_publications, verrouiller=True)
    if pub.status_code == STATUT_WITHDRAWN:
        raise ConflictError("Cette publication est déjà retirée.")
    if pub.status_code not in STATUTS_RETIRABLES:
        raise ConflictError(
            "Cette publication est déjà parue : elle ne se retire pas d'ici. Supprimez-la sur "
            "le réseau."
        )
    etats = await _statuts_d_envoi(session, pub)
    if ENVOI_EN_COURS in etats:
        raise ConflictError(
            "Un envoi vers les réseaux est en cours pour cette publication : "
            "réessayez dans un instant."
        )
    if etats & {ENVOI_PUBLIE, ENVOI_INCERTAIN}:
        raise ConflictError(
            "Cette publication est déjà partie, ou son envoi est à vérifier, sur au moins un "
            "réseau : elle ne se retire pas d'ici. Vérifiez la Page."
        )
    droits = await _droits(session, utilisateur)
    est_auteur = pub.id_users_author == utilisateur.id_users
    auteur_avant_approbation = est_auteur and pub.status_code in (
        STATUT_DRAFT,
        STATUT_REVIEW,
        STATUT_CHANGES_REQUESTED,
    )
    if DROIT_PUBLIER not in droits and not auteur_avant_approbation:
        raise PermissionDeniedError(
            f"Retirer cette publication demande le droit « {DROIT_PUBLIER} »."
        )

    pub.status_code = STATUT_WITHDRAWN
    for envoi in (
        await session.execute(
            select(PublicationDelivery).where(
                PublicationDelivery.id_publications == pub.id_publications,
                PublicationDelivery.status_code == ENVOI_EN_ATTENTE,
            )
        )
    ).scalars():
        envoi.status_code = ENVOI_ANNULE
    texte = comment.strip() if comment and comment.strip() else None
    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_WITHDRAWN,
            label="Publication retirée avant l'envoi",
            comment=texte,
            id_users_author=utilisateur.id_users,
        )
    )
    if not est_auteur:
        await notification_service.creer(
            session,
            id_users_recipient=pub.id_users_author,
            id_users_actor=utilisateur.id_users,
            notification_type=TYPE_TEAM_ACTIVITY,
            source_scope=SOURCE_INTERNAL,
            platform_code=None,
            title=f"Publication retirée — « {pub.title} »",
            body=f"{utilisateur.nom_affiche} a retiré cette publication avant son envoi."
            + (f" Motif : « {texte} »" if texte else ""),
            requires_action=False,
            action_label="Voir la publication",
            action_url=f"/publications/{pub.id_publications}",
            entity_type="publication",
            entity_id=pub.id_publications,
        )
    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, utilisateur)


async def relancer(
    session: AsyncSession, id_publications: int, utilisateur: User
) -> PublicationDetailRead:
    """Remet en file une publication dont l'envoi a échoué, en tout ou en partie.

    Seuls les réseaux en échec ou « à vérifier » repartent ; ceux où la publication est déjà
    parue ne sont jamais renvoyés. Relancer un réseau « à vérifier » est un choix de
    l'utilisateur, qui doit d'abord avoir regardé la Page.
    """
    pub = await _obtenir_entite(session, id_publications, verrouiller=True)
    if pub.status_code not in (STATUT_FAILED, STATUT_PARTIALLY_PUBLISHED):
        raise ConflictError(
            "Seule une publication dont l'envoi a échoué, en tout ou en partie, "
            "peut être relancée."
        )
    if DROIT_PUBLIER not in await _droits(session, utilisateur):
        raise PermissionDeniedError(f"Relancer demande le droit « {DROIT_PUBLIER} ».")
    await _exiger_aucun_envoi_en_cours(session, pub)
    for envoi in (
        await session.execute(
            select(PublicationDelivery).where(
                PublicationDelivery.id_publications == pub.id_publications,
                PublicationDelivery.status_code.in_((ENVOI_ECHEC, ENVOI_INCERTAIN)),
            )
        )
    ).scalars():
        envoi.status_code = ENVOI_EN_ATTENTE
        envoi.error_message = None
    pub.status_code = STATUT_SCHEDULED
    pub.scheduled_at = datetime.now(UTC)
    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_SCHEDULED,
            label="Envoi relancé",
            id_users_author=utilisateur.id_users,
        )
    )
    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub, utilisateur)
