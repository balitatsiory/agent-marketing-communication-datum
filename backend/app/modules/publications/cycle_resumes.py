"""Les publications du nouveau cycle, vues comme les lignes de la liste générale (lot P3b).

La liste générale, ses statistiques, le calendrier et le tableau de bord lisent des
`PublicationSummaryRead`. Ce module en fabrique à partir des tables cibles, avec la source
« cycle », pour que ces écrans montrent le nouveau circuit sans changer de forme.
"""

import re
from collections import defaultdict
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.media.models import Media
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.catalogue_schemas import PublicationSummaryRead
from app.modules.publications.constants import (
    STATUT_APPROVED,
    STATUT_CHANGES_REQUESTED,
    STATUT_DRAFT,
    STATUT_FAILED,
    STATUT_PARTIALLY_PUBLISHED,
    STATUT_PUBLISHED,
    STATUT_REVIEW,
    STATUT_SCHEDULED,
    STATUT_WITHDRAWN,
)
from app.modules.publications.cycle_constants import (
    CIBLES_EN_VIE_EXCLUES,
    EV_CIB_PUBLISHED,
    PUB_APPROVED,
    PUB_CANCELLED,
    PUB_DRAFT,
    PUB_FAILED,
    PUB_NEEDS_CORRECTION,
    PUB_PARTIALLY_PUBLISHED,
    PUB_PENDING_REVIEW,
    PUB_PUBLISHED,
    PUB_PUBLISHING,
    PUB_REJECTED,
    PUB_REMOVED,
    PUB_SCHEDULED,
)
from app.modules.publications.models_cibles import (
    DeliveryEventType,
    DeliveryStatus,
    PublicationMedia,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
    PublicationTargetHistory,
)
from app.modules.referentials.models import Format
from app.modules.social_accounts.models import SocialAccount, SocialPost
from app.modules.users.models import User

SOURCE_CYCLE = "cycle"

_HASHTAGS = re.compile(r"#\w+", re.UNICODE)

# Statuts du nouveau cycle, dans le vocabulaire que les écrans de liste connaissent.
_STATUT_ANCIEN: dict[str, str] = {
    PUB_DRAFT: STATUT_DRAFT,
    PUB_PENDING_REVIEW: STATUT_REVIEW,
    PUB_NEEDS_CORRECTION: STATUT_CHANGES_REQUESTED,
    PUB_APPROVED: STATUT_APPROVED,
    PUB_SCHEDULED: STATUT_SCHEDULED,
    PUB_PUBLISHING: STATUT_SCHEDULED,
    PUB_PUBLISHED: STATUT_PUBLISHED,
    PUB_PARTIALLY_PUBLISHED: STATUT_PARTIALLY_PUBLISHED,
    PUB_FAILED: STATUT_FAILED,
    PUB_REMOVED: STATUT_WITHDRAWN,
    PUB_CANCELLED: STATUT_WITHDRAWN,
    PUB_REJECTED: STATUT_WITHDRAWN,
}


def _initiales(utilisateur: User) -> str:
    return (
        f"{utilisateur.first_name[:1]}{utilisateur.last_name[:1]}".upper()
        or utilisateur.email[:2].upper()
    )


async def ids_posts_rattaches(session: AsyncSession) -> set[int]:
    """Posts importés qui sont l'envoi d'une publication du cycle : ils ne comptent qu'une fois."""
    identifiants = (
        await session.execute(
            select(PublicationTarget.id_social_posts).where(
                PublicationTarget.id_social_posts.is_not(None)
            )
        )
    ).scalars()
    return {identifiant for identifiant in identifiants if identifiant is not None}


