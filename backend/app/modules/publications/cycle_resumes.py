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

from app.modules.platforms.models import SocialPlatform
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
    PUB_REMOVED,
    PUB_SCHEDULED,
)
from app.modules.publications.models_cibles import (
    DeliveryEventType,
    DeliveryStatus,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
    PublicationTargetHistory,
)
from app.modules.publications.schemas import PublicationSummaryRead
from app.modules.referentials.models import Format
from app.modules.social_accounts.models import SocialAccount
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
        if statut in CIBLES_EN_VIE_EXCLUES:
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

    resumes: list[PublicationSummaryRead] = []
    for pub, statut, format_code, auteur in lignes:
        statut_ancien = _STATUT_ANCIEN.get(statut, STATUT_DRAFT)
        legende = legendes.get(pub.id_publications, "")
        resumes.append(
            PublicationSummaryRead(
                id_publications=pub.id_publications,
                source=SOURCE_CYCLE,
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
                comment_count=0,
                created_at=pub.created_at,
                updated_at=pub.updated_at,
            )
        )
    return resumes
