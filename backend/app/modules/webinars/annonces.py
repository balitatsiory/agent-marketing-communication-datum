"""Ce que l'équipe apprend d'un webinaire : créé, modifié, retiré (module 04, NT4 ; D38).

Aucune de ces fonctions ne valide la transaction.
"""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications import dates
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import (
    WEBINAIRE_CREE,
    WEBINAIRE_MODIFIE,
    WEBINAIRE_RETIRE,
)
from app.modules.webinars.models import Webinar, WebinarPublicationLink

# La date et le lien tels que l'équipe les connaît, avant un changement.
Repere = tuple[datetime | None, str | None]


def repere(webinaire: Webinar) -> Repere:
    return webinaire.starts_at, webinaire.join_url


def _seance(webinaire: Webinar, quand: datetime) -> str:
    return dates.moment(quand, webinaire.timezone, webinaire.is_time_known)


async def cree(session: AsyncSession, webinaire: Webinar, par: int) -> None:
    """À la validation d'un brouillon ; un import n'annonce rien."""
    maintenant = datetime.now(UTC)
    await notifications.emettre(
        session,
        WEBINAIRE_CREE,
        valeurs={
            "title": webinaire.title,
            "date": dates.jour(maintenant),
            "details": f"Séance le {_seance(webinaire, webinaire.starts_at)}."
            if webinaire.starts_at
            else None,
        },
        acteur=par,
        id_webinars=webinaire.id_webinars,
    )


async def modifie(
    session: AsyncSession, webinaire: Webinar, avant: Repere, par: int | None = None
) -> None:
    """La date, l'heure ou le lien d'un webinaire déjà validé ont changé."""
    ancienne, ancien_lien = avant
    changements = []
    if webinaire.starts_at != ancienne and webinaire.starts_at is not None:
        changements.append(f"séance le {_seance(webinaire, webinaire.starts_at)}")
    if webinaire.join_url != ancien_lien and ancien_lien:
        changements.append("nouveau lien d'accès")
    if not changements:
        return
    await notifications.emettre(
        session,
        WEBINAIRE_MODIFIE,
        valeurs={"title": webinaire.title, "change": ", ".join(changements)},
        acteur=par,
        id_webinars=webinaire.id_webinars,
    )


async def retire(session: AsyncSession, webinaire: Webinar, par: int) -> None:
    """Annulation ou archivage d'un webinaire validé dont la séance n'a pas eu lieu."""
    if webinaire.starts_at is not None and webinaire.starts_at <= datetime.now(UTC):
        return
    liees = await session.scalar(
        select(func.count())
        .select_from(WebinarPublicationLink)
        .where(WebinarPublicationLink.id_webinars == webinaire.id_webinars)
    )
    await notifications.emettre(
        session,
        WEBINAIRE_RETIRE,
        valeurs={"title": webinaire.title, "publications_count": int(liees or 0)},
        acteur=par,
        id_webinars=webinaire.id_webinars,
    )
