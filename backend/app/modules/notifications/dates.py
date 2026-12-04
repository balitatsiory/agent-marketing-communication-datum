"""Dates écrites dans les phrases des notifications.

Elles sont figées à l'émission : sans fuseau connu, elles sont données à l'heure
d'Antananarivo (GMT+3), comme dans les messages aux inscrits.
"""

from datetime import datetime

from app.modules.newsletter import service as newsletter_service
from app.modules.webinars.models import Webinar


def _valeurs(quand: datetime, fuseau: str | None, heure_connue: bool) -> dict[str, str]:
    return newsletter_service.valeurs_du_webinaire(
        Webinar(title="", starts_at=quand, timezone=fuseau, is_time_known=heure_connue)
    )


def jour(quand: datetime, fuseau: str | None = None) -> str:
    """« jeudi 10 décembre 2026 »."""
    return _valeurs(quand, fuseau, False)["date"]


def heure_et_jour(quand: datetime, fuseau: str | None = None) -> str:
    """« 15 h 00 le jeudi 10 décembre 2026 (GMT+3) », à placer après « à »."""
    valeurs = _valeurs(quand, fuseau, True)
    return f"{valeurs['heure']} le {valeurs['date']} ({valeurs['fuseau']})"


def moment(quand: datetime, fuseau: str | None = None, heure_connue: bool = True) -> str:
    """« jeudi 10 décembre 2026 à 15 h 00 (GMT+3) »."""
    valeurs = _valeurs(quand, fuseau, heure_connue)
    if "heure" not in valeurs:
        return valeurs["date"]
    return f"{valeurs['date']} à {valeurs['heure']} ({valeurs['fuseau']})"