async def charger_resumes(session: AsyncSession) -> list[PublicationSummaryRead]:
    """Une ligne par publication du cycle, tous statuts confondus."""
    lignes = (
        await session.execute(
            select(PublicationRecord, PublicationStatus.code, Format.code, User)
            .join(
                PublicationStatus,
                PublicationStatus.id_publication_statuses
                == PublicationRecord.id_publication_statuses,
            )
            .join(Format, Format.id_formats == PublicationRecord.id_formats)
            .join(User, User.id_users == PublicationRecord.id_users_created_by)
        )
    ).all()
    if not lignes:
        return []
    identifiants = [pub.id_publications for pub, *_ in lignes]
    termine = {
        pub.id_publications: statut in (PUB_CANCELLED, PUB_REMOVED, PUB_REJECTED)
        for pub, statut, *_ in lignes
    }

    cibles = (
        await session.execute(
            select(
                PublicationTarget.id_publications,
                SocialPlatform.code,
                SocialPlatform.sort_order,
                DeliveryStatus.code,
                PublicationTarget.description_publication_targets,
                PublicationTarget.current_scheduled_at_denormalized,
            )
            .join(
                SocialAccount,
                SocialAccount.id_social_accounts == PublicationTarget.id_social_accounts,
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .join(
                DeliveryStatus,
                DeliveryStatus.id_delivery_statuses == PublicationTarget.id_delivery_statuses,
            )
            .where(PublicationTarget.id_publications.in_(identifiants))
            .order_by(PublicationTarget.id_publication_targets)
        )
    ).all()
    reseaux: dict[int, list[str]] = defaultdict(list)
    legendes: dict[int, str] = {}
    departs: dict[int, list[datetime]] = defaultdict(list)
    for id_pub, code, _ordre, statut, description, depart in cibles:
        # Une publication vivante ne montre pas ses comptes annulés ; une publication annulée
        # garde les réseaux et la légende qu'elle visait, pour qu'on la retrouve.
        if statut in CIBLES_EN_VIE_EXCLUES and not termine.get(id_pub, False):
            continue
        if code not in reseaux[id_pub]:
            reseaux[id_pub].append(code)
        if description and id_pub not in legendes:
            legendes[id_pub] = description
        if depart is not None:
            departs[id_pub].append(depart)

    publiees = dict(
        (
            await session.execute(
                select(
                    PublicationTarget.id_publications,
                    func.max(PublicationTargetHistory.created_at),
                )
                .join(
                    PublicationTargetHistory,
                    PublicationTargetHistory.id_publication_targets
                    == PublicationTarget.id_publication_targets,
                )
                .join(
                    DeliveryEventType,
                    DeliveryEventType.id_delivery_event_types
                    == PublicationTargetHistory.id_delivery_event_types,
                )
                .where(
                    PublicationTarget.id_publications.in_(identifiants),
                    DeliveryEventType.code == EV_CIB_PUBLISHED,
                )
                .group_by(PublicationTarget.id_publications)
            )
        ).all()
    )

    mesures = {
        id_pub: (vues, reactions, commentaires, partages, derniere)
        for id_pub, vues, reactions, commentaires, partages, derniere in (
            await session.execute(
                select(
                    PublicationTarget.id_publications,
                    func.coalesce(func.sum(SocialPost.view_count), 0),
                    func.coalesce(func.sum(SocialPost.reaction_count), 0),
                    func.coalesce(func.sum(SocialPost.comment_count), 0),
                    func.coalesce(func.sum(SocialPost.share_count), 0),
                    func.max(SocialPost.last_synced_at),
                )
                .join(SocialPost, SocialPost.id_social_posts == PublicationTarget.id_social_posts)
                .where(PublicationTarget.id_publications.in_(identifiants))
                .group_by(PublicationTarget.id_publications)
            )
        ).all()
    }

    # Premier média visuel de chaque publication (image en priorité, sinon premier fichier).
    visuels: dict[int, str] = {}
    premier_media: dict[int, str] = {}
    medias_lignes = (
        await session.execute(
            select(PublicationMedia.id_publications, Media.storage_key, Media.file_type)
            .join(Media, Media.id_media == PublicationMedia.id_media)
            .where(
                PublicationMedia.id_publications.in_(identifiants),
                Media.deleted_at.is_(None),
            )
            .order_by(PublicationMedia.id_publications, PublicationMedia.carousel_position)
        )
    ).all()
    for id_pub, storage_key, file_type in medias_lignes:
        if not storage_key:
            continue
        if id_pub not in premier_media:
            premier_media[id_pub] = storage_key
        if id_pub not in visuels and (file_type or "").startswith("image/"):
            visuels[id_pub] = storage_key

    resumes: list[PublicationSummaryRead] = []
    for pub, statut, format_code, auteur in lignes:
        vues, reactions, commentaires, partages, synchro = mesures.get(
            pub.id_publications, (0, 0, 0, 0, None)
        )
        statut_ancien = _STATUT_ANCIEN.get(statut, STATUT_DRAFT)
        legende = legendes.get(pub.id_publications, "")
        resumes.append(
            PublicationSummaryRead(
                id_publications=pub.id_publications,
                source=SOURCE_CYCLE,
                media_storage_key=visuels.get(pub.id_publications)
                or premier_media.get(pub.id_publications),
                title=pub.title,
                caption=legende,
                format_code=format_code,
                status_code=statut_ancien,
                platform_codes=reseaux.get(pub.id_publications, []),
                hashtags=list(dict.fromkeys(_HASHTAGS.findall(legende))),
                scheduled_at=min(departs[pub.id_publications])
                if departs.get(pub.id_publications)
                else None,
                published_at=publiees.get(pub.id_publications),
                id_users_author=auteur.id_users,
                author_name=auteur.nom_affiche,
                author_initials=_initiales(auteur),
                id_users_validator=None,
                validator_name=None,
                view_count=int(vues),
                reaction_count=int(reactions),
                comment_count=int(commentaires),
                share_count=int(partages),
                last_synced_at=synchro,
                created_at=pub.created_at,
                updated_at=pub.updated_at,
            )
        )
    return resumes
