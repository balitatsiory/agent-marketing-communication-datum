"""Ce que l'équipe apprend quand un compte est raccordé ou retiré (module 04, NT4).

Aucune de ces fonctions ne valide la transaction.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications import service as notifications
from app.modules.notifications.constants import (
    COMPTE_AJOUTE,
    COMPTE_RETIRE,
    PUBLICATIONS_BLOQUEES_COMPTE,
)
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.cycle_constants import (
    CIB_AWAITING,
    CIB_SCHEDULED,
    PUB_APPROVED,
    PUB_PENDING_REVIEW,
    PUB_PUBLISHING,
    PUB_SCHEDULED,
)
from app.modules.publications.models_cibles import (
    DeliveryStatus,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
)
from app.modules.social_accounts.constants import STATUT_DEBRANCHE
from app.modules.social_accounts.models import SocialAccount, SocialAccountStatus
from app.modules.users.models import User

# Publications « prévues » : validées ou en attente de l'être. Un brouillon ne compte pas.
_PREVUES = (PUB_PENDING_REVIEW, PUB_APPROVED, PUB_SCHEDULED, PUB_PUBLISHING)


async def _reseau(session: AsyncSession, compte: SocialAccount) -> str:
    plateforme = await session.get(SocialPlatform, compte.id_social_platforms)
    return plateforme.label if plateforme else "réseau social"


async def compte_ajoute(session: AsyncSession, compte: SocialAccount, par: User) -> None:
    await notifications.emettre(
        session,
        COMPTE_AJOUTE,
        valeurs={
            "account_name": compte.account_display_name,
            "platform": await _reseau(session, compte),
        },
        acteur=par.id_users,
        id_social_accounts=compte.id_social_accounts,
    )


async def compte_retire(session: AsyncSession, compte: SocialAccount, par: User) -> None:
    """Le retrait, puis, à chaque auteur, ce qui ne partira plus."""
    await notifications.emettre(
        session,
        COMPTE_RETIRE,
        valeurs={
            "account_name": compte.account_display_name,
            "platform": await _reseau(session, compte),
        },
        acteur=par.id_users,
        id_social_accounts=compte.id_social_accounts,
    )
    # Les comptes qui empruntent ses clés ne partiront plus non plus.
    touches = (
        await session.execute(
            select(SocialAccount).where(
                SocialAccount.deleted_at.is_(None),
                or_(
                    SocialAccount.id_social_accounts == compte.id_social_accounts,
                    (SocialAccount.id_social_accounts_parent == compte.id_social_accounts)
                    & (SocialAccount.credential_mode == "inherited"),
                ),
            )
        )
    ).scalars()
    for touche in touches.all():
        await _publications_bloquees(session, touche, par)


async def cles_rendues(session: AsyncSession, id_parent: int) -> None:
    """Le parent a de nouveau des clés : ce qu'il bloquait chez ses emprunteurs peut partir.

    Un emprunteur débranché à part reste débranché : son avis demeure.
    """
    emprunteurs = (
        await session.execute(
            select(SocialAccount.id_social_accounts)
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(
                SocialAccount.id_social_accounts_parent == id_parent,
                SocialAccount.credential_mode == "inherited",
                SocialAccount.deleted_at.is_(None),
                SocialAccountStatus.code != STATUT_DEBRANCHE,
            )
        )
    ).scalars()
    for id_compte in emprunteurs.all():
        await notifications.solder(
            session, [PUBLICATIONS_BLOQUEES_COMPTE], id_social_accounts=id_compte
        )


async def _publications_bloquees(session: AsyncSession, compte: SocialAccount, par: User) -> None:
    lignes = await session.execute(
        select(
            PublicationRecord.id_users_created_by,
            func.count(func.distinct(PublicationRecord.id_publications)),
        )
        .join(
            PublicationTarget,
            PublicationTarget.id_publications == PublicationRecord.id_publications,
        )
        .join(
            DeliveryStatus,
            DeliveryStatus.id_delivery_statuses == PublicationTarget.id_delivery_statuses,
        )
        .join(
            PublicationStatus,
            PublicationStatus.id_publication_statuses == PublicationRecord.id_publication_statuses,
        )
        .where(
            PublicationTarget.id_social_accounts == compte.id_social_accounts,
            DeliveryStatus.code.in_((CIB_AWAITING, CIB_SCHEDULED)),
            PublicationStatus.code.in_(_PREVUES),
        )
        .group_by(PublicationRecord.id_users_created_by)
    )
    for auteur, nombre in lignes.all():
        await notifications.emettre(
            session,
            PUBLICATIONS_BLOQUEES_COMPTE,
            valeurs={"count": nombre, "account_name": compte.account_display_name},
            acteur=par.id_users,
            auteur=auteur,
            id_social_accounts=compte.id_social_accounts,
        )
