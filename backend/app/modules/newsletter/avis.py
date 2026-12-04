"""Prévenir les inscrits d'un report ou d'une annulation (WEB-9 à WEB-11).

Rien n'est envoyé d'ici : on dit s'il reste des inscrits à prévenir, avec quel modèle, et avec
quelles valeurs préremplir le message. Depuis WEB-13, un changement fait dans IAGORA s'annonce à
l'enregistrement (`annonce_changement`) ; ce qui reste à proposer vient surtout de zoom.us.

Tout est déduit de ce qui est déjà gardé (journal du webinaire, inscriptions, envois) :

* **la date que les inscrits connaissent** est celle en vigueur au plus tardif de ces moments :
  la validation, la première inscription, le dernier message de changement envoyé aux inscrits ;
* **un message de changement** compte s'il vise tous les inscrits, n'est ni annulé ni en
  échec, et qu'un message en a été accepté, part en ce moment ou partira à une date à venir :
  un essai à une adresse saisie ne fait pas disparaître la proposition ;
* après la date de la séance, il n'y a plus rien à proposer.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError
from app.modules.newsletter import envois, renderer, service
from app.modules.newsletter.constants import (
    CATEGORY_CHANGE_OR_CANCELLATION,
    SEND_STATUS_CANCELLED,
    SEND_STATUS_FAILED,
    SEND_STATUS_SCHEDULED,
)
from app.modules.newsletter.models import (
    MailCategory,
    MailTemplate,
    NewsletterSend,
    NewsletterSendRecipient,
    NewsletterSendStatus,
)
from app.modules.webinars.constants import STATUS_CANCELLED, STATUS_SCHEDULED
from app.modules.webinars.models import (
    Webinar,
    WebinarHistory,
    WebinarRegistration,
    WebinarStatus,
)

REPORT = "reschedule"
ANNULATION = "cancellation"
# Ce qui distingue les deux modèles de la catégorie : seul un report rappelle l'ancienne date.
VARIABLE_ANCIENNE_DATE = "ancienne_date"

_TEXTES = {
    REPORT: ("La séance change d'horaire", "Le contenu et le lien d'accès restent les mêmes."),
    ANNULATION: (
        "La séance est annulée",
        "Nous vous tiendrons informés si une nouvelle date est proposée.",
    ),
}


@dataclass(frozen=True)
class Avis:
    """Ce qu'il reste à dire aux inscrits. `kind` vide : rien."""

    kind: str | None = None
    recipient_count: int = 0
    id_mail_templates: int | None = None
    variables: dict[str, str] | None = None


def _utc(quand: datetime) -> datetime:
    return quand if quand.tzinfo else quand.replace(tzinfo=UTC)


@dataclass(frozen=True)
class _Ligne:
    """Une ligne du journal, avec la date de séance en vigueur à ce moment."""

    quand: datetime
    statut: str
    date_seance: datetime | None


async def _journal(session: AsyncSession, id_webinars: int) -> list[_Ligne]:
    lignes = await session.execute(
        select(WebinarHistory.created_at, WebinarStatus.code, WebinarHistory.new_starts_at)
        .join(
            WebinarStatus,
            WebinarStatus.id_webinar_statuses == WebinarHistory.id_webinar_statuses,
        )
        .where(WebinarHistory.id_webinars == id_webinars)
        .order_by(WebinarHistory.id_history_webinars)
    )
    resultat: list[_Ligne] = []
    date_seance: datetime | None = None
    for quand, statut, nouvelle in lignes.all():
        # Une ligne sans date n'est qu'un changement d'état : la date reste la précédente.
        date_seance = nouvelle or date_seance
        resultat.append(_Ligne(_utc(quand), statut, date_seance))
    return resultat


