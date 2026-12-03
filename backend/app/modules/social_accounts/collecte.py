"""Relevé quotidien des statistiques et des publications parues de chaque compte (RES-1).

Une boucle (`boucle`) tourne dans le serveur quand `SOCIAL_COLLECTION_ENABLED` est vrai. À chaque
tour, `passer` relève ce qui ne l'a pas encore été dans la journée (UTC) : au plus un passage par
compte et par sorte, y compris quand une personne a déjà actualisé à la main. Seule une panne
passagère (quota, réseau indisponible) fait revenir plus tard dans la même journée.

Seuls les comptes actifs sont relevés : un compte à reconnecter attend une personne, qui a été
prévenue (`etats`). Chaque passage est inscrit au carnet, sans déclencheur : « Automatique ».
"""

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import ApiError
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts import service
from app.modules.social_accounts.constants import STATUT_ACTIF
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
)

logger = logging.getLogger(__name__)

SORTE_STATISTIQUES = "statistics"
SORTE_PUBLICATIONS = "posts"
# Réseaux dont la lecture est écrite (voir `stats_collector`).
_RESEAUX = ("facebook", "instagram")
# Les réseaux publient avec retard et corrigent : on relit toujours les derniers jours.
_JOURS_RELUS = 7
_JOURS_MAXIMUM = 30


@dataclass(frozen=True)
class Releve:
    """Un passage dû : un compte, une sorte, et la période à relire."""

    id_social_accounts: int
    sorte: str
    jours: int = _JOURS_MAXIMUM


def _du(dernier: SocialAccountSync | None, maintenant: datetime) -> bool:
    """Faut-il relever, connaissant le dernier passage de cette sorte sur ce compte ?"""
    debut_du_jour = maintenant.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if dernier is None:
        return True
    if dernier.finished_at is None:  # interrompu, ou en cours depuis peu
        return dernier.started_at <= maintenant - service.DUREE_MAX_D_UN_PASSAGE
    # Le délai avant un nouvel essai passe avant le changement de jour : minuit ne l'abrège pas.
    if dernier.retry_after is not None:
        return dernier.retry_after <= maintenant
    return dernier.started_at < debut_du_jour


async def _periode(session: AsyncSession, id_compte: int, aujourd_hui: date) -> int:
    """Nombre de jours à relire : depuis le dernier jour couvert, au moins `_JOURS_RELUS`."""
    couvert = (
        await session.execute(
            select(SocialAccountSync.covered_until_date)
            .where(
                SocialAccountSync.id_social_accounts == id_compte,
                SocialAccountSync.sync_kind == SORTE_STATISTIQUES,
                SocialAccountSync.sync_outcome == "succeeded",
                SocialAccountSync.covered_until_date.is_not(None),
            )
            .order_by(SocialAccountSync.covered_until_date.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if couvert is None:
        return _JOURS_MAXIMUM
    return min(_JOURS_MAXIMUM, max(_JOURS_RELUS, (aujourd_hui - couvert).days + 3))


async def _dernier_passage(
    session: AsyncSession, id_compte: int, sorte: str
) -> SocialAccountSync | None:
    return (
        await session.execute(
            select(SocialAccountSync)
            .where(
                SocialAccountSync.id_social_accounts == id_compte,
                SocialAccountSync.sync_kind == sorte,
            )
            .order_by(
                SocialAccountSync.started_at.desc(),
                SocialAccountSync.id_social_account_syncs.desc(),
            )
            .limit(1)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def releves_dus(session: AsyncSession, maintenant: datetime) -> list[Releve]:
    """Les passages à faire maintenant, pour les comptes actifs des réseaux qui savent lire."""
    comptes = (
        await session.execute(
            select(SocialAccount.id_social_accounts, SocialPlatform.supports_account_metrics)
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
                SocialAccountStatus.code == STATUT_ACTIF,
                SocialPlatform.code.in_(_RESEAUX),
            )
            .order_by(SocialAccount.id_social_accounts)
        )
    ).all()
    dus: list[Releve] = []
    for id_compte, a_des_mesures in comptes:
        sortes = [SORTE_STATISTIQUES] if a_des_mesures else []
        for sorte in [*sortes, SORTE_PUBLICATIONS]:
            if not _du(await _dernier_passage(session, id_compte, sorte), maintenant):
                continue
            jours = (
                await _periode(session, id_compte, maintenant.date())
                if sorte == SORTE_STATISTIQUES
                else _JOURS_MAXIMUM
            )
            dus.append(Releve(id_compte, sorte, jours))
    return dus


async def _encore_actif(session: AsyncSession, id_compte: int) -> bool:
    code = (
        await session.execute(
            select(SocialAccountStatus.code)
            .join(
                SocialAccount,
                SocialAccount.id_social_account_statuses_current
                == SocialAccountStatus.id_social_account_statuses,
            )
            .where(SocialAccount.id_social_accounts == id_compte)
        )
    ).scalar_one_or_none()
    return code == STATUT_ACTIF


async def relever(session: AsyncSession, releve: Releve, maintenant: datetime) -> bool:
    """Un passage, au nom de personne. Faux s'il n'a plus lieu d'être."""
    # Le passage précédent a pu découvrir que les clés ne répondent plus : on n'insiste pas.
    if not await _encore_actif(session, releve.id_social_accounts):
        return False
    # Depuis que la liste a été dressée, une personne a pu actualiser le compte à la main.
    dernier = await _dernier_passage(session, releve.id_social_accounts, releve.sorte)
    if not _du(dernier, maintenant):
        return False
    if releve.sorte == SORTE_STATISTIQUES:
        await service.synchroniser_statistiques_compte(
            session, releve.id_social_accounts, None, jours=releve.jours
        )
    else:
        await service.synchroniser_posts_compte(session, releve.id_social_accounts, None)
    return True


async def passer(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    *,
    maintenant: datetime | None = None,
    arret: asyncio.Event | None = None,
) -> int:
    """Fait les passages dus. Renvoie le nombre de passages menés à leur terme."""
    maintenant = maintenant or datetime.now(UTC)
    async with fabrique_sessions() as session:
        dus = await releves_dus(session, maintenant)
    faits = 0
    for releve in dus:
        if arret is not None and arret.is_set():
            break
        # Une session par passage : l'échec de l'un ne bloque pas les autres.
        async with fabrique_sessions() as session:
            try:
                faits += await relever(session, releve, maintenant)
            except ApiError as err:
                await session.rollback()
                logger.warning(
                    "Relevé « %s » du compte %s non fait : %s",
                    releve.sorte,
                    releve.id_social_accounts,
                    err.message,
                )
            except Exception:
                await session.rollback()
                logger.exception(
                    "Relevé « %s » du compte %s interrompu.",
                    releve.sorte,
                    releve.id_social_accounts,
                )
    return faits


async def boucle(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    intervalle: float,
    arret: asyncio.Event | None = None,
) -> None:
    """Appelle `passer` jusqu'à ce que `arret` soit posé (arrêt du serveur)."""
    arret = arret or asyncio.Event()
    logger.info(
        "Relevé quotidien des comptes activé (vérification toutes les %s).",
        timedelta(seconds=intervalle),
    )
    while not arret.is_set():
        try:
            await passer(fabrique_sessions, arret=arret)
        except Exception:
            logger.exception("Passage du relevé quotidien en erreur.")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(arret.wait(), timeout=intervalle)
