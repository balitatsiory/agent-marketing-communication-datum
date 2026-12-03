"""Désinscription (lot N0, décisions D23 à D25).

Une désinscription vaut pour **toute l'adresse** : tous les webinaires, tous les messages.
L'adresse n'est pas gardée, seulement son empreinte à clé (`core.security.fingerprint`) : on
peut vérifier qu'une adresse est désabonnée, pas dresser la liste des désabonnés.

Le lien d'un e-mail porte un jeton signé fait de l'empreinte : l'adresse n'apparaît jamais dans
une URL.
"""

import hmac
from collections.abc import Iterable
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.security import fingerprint
from app.modules.newsletter.models import NewsletterUnsubscription

_LONGUEUR_SIGNATURE = 32


def empreinte(adresse: str) -> str:
    return fingerprint(adresse.strip().lower())


def _signature(valeur: str) -> str:
    return fingerprint(f"desabonnement:{valeur}")[:_LONGUEUR_SIGNATURE]


def jeton(adresse: str) -> str:
    valeur = empreinte(adresse)
    return f"{valeur}.{_signature(valeur)}"


def lien(adresse: str) -> str:
    """Adresse de la page de désinscription de ce destinataire."""
    return f"{get_settings().PUBLIC_APP_URL.rstrip('/')}/desabonnement/{jeton(adresse)}"


def lire_jeton(recu: str) -> str:
    """L'empreinte portée par le jeton.

    Raises:
        NotFoundError: jeton absent, tronqué ou falsifié.
    """
    valeur, _, signature = recu.partition(".")
    if not valeur or not hmac.compare_digest(signature, _signature(valeur)):
        raise NotFoundError("Ce lien de désinscription n'est pas valable.")
    return valeur


async def desabonnees(session: AsyncSession, adresses: Iterable[str]) -> set[str]:
    """Parmi ces adresses, celles qui ne doivent plus rien recevoir (en minuscules)."""
    par_empreinte = {empreinte(a): a.strip().lower() for a in adresses}
    if not par_empreinte:
        return set()
    lignes = await session.execute(
        select(NewsletterUnsubscription.email_fingerprint).where(
            NewsletterUnsubscription.email_fingerprint.in_(list(par_empreinte)),
            NewsletterUnsubscription.resubscribed_at.is_(None),
        )
    )
    return {par_empreinte[valeur] for (valeur,) in lignes.all()}


async def est_desabonnee(session: AsyncSession, valeur_empreinte: str) -> bool:
    trouve = await session.execute(
        select(NewsletterUnsubscription.id_newsletter_unsubscriptions).where(
            NewsletterUnsubscription.email_fingerprint == valeur_empreinte,
            NewsletterUnsubscription.resubscribed_at.is_(None),
        )
    )
    return trouve.first() is not None


async def desabonner(session: AsyncSession, valeur_empreinte: str) -> None:
    """Sans effet si l'adresse est déjà désabonnée."""
    if await est_desabonnee(session, valeur_empreinte):
        return
    maintenant = datetime.now(UTC)
    await session.execute(
        insert(NewsletterUnsubscription)
        .values(email_fingerprint=valeur_empreinte, unsubscribed_at=maintenant)
        .on_conflict_do_update(
            index_elements=["email_fingerprint"],
            set_={"unsubscribed_at": maintenant, "resubscribed_at": None},
        )
    )
    await session.flush()


async def reabonner(session: AsyncSession, valeur_empreinte: str) -> None:
    """Réabonnement demandé explicitement. Sans effet si l'adresse ne l'était pas."""
    ligne = (
        await session.execute(
            select(NewsletterUnsubscription)
            .where(NewsletterUnsubscription.email_fingerprint == valeur_empreinte)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if ligne is not None and ligne.resubscribed_at is None:
        ligne.resubscribed_at = datetime.now(UTC)
        await session.flush()