def _vaut_annonce() -> Any:
    """L'envoi a prévenu quelqu'un, est en train de le faire, ou le fera à sa date.

    Tout le reste laisse l'annonce à faire : rien d'accepté après un départ en panne, qu'il
    ait atteint le serveur d'envoi ou qu'il ait échoué avant (compte archivé).
    """
    maintenant = datetime.now(UTC)
    en_depart = exists().where(
        NewsletterSendRecipient.id_newsletter_sends == NewsletterSend.id_newsletter_sends,
        NewsletterSendRecipient.sending_until > maintenant,
    )
    programme = (NewsletterSendStatus.code == SEND_STATUS_SCHEDULED) & (
        NewsletterSend.scheduled_at > maintenant
    )
    return or_(NewsletterSend.delivered_count > 0, programme, en_depart)


async def _dernier_message(session: AsyncSession, id_webinars: int) -> datetime | None:
    quand = (
        await session.execute(
            select(func.max(NewsletterSend.created_at))
            .join(
                MailCategory, MailCategory.id_mail_categories == NewsletterSend.id_mail_categories
            )
            .join(
                NewsletterSendStatus,
                NewsletterSendStatus.id_newsletter_send_statuses
                == NewsletterSend.id_newsletter_send_statuses,
            )
            .where(
                NewsletterSend.id_webinars == id_webinars,
                NewsletterSend.is_webinar_audience.is_(True),
                MailCategory.code == CATEGORY_CHANGE_OR_CANCELLATION,
                NewsletterSendStatus.code.not_in((SEND_STATUS_CANCELLED, SEND_STATUS_FAILED)),
                _vaut_annonce(),
            )
        )
    ).scalar_one_or_none()
    return _utc(quand) if quand else None


async def modele_pour(session: AsyncSession, kind: str) -> int | None:
    """Le modèle en service de la catégorie qui convient, le plus récemment modifié d'abord."""
    identifiants = list(
        (
            await session.execute(
                select(MailTemplate.id_mail_templates)
                .join(
                    MailCategory, MailCategory.id_mail_categories == MailTemplate.id_mail_categories
                )
                .where(
                    MailCategory.code == CATEGORY_CHANGE_OR_CANCELLATION,
                    MailTemplate.deleted_at.is_(None),
                )
                .order_by(MailTemplate.updated_at.desc(), MailTemplate.id_mail_templates.desc())
            )
        )
        .scalars()
        .all()
    )
    versions = await service.versions_de(session, identifiants)
    for identifiant in identifiants:
        version = service.en_service(versions[identifiant])
        if version is None:
            continue
        texte = version.texte()
        cites = renderer.variables_de(texte.subject, texte.preheader or "", texte.body_html)
        if (VARIABLE_ANCIENNE_DATE in cites) == (kind == REPORT):
            return identifiant
    return None


def textes_par_defaut(kind: str) -> tuple[str, str]:
    """La nature du changement et le détail proposés pour ce cas."""
    return _TEXTES[kind]


def date_lisible(webinaire: Webinar, quand: datetime) -> str:
    """Comme les autres dates des messages, à l'heure du webinaire."""
    valeurs = service.valeurs_du_webinaire(
        Webinar(
            title=webinaire.title,
            starts_at=quand,
            timezone=webinaire.timezone,
            is_time_known=webinaire.is_time_known,
        )
    )
    heure = valeurs.get("heure")
    return f"{valeurs['date']} à {heure}" if heure else valeurs["date"]


# Ce qu'un message tire du début de la séance.
VARIABLES_DU_DEBUT = ("date", "heure", "fuseau")


def valeurs_de_la_seance(webinaire: Webinar, quand: datetime) -> dict[str, str]:
    """Date, heure et fuseau d'une séance qui n'est pas celle que porte la fiche."""
    valeurs = service.valeurs_du_webinaire(
        Webinar(
            title=webinaire.title,
            starts_at=quand,
            timezone=webinaire.timezone,
            is_time_known=webinaire.is_time_known,
        )
    )
    return {nom: valeurs[nom] for nom in VARIABLES_DU_DEBUT if nom in valeurs}


