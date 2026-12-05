"""Ce qu'aucune action ne déclenche : il faut regarder de temps en temps (module 04, NT4 ; D39).

Une publication non validée à moins de 24 heures de sa date, et un compte dont les statistiques
ne sont plus reçues depuis deux jours. Chaque cas est signalé une seule fois ; il peut revenir
si la date change ou si les données reprennent puis s'arrêtent de nouveau.

Rien n'est envoyé hors d'IAGORA : la boucle n'écrit que des notifications.
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.messages import veille as messagerie
from app.modules.notifications import dates
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import DONNEES_MANQUANTES, PUBLICATION_NON_VALIDEE
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.cycle_constants import (
    CIBLES_EN_VIE_EXCLUES,
    PUB_DRAFT,
    PUB_NEEDS_CORRECTION,
    PUB_PENDING_REVIEW,
)
from app.modules.publications.models_cibles import (
    DeliveryStatus,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
)
from app.modules.social_accounts.constants import STATUT_ACTIF
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
)
from app.modules.webhooks import service as webhooks

logger = logging.getLogger(__name__)

HEURES_AVANT_ECHEANCE = 24
JOURS_SANS_DONNEES = 2
# Réseaux dont les statistiques se lisent (voir `social_accounts.collecte`).
_RESEAUX_RELEVES = ("facebook", "instagram")
_NON_VALIDEES = (PUB_DRAFT, PUB_PENDING_REVIEW, PUB_NEEDS_CORRECTION)


async def publications_non_validees(session: AsyncSession, maintenant: datetime) -> int:
    """Signale à leur auteur les publications prévues bientôt et pas encore validées."""
    lignes = await session.execute(
        select(
            PublicationRecord.id_publications,
            PublicationRecord.title,
            PublicationRecord.id_users_created_by,
            func.min(PublicationTarget.current_scheduled_at_denormalized),
        )
        .join(
            PublicationStatus,
            PublicationStatus.id_publication_statuses == PublicationRecord.id_publication_statuses,
        )
        .join(
            PublicationTarget,
            PublicationTarget.id_publications == PublicationRecord.id_publications,
        )
        .outerjoin(
            DeliveryStatus,
            DeliveryStatus.id_delivery_statuses == PublicationTarget.id_delivery_statuses,
        )
        .where(
            PublicationStatus.code.in_(_NON_VALIDEES),
            DeliveryStatus.code.is_(None) | DeliveryStatus.code.not_in(CIBLES_EN_VIE_EXCLUES),
            PublicationTarget.current_scheduled_at_denormalized > maintenant,
            PublicationTarget.current_scheduled_at_denormalized
            <= maintenant + timedelta(hours=HEURES_AVANT_ECHEANCE),
        )
        .group_by(
            PublicationRecord.id_publications,
            PublicationRecord.title,
            PublicationRecord.id_users_created_by,
        )
    )
    signalees = 0
    for id_publications, titre, auteur, echeance in lignes.all():
        if echeance is None:  # écarté par la requête ; la colonne reste facultative
            continue
        repere = echeance.astimezone(UTC).isoformat()
        if await notifications.deja_signale(
            session,
            PUBLICATION_NON_VALIDEE,
            id_publications=id_publications,
            valeur=("echeance", repere),
        ):
            continue
        signalees += bool(
            await notifications.emettre(
                session,
                PUBLICATION_NON_VALIDEE,
                valeurs={"title": titre, "time": dates.heure_et_jour(echeance), "echeance": repere},
                auteur=auteur,
                id_publications=id_publications,
            )
        )
    return signalees


async def donnees_manquantes(session: AsyncSession, maintenant: datetime) -> int:
    """Signale les comptes actifs dont rien n'est reçu depuis deux jours ; solde les revenus."""
    dernier = (
        select(
            SocialAccountSync.id_social_accounts,
            func.max(SocialAccountSync.finished_at).label("recu"),
        )
        .where(
            SocialAccountSync.sync_kind == "statistics",
            SocialAccountSync.sync_outcome.is_not(None),
            SocialAccountSync.sync_outcome != "failed",
        )
        .group_by(SocialAccountSync.id_social_accounts)
        .subquery()
    )
    comptes = await session.execute(
        select(SocialAccount, SocialPlatform.label, dernier.c.recu)
        .join(
            SocialPlatform,
            SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
        )
        .join(
            SocialAccountStatus,
            SocialAccountStatus.id_social_account_statuses
            == SocialAccount.id_social_account_statuses_current,
        )
        .outerjoin(dernier, dernier.c.id_social_accounts == SocialAccount.id_social_accounts)
        .where(
            SocialAccount.deleted_at.is_(None),
            SocialAccountStatus.code == STATUT_ACTIF,
            SocialPlatform.code.in_(_RESEAUX_RELEVES),
        )
    )
    signales = 0
    for compte, reseau, recu in comptes.all():
        depuis = recu or compte.created_at
        jours = (maintenant - depuis).days
        if jours < JOURS_SANS_DONNEES:
            await notifications.solder(
                session, [DONNEES_MANQUANTES], id_social_accounts=compte.id_social_accounts
            )
            continue
        if await notifications.deja_signale(
            session,
            DONNEES_MANQUANTES,
            id_social_accounts=compte.id_social_accounts,
            depuis=depuis,
        ):
            continue
        signales += bool(
            await notifications.emettre(
                session,
                DONNEES_MANQUANTES,
                valeurs={
                    "platform": reseau,
                    "days": jours,
                    "details": f"Compte : {compte.account_display_name}.",
                },
                id_social_accounts=compte.id_social_accounts,
            )
        )
    return signales


async def passer(
    session: AsyncSession, maintenant: datetime | None = None, *, releves_actifs: bool = False
) -> int:
    """Un tour de veille. Valide la transaction et renvoie le nombre de cas signalés.

    Args:
        releves_actifs: les statistiques sont relevées automatiquement. Sinon leur absence est
            voulue, et on ne la signale pas.
    """
    maintenant = maintenant or datetime.now(UTC)
    # Ménage du même tour : les événements reçus ne se gardent pas indéfiniment.
    await webhooks.purger(session, get_settings().WEBHOOK_RETENTION_DAYS, maintenant)
    signales = await publications_non_validees(session, maintenant)
    signales += await messagerie.passer(session, maintenant)
    if releves_actifs:
        signales += await donnees_manquantes(session, maintenant)
    await session.commit()
    # Après la validation : ces appels à Meta ne doivent rien tenir verrouillé.
    if get_settings().ENVIRONMENT != "test":
        await messagerie.completer_les_noms(session)
    return signales


async def boucle(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    intervalle: float,
    arret: asyncio.Event | None = None,
    *,
    releves_actifs: bool = False,
) -> None:
    """Appelle `passer` jusqu'à ce que `arret` soit posé (arrêt du serveur)."""
    arret = arret or asyncio.Event()
    while not arret.is_set():
        try:
            async with fabrique_sessions() as session:
                await passer(session, releves_actifs=releves_actifs)
        except Exception:
            logger.exception("La veille des notifications est en erreur.")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(arret.wait(), timeout=intervalle)
