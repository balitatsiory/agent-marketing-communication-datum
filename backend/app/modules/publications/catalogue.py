"""Liste générale des publications, statistiques, import et options de rédaction.

La liste mêle les publications du cycle (lignes « cycle », `cycle_resumes.py`) et les posts
importés des réseaux (lignes « platform »). Le cycle de vie lui-même est dans `cycle_service.py`.
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.pagination import PageParams
from app.modules.platforms.models import SocialPlatform
from app.modules.publications import cycle_resumes
from app.modules.publications.catalogue_schemas import (
    AccountImportItemRead,
    AccountOptionRead,
    PlatformOptionRead,
    PublicationImportResultRead,
    PublicationOptionsRead,
    PublicationStatsRead,
    PublicationSummaryRead,
    WebinarOptionRead,
    WebinarRoleOptionRead,
)
from app.modules.publications.constants import STATUT_PUBLISHED, STATUT_WITHDRAWN
from app.modules.publications.cycle_resumes import SOURCE_CYCLE
from app.modules.social_accounts import service as social_accounts_service
from app.modules.social_accounts.constants import STATUT_DEBRANCHE
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
    SocialPost,
)
from app.modules.users.models import User
from app.modules.webinars.models import Webinar, WebinarPublicationType, WebinarStatus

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
    cycle_items = await cycle_resumes.charger_resumes(session)
    # Un post déjà rattaché à une publication du cycle ne compte qu'une fois.
    posts_items = await _charger_posts_plateformes(
        session, await cycle_resumes.ids_posts_rattaches(session)
    )
    return [*cycle_items, *posts_items]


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
        if source_filtre in (SOURCE_CYCLE, "platform") and item.source != source_filtre:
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
    by_source: dict[str, int] = {SOURCE_CYCLE: 0, "platform": 0}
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


async def options(session: AsyncSession) -> PublicationOptionsRead:
    """PUB-5 et PUB-6 : les réseaux réellement raccordés et les vrais webinaires."""
    comptes = (
        (
            await session.execute(
                select(SocialAccount)
                .join(
                    SocialAccountStatus,
                    SocialAccountStatus.id_social_account_statuses
                    == SocialAccount.id_social_account_statuses_current,
                )
                .where(
                    SocialAccount.deleted_at.is_(None), SocialAccountStatus.code != STATUT_DEBRANCHE
                )
                .order_by(SocialAccount.id_social_accounts)
            )
        )
        .scalars()
        .all()
    )
    par_reseau: dict[int, list[AccountOptionRead]] = {}
    for compte in comptes:
        par_reseau.setdefault(compte.id_social_platforms, []).append(
            AccountOptionRead(
                id_social_accounts=compte.id_social_accounts, name=compte.account_display_name
            )
        )
    plateformes = (
        (await session.execute(select(SocialPlatform).order_by(SocialPlatform.id_social_platforms)))
        .scalars()
        .all()
    )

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
        (
            await session.execute(
                select(WebinarPublicationType).order_by(WebinarPublicationType.sort_order)
            )
        )
        .scalars()
        .all()
    )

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
