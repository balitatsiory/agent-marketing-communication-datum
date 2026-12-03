"""Relevés statistiques d'un webinaire (lot W4).

Chaque collecte ajoute un relevé daté : le précédent reste. La réponse de Zoom est gardée
**sans donnée personnelle** (ni nom, ni adresse) : seulement des totaux et des durées.
"""

from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, ConflictError
from app.modules.webinars import queries, service
from app.modules.webinars.constants import (
    STATUS_PAST,
    ZOOM_PAGE_SIZE,
    ZOOM_PAGES_MAX,
)
from app.modules.webinars.models import (
    Webinar,
    WebinarStatistic,
    WebinarStatisticType,
    WebinarStatisticValue,
)
from app.modules.webinars.schemas import StatisticRead, StatisticValueRead
from app.modules.zoom_accounts import service as zoom_accounts_service
from app.modules.zoom_accounts.zoom_client import ZoomClient

INSCRITS = "registrants"
PARTICIPANTS = "participants"
DUREE_MOYENNE = "average_duration_minutes"


async def _compter_inscrits(
    session: AsyncSession, client: ZoomClient, webinaire: Webinar
) -> dict[str, Any]:
    assert webinaire.id_zoom_accounts is not None
    page = await zoom_accounts_service.call_api(
        session,
        client,
        webinaire.id_zoom_accounts,
        "GET",
        f"/meetings/{webinaire.external_zoom_meeting_id}/registrants",
        params={"status": "approved", "page_size": ZOOM_PAGE_SIZE},
    )
    total = page.get("total_records")
    return {"total_records": len(page.get("registrants") or []) if total is None else int(total)}


async def _relever_participants(
    session: AsyncSession, client: ZoomClient, webinaire: Webinar
) -> dict[str, Any]:
    """Une personne revenue plusieurs fois compte une fois, ses durées s'additionnent."""
    assert webinaire.id_zoom_accounts is not None
    durees: dict[str, int] = {}
    connexions = 0
    jeton_page = ""
    for _ in range(ZOOM_PAGES_MAX):
        params: dict[str, str | int] = {"page_size": ZOOM_PAGE_SIZE}
        if jeton_page:
            params["next_page_token"] = jeton_page
        page = await zoom_accounts_service.call_api(
            session,
            client,
            webinaire.id_zoom_accounts,
            "GET",
            f"/past_meetings/{webinaire.external_zoom_meeting_id}/participants",
            params=params,
        )
        for entree in page.get("participants") or []:
            connexions += 1
            # La clé reste en mémoire : elle n'est jamais enregistrée.
            cle = str(
                entree.get("user_email") or entree.get("name") or entree.get("id") or connexions
            ).lower()
            durees[cle] = durees.get(cle, 0) + int(entree.get("duration") or 0)
        jeton_page = str(page.get("next_page_token") or "")
        if not jeton_page:
            break
    return {"total_records": connexions, "durations_seconds": list(durees.values())}


async def collect(session: AsyncSession, client: ZoomClient, id_webinars: int) -> StatisticRead:
    """Interroge Zoom et ajoute un relevé.

    Les participants ne sont demandés que pour un webinaire passé. Un refus de Zoom sur l'une
    des deux lectures est noté dans le relevé ; si les deux sont refusées, rien n'est écrit.

    Raises:
        NotFoundError, ConflictError (pas de réunion Zoom), ApiError (refus de Zoom).
    """
    webinaire = await service.charger(session, id_webinars, verrouiller=True)
    if webinaire.external_zoom_meeting_id is None or webinaire.id_zoom_accounts is None:
        raise ConflictError("Ce webinaire n'a pas de réunion Zoom à relever.")
    lectures = [("registrants", _compter_inscrits)]
    statut = queries.est_passe(
        await service.code_statut(session, webinaire),
        webinaire.starts_at,
        webinaire.duration_minutes,
    )
    if statut == STATUS_PAST:
        lectures.append(("participants", _relever_participants))

    brut: dict[str, Any] = {}
    refus: list[ApiError] = []
    for nom, lire in lectures:
        try:
            brut[nom] = await lire(session, client, webinaire)
        except ApiError as erreur:
            refus.append(erreur)
            brut[nom] = {"error": erreur.message}
    if len(refus) == len(lectures):
        raise refus[0]

    valeurs: dict[str, Decimal] = {}
    if "total_records" in brut["registrants"]:
        valeurs[INSCRITS] = Decimal(brut["registrants"]["total_records"])
    durees = brut.get("participants", {}).get("durations_seconds")
    if durees is not None:
        valeurs[PARTICIPANTS] = Decimal(len(durees))
        if durees:
            valeurs[DUREE_MOYENNE] = (Decimal(sum(durees)) / len(durees) / 60).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )

    types = {
        nature.code: nature.id_webinar_statistic_types
        for nature in (await session.execute(select(WebinarStatisticType))).scalars()
    }
    releve = WebinarStatistic(
        id_webinars=id_webinars, collected_at=datetime.now(UTC), raw_response_json=brut
    )
    session.add(releve)
    await session.flush()
    session.add_all(
        WebinarStatisticValue(
            id_webinar_statistics=releve.id_webinar_statistics,
            id_webinar_statistic_types=types[code],
            value=valeur,
        )
        for code, valeur in valeurs.items()
    )
    await session.flush()
    return (await _lire(session, id_webinars, releve.id_webinar_statistics))[0]


async def list_statistics(session: AsyncSession, id_webinars: int) -> list[StatisticRead]:
    """Les relevés du webinaire, du plus récent au plus ancien."""
    await service.charger(session, id_webinars)
    return await _lire(session, id_webinars)


async def _lire(
    session: AsyncSession, id_webinars: int, id_statistics: int | None = None
) -> list[StatisticRead]:
    requete = (
        select(WebinarStatistic)
        .where(WebinarStatistic.id_webinars == id_webinars)
        .order_by(
            WebinarStatistic.collected_at.desc(), WebinarStatistic.id_webinar_statistics.desc()
        )
    )
    if id_statistics is not None:
        requete = requete.where(WebinarStatistic.id_webinar_statistics == id_statistics)
    releves = (await session.execute(requete)).scalars().all()
    valeurs: dict[int, list[StatisticValueRead]] = {}
    lignes = await session.execute(
        select(WebinarStatisticValue, WebinarStatisticType)
        .join(
            WebinarStatisticType,
            WebinarStatisticType.id_webinar_statistic_types
            == WebinarStatisticValue.id_webinar_statistic_types,
        )
        .where(
            WebinarStatisticValue.id_webinar_statistics.in_(
                [releve.id_webinar_statistics for releve in releves]
            )
        )
        .order_by(WebinarStatisticType.sort_order)
    )
    for valeur, nature in lignes.all():
        valeurs.setdefault(valeur.id_webinar_statistics, []).append(
            StatisticValueRead(
                type_code=nature.code,
                label=nature.label,
                nature=nature.nature,
                is_summable=nature.is_summable,
                value=float(valeur.value),
            )
        )
    return [
        StatisticRead(
            id_webinar_statistics=releve.id_webinar_statistics,
            collected_at=releve.collected_at,
            values=valeurs.get(releve.id_webinar_statistics, []),
            warnings=[
                str(lecture["error"])
                for lecture in releve.raw_response_json.values()
                if "error" in lecture
            ],
        )
        for releve in releves
    ]
