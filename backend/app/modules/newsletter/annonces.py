"""Ce que l'équipe apprend des envois (module 04, NT4 ; D34, D40).

* une confirmation ou un rappel qui n'a pas pu partir, après le dernier essai automatique : une
  alerte par envoi, avec le nombre d'inscrits concernés ;
* un envoi lancé par une personne, une fois terminé.

Aucune de ces fonctions ne valide la transaction.
"""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.newsletter.models import NewsletterSend, NewsletterSendRecipient
from app.modules.notifications import service as notifications
from app.modules.notifications.constants import (
    CONFIRMATION_NON_ENVOYEE,
    LOT_ENVOYE,
    RAPPEL_NON_ENVOYE,
)
from app.modules.webinars.models import Webinar


def _alerte(envoi: NewsletterSend) -> str | None:
    """Le type d'alerte d'un envoi automatique ; `None` pour un envoi lancé à la main."""
    if envoi.is_registration_confirmation:
        return CONFIRMATION_NON_ENVOYEE
    if envoi.id_newsletter_reminder_schedules is not None:
        return RAPPEL_NON_ENVOYE
    return None


async def non_envoye(
    session: AsyncSession, envoi: NewsletterSend, webinaire: Webinar | None, nombre: int
) -> None:
    """Une confirmation ou un rappel n'atteindra pas `nombre` inscrits."""
    code = _alerte(envoi)
    if code is None or webinaire is None or not nombre:
        return
    if await notifications.deja_signale(
        session,
        code,
        id_newsletter_sends=envoi.id_newsletter_sends,
        valeur=("recipient_count", str(nombre)),
    ):
        return
    # Le nombre a changé : l'alerte précédente de cet envoi est remplacée.
    await notifications.solder(session, [code], id_newsletter_sends=envoi.id_newsletter_sends)
    await notifications.emettre(
        session,
        code,
        valeurs={"title": webinaire.title, "recipient_count": nombre},
        id_webinars=webinaire.id_webinars,
        id_newsletter_sends=envoi.id_newsletter_sends,
    )


async def apres_depart(
    session: AsyncSession,
    envoi: NewsletterSend,
    webinaire: Webinar | None,
    lignes: Sequence[NewsletterSendRecipient],
) -> None:
    """Après un passage : les échecs définitifs, ou la fin d'un envoi lancé à la main."""
    # Un message encore entre les mains du serveur d'envoi n'a pas de résultat.
    en_attente = [
        x
        for x in lignes
        if not x.is_rejected
        and (x.sent_at is None or x.retry_after is not None or x.sending_until is not None)
    ]
    if _alerte(envoi) is not None:
        definitifs = [
            x
            for x in lignes
            if x.is_rejected
            or (
                x.sent_at is not None
                and not x.is_delivered
                and x.retry_after is None
                and x.sending_until is None
            )
        ]
        await non_envoye(session, envoi, webinaire, len(definitifs))
        return
    remis = sum(1 for x in lignes if x.is_delivered)
    if not envoi.is_manual or en_attente or not remis:
        return
    if await notifications.deja_signale(
        session, LOT_ENVOYE, id_newsletter_sends=envoi.id_newsletter_sends
    ):
        return
    await notifications.emettre(
        session,
        LOT_ENVOYE,
        valeurs={"subject": envoi.subject, "count": remis},
        acteur=envoi.id_users_created_by,
        id_webinars=envoi.id_webinars,
        id_newsletter_sends=envoi.id_newsletter_sends,
    )
