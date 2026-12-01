"""Logique métier du module Publications et workflow de validation avec notifications."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, ConflictError, NotFoundError
from app.core.pagination import PageParams
from app.modules.notifications import service as notification_service
from app.modules.notifications.constants import (
    SOURCE_INTERNAL,
    SOURCE_PLATFORM,
    TYPE_CORRECTION_SUGGESTED,
    TYPE_PUBLICATION_APPROVED,
    TYPE_PUBLICATION_PUBLISHED,
    TYPE_TEAM_ACTIVITY,
    TYPE_VALIDATION_REQUEST,
)
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.constants import (
    EVENT_APPROVED,
    EVENT_CHANGES_REQUESTED,
    EVENT_COMMENT,
    EVENT_CREATED,
    EVENT_MODIFIED,
    EVENT_PUBLISHED,
    EVENT_SUBMITTED,
    FORMATS_VALIDES,
    STATUT_CHANGES_REQUESTED,
    STATUT_DRAFT,
    STATUT_PUBLISHED,
    STATUT_REVIEW,
    STATUT_SCHEDULED,
    STATUT_WITHDRAWN,
)
from app.modules.publications.models import Publication, PublicationEvent
from app.modules.publications.schemas import (
    AccountImportItemRead,
    ApprovePublicationInput,
    PublicationCreate,
    PublicationDetailRead,
    PublicationEventRead,
    PublicationImportResultRead,
    PublicationStatsRead,
    PublicationSummaryRead,
    PublicationUpdate,
    ValidatorOptionRead,
)
from app.modules.social_accounts import service as social_accounts_service
from app.modules.social_accounts.constants import STATUT_DECONNECTE
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
    SocialPost,
)
from app.modules.users.models import User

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


async def _destinataires_validation(
    session: AsyncSession,
    *,
    auteur: User,
    id_users_validator: int | None,
) -> list[int]:
    """Détermine qui doit recevoir la demande de validation (utilisateur B)."""
    if id_users_validator is not None:
        cible = await session.get(User, id_users_validator)
        if cible is not None and cible.est_utilisable:
            return [cible.id_users]

    autres = (
        await session.execute(
            select(User.id_users).where(
                User.deleted_at.is_(None),
                User.is_active.is_(True),
                User.id_users != auteur.id_users,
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
    """Liste les membres actifs pouvant être sélectionnés comme validateur."""
    rows = (
        await session.execute(
            select(User)
            .where(User.deleted_at.is_(None), User.is_active.is_(True))
            .order_by(User.first_name.asc(), User.last_name.asc())
        )
    ).scalars().all()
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
        resumes.append(
            PublicationSummaryRead(
                id_publications=p.id_publications,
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
    session: AsyncSession, pub: Publication
) -> PublicationDetailRead:
    events = (
        await session.execute(
            select(PublicationEvent)
            .where(PublicationEvent.id_publications == pub.id_publications)
            .order_by(PublicationEvent.created_at.asc(), PublicationEvent.id_publication_events.asc())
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

    return PublicationDetailRead(
        **resume.model_dump(),
        captions_by_platform=pub.captions_by_platform,
        media_items=pub.media_items,
        events=event_reads,
    )


async def _obtenir_entite(session: AsyncSession, id_publications: int) -> Publication:
    pub = await session.get(Publication, id_publications)
    if pub is None or pub.deleted_at is not None:
        raise NotFoundError("Publication introuvable.")
    return pub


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


async def _charger_posts_plateformes(session: AsyncSession) -> list[PublicationSummaryRead]:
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
    sp_items = await _charger_posts_plateformes(session)
    return [*wf_items, *sp_items]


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
        if source_filtre in ("workflow", "platform") and item.source != source_filtre:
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
    by_source: dict[str, int] = {"workflow": 0, "platform": 0}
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
                SocialAccountStatus.code != STATUT_DECONNECTE,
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
                SocialAccountStatus.code != STATUT_DECONNECTE,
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


async def obtenir(session: AsyncSession, id_publications: int) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    return await _hydrater_detail(session, pub)


async def _soumettre_et_notifier(
    session: AsyncSession,
    pub: Publication,
    auteur: User,
    *,
    comment: str | None = None,
    re_soumission: bool = False,
) -> None:
    pub.status_code = STATUT_REVIEW
    label = "Renvoyée à la validation après correction" if re_soumission else "Envoyée à la validation"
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
    verbe = "a renvoyé pour validation" if re_soumission else "a programmé et envoyé à la validation"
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
    if data.format_code not in FORMATS_VALIDES:
        raise ApiError("invalid_format", f"Format inconnu : {data.format_code}.")

    caption = data.caption.strip()
    if not caption and data.captions_by_platform:
        first_caption = next((v.strip() for v in data.captions_by_platform.values() if v.strip()), "")
        caption = first_caption

    pub = Publication(
        title=data.title.strip(),
        caption=caption,
        captions_by_platform=data.captions_by_platform,
        format_code=data.format_code,
        status_code=STATUT_DRAFT,
        platform_codes=list(dict.fromkeys(data.platform_codes)),
        hashtags=_extraire_hashtags(caption, data.hashtags),
        media_items=data.media_items,
        scheduled_at=data.scheduled_at,
        id_users_author=auteur.id_users,
        id_users_validator=data.id_users_validator,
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
    return await _hydrater_detail(session, pub)


async def modifier(
    session: AsyncSession, id_publications: int, data: PublicationUpdate, auteur: User
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    if pub.status_code in (STATUT_PUBLISHED, STATUT_WITHDRAWN):
        raise ConflictError("Une publication déjà publiée ou retirée ne peut plus être modifiée.")

    if data.title is not None:
        pub.title = data.title.strip()
    if data.caption is not None:
        pub.caption = data.caption.strip()
        if data.hashtags is None:
            pub.hashtags = _extraire_hashtags(pub.caption, None)
    if data.captions_by_platform is not None:
        pub.captions_by_platform = data.captions_by_platform
    if data.platform_codes is not None and len(data.platform_codes) > 0:
        pub.platform_codes = list(dict.fromkeys(data.platform_codes))
    if data.hashtags is not None:
        pub.hashtags = _extraire_hashtags(pub.caption, data.hashtags)
    if data.scheduled_at is not None:
        pub.scheduled_at = data.scheduled_at
    if data.id_users_validator is not None:
        pub.id_users_validator = data.id_users_validator

    session.add(
        PublicationEvent(
            id_publications=pub.id_publications,
            kind=EVENT_MODIFIED,
            label="Publication modifiée",
            id_users_author=auteur.id_users,
        )
    )
    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub)


async def soumettre(
    session: AsyncSession,
    id_publications: int,
    auteur: User,
    *,
    id_users_validator: int | None = None,
    comment: str | None = None,
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    if pub.status_code not in (STATUT_DRAFT, STATUT_CHANGES_REQUESTED):
        raise ConflictError("Seul un brouillon ou une publication en correction peut être soumis.")
    re_soumission = pub.status_code == STATUT_CHANGES_REQUESTED
    if id_users_validator is not None:
        pub.id_users_validator = id_users_validator

    await _soumettre_et_notifier(
        session, pub, auteur, comment=comment, re_soumission=re_soumission
    )
    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub)


async def suggerer_correction(
    session: AsyncSession,
    id_publications: int,
    validateur: User,
    comment: str,
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    if pub.status_code in (STATUT_PUBLISHED, STATUT_WITHDRAWN):
        raise ConflictError("Impossible de suggérer une correction sur une publication déjà publiée.")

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
    return await _hydrater_detail(session, pub)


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
    return await _hydrater_detail(session, pub)


async def approuver(
    session: AsyncSession,
    id_publications: int,
    validateur: User,
    data: ApprovePublicationInput,
) -> PublicationDetailRead:
    pub = await _obtenir_entite(session, id_publications)
    if pub.status_code in (STATUT_PUBLISHED, STATUT_WITHDRAWN):
        raise ConflictError("Cette publication est déjà publiée ou retirée.")

    pub.id_users_validator = validateur.id_users
    publier_maintenant = data.publish_now or pub.scheduled_at is None

    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=validateur.id_users,
        entity_type="publication",
        entity_id=pub.id_publications,
    )

    if publier_maintenant:
        pub.status_code = STATUT_PUBLISHED
        pub.published_at = datetime.now(UTC)
        session.add(
            PublicationEvent(
                id_publications=pub.id_publications,
                kind=EVENT_PUBLISHED,
                label="Confirmée et publiée",
                comment=data.comment.strip() if data.comment and data.comment.strip() else None,
                id_users_author=validateur.id_users,
            )
        )
        primary_platform = pub.platform_codes[0] if pub.platform_codes else None
        reseaux = ", ".join(pub.platform_codes) if pub.platform_codes else "réseaux sociaux"
        await notification_service.creer(
            session,
            id_users_recipient=pub.id_users_author,
            id_users_actor=validateur.id_users,
            notification_type=TYPE_PUBLICATION_PUBLISHED,
            source_scope=SOURCE_PLATFORM if primary_platform else SOURCE_INTERNAL,
            platform_code=primary_platform,
            title=f"Publication publiée — « {pub.title} »",
            body=f"{validateur.nom_affiche} a confirmé et publié votre publication sur {reseaux}.",
            requires_action=False,
            action_label="Voir la publication",
            action_url=f"/publications/{pub.id_publications}",
            entity_type="publication",
            entity_id=pub.id_publications,
        )
    else:
        pub.status_code = STATUT_SCHEDULED
        session.add(
            PublicationEvent(
                id_publications=pub.id_publications,
                kind=EVENT_APPROVED,
                label="Approuvée et programmée",
                comment=data.comment.strip() if data.comment and data.comment.strip() else None,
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
            body=f"{validateur.nom_affiche} a approuvé et programmé votre publication.",
            requires_action=False,
            action_label="Voir la publication",
            action_url=f"/publications/{pub.id_publications}",
            entity_type="publication",
            entity_id=pub.id_publications,
        )

    await session.commit()
    await session.refresh(pub)
    return await _hydrater_detail(session, pub)