async def seance_annulee(session: AsyncSession, webinaire: Webinar) -> dict[str, str]:
    """Pour une annulation : la séance que les inscrits attendent, si la fiche en dit une autre.

    Vide : la date de la fiche est la bonne, ou aucune n'est connue.
    """
    connue = await date_connue(session, webinaire.id_webinars)
    if connue is None or (
        webinaire.starts_at is not None and _utc(connue) == _utc(webinaire.starts_at)
    ):
        return {}
    return valeurs_de_la_seance(webinaire, connue)


async def date_connue(session: AsyncSession, id_webinars: int) -> datetime | None:
    """La date de séance que les inscrits connaissent.

    C'est celle en vigueur au plus tardif de ces moments : la validation, la première
    inscription, le dernier message de changement. `None` : jamais validé, ou aucun inscrit.
    La date que porte la fiche aujourd'hui, même passée, n'y change rien.
    """
    journal = await _journal(session, id_webinars)
    validation = next((x.quand for x in journal if x.statut == STATUS_SCHEDULED), None)
    if validation is None:
        return None
    # Facultatif : sans aucun inscrit, le minimum est vide.
    premiere_inscription: datetime | None = (
        await session.execute(
            select(func.min(WebinarRegistration.registered_at)).where(
                WebinarRegistration.id_webinars == id_webinars,
                WebinarRegistration.email.is_not(None),
            )
        )
    ).scalar_one()
    if premiere_inscription is None:
        return None
    dernier_message = await _dernier_message(session, id_webinars)
    repere = max(validation, _utc(premiere_inscription), dernier_message or validation)
    return next(
        (x.date_seance for x in reversed(journal) if x.quand <= repere and x.date_seance), None
    )


async def avis_de_changement(
    session: AsyncSession, id_webinars: int, maintenant: datetime | None = None
) -> Avis:
    """Reste-t-il un report ou une annulation à annoncer aux inscrits ?

    Raises:
        NotFoundError: webinaire inconnu ou archivé.
    """
    maintenant = maintenant or datetime.now(UTC)
    webinaire = await session.get(Webinar, id_webinars)
    if webinaire is None or webinaire.deleted_at is not None:
        raise NotFoundError("Webinaire introuvable.")
    statut = await session.get(WebinarStatus, webinaire.id_webinar_statuses)
    code = statut.code if statut else ""
    if (
        code not in (STATUS_SCHEDULED, STATUS_CANCELLED)
        or webinaire.starts_at is None
        or _utc(webinaire.starts_at) <= maintenant
    ):
        return Avis()

    journal = await _journal(session, id_webinars)
    validation = next((x.quand for x in journal if x.statut == STATUS_SCHEDULED), None)
    if validation is None:  # jamais annoncé : un brouillon ne prévient personne
        return Avis()
    destinataires = await envois.inscrits(session, id_webinars)
    if not destinataires:
        return Avis()

    ancienne: datetime | None = None
    if code == STATUS_CANCELLED:
        dernier_message = await _dernier_message(session, id_webinars)
        annulation = next(
            (x.quand for x in reversed(journal) if x.statut == STATUS_CANCELLED), None
        )
        if annulation is None or (dernier_message is not None and dernier_message >= annulation):
            return Avis()
        kind = ANNULATION
    else:
        ancienne = await date_connue(session, id_webinars)
        if ancienne is None or _utc(ancienne) == _utc(webinaire.starts_at):
            return Avis()
        kind = REPORT

    nature, detail = _TEXTES[kind]
    variables = {"nature_du_changement": nature, "detail_du_changement": detail}
    if ancienne is not None:
        variables[VARIABLE_ANCIENNE_DATE] = date_lisible(webinaire, ancienne)
    if kind == ANNULATION:
        variables.update(await seance_annulee(session, webinaire))
    return Avis(
        kind=kind,
        recipient_count=len(destinataires),
        id_mail_templates=await modele_pour(session, kind),
        variables=variables,
    )
