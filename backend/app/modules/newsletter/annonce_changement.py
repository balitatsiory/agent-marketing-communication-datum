"""L'annonce obligatoire d'un report ou d'une annulation (WEB-13 ; D32, D43 à D46).

Quand un webinaire validé a des inscrits et que sa séance est à venir, on n'enregistre ni une
nouvelle date ni une annulation sans envoyer, tout de suite, le message aux inscrits. S'il ne
peut pas partir (aucun compte d'envoi, aucun modèle en service, droit d'envoi absent), rien
n'est enregistré.

Un changement fait sur zoom.us ne passe pas par ici (D45) : IAGORA le découvre, et la fiche
propose seulement « Prévenir les inscrits » (`avis`).
"""

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError, ConflictError
from app.modules.email_accounts import service as comptes_envoi
from app.modules.newsletter import avis, envois, renderer, service
from app.modules.newsletter.constants import SEND_NEWSLETTERS, VARIABLE_PRENOM
from app.modules.newsletter.models import NewsletterSend
from app.modules.newsletter.schemas import NewsletterSendCreate
from app.modules.users.deps import codes_de
from app.modules.users.models import User
from app.modules.webinars.constants import STATUS_SCHEDULED
from app.modules.webinars.models import Webinar, WebinarStatus

logger = logging.getLogger(__name__)

REPORT = avis.REPORT
ANNULATION = avis.ANNULATION


@dataclass(frozen=True)
class Preparation:
    """Ce que l'écran montre avant d'enregistrer."""

    required: bool = False
    recipient_count: int = 0
    id_mail_templates: int | None = None
    template_name: str | None = None
    sender: str | None = None
    variables: dict[str, str] = field(default_factory=dict)
    needs_default_name: bool = False
    blockers: list[dict[str, str]] = field(default_factory=list)


def _utc(quand: datetime) -> datetime:
    return quand if quand.tzinfo else quand.replace(tzinfo=UTC)


def _minute(quand: datetime) -> datetime:
    return _utc(quand).replace(second=0, microsecond=0)


async def _annonce_due(
    session: AsyncSession, webinaire: Webinar, kind: str, nouvelle: datetime | None
) -> int:
    """Nombre d'inscrits à prévenir de ce changement ; zéro : rien d'obligatoire.

    Raises:
        ConflictError: la date serait effacée alors que des inscrits l'attendent.
    """
    statut = await session.get(WebinarStatus, webinaire.id_webinar_statuses)
    if statut is None or statut.code != STATUS_SCHEDULED:
        return 0
    maintenant = datetime.now(UTC)
    ancienne = webinaire.starts_at
    if kind == REPORT and (
        ancienne is None or (nouvelle is not None and _minute(ancienne) == _minute(nouvelle))
    ):
        return 0
    # La séance est attendue si sa date sur la fiche, ou celle que les inscrits connaissent,
    # est à venir : un changement resté sans annonce peut les avoir séparées.
    connue = await avis.date_connue(session, webinaire.id_webinars)
    dates = [d for d in (ancienne, connue) if d is not None]
    passee = bool(dates) and all(_utc(d) <= maintenant for d in dates)
    if kind == ANNULATION and passee:
        return 0
    if kind == REPORT and passee and (nouvelle is None or _utc(nouvelle) <= maintenant):
        return 0  # correction d'un historique : plus personne n'attend la séance
    nombre = len(await envois.inscrits(session, webinaire.id_webinars))
    if nombre and kind == REPORT and nouvelle is None:
        raise ConflictError(
            "Des inscrits attendent cette séance : indiquez la nouvelle date, ou annulez le "
            "webinaire."
        )
    return nombre


async def a_des_inscrits(session: AsyncSession, id_webinars: int) -> bool:
    return bool(await envois.inscrits(session, id_webinars))


async def _date_connue(session: AsyncSession, webinaire: Webinar, nouvelle: datetime | None) -> str:
    """La date que les inscrits connaissent, à citer comme ancienne.

    Un changement resté sans annonce (repris de zoom.us) laisse sur la fiche une date qu'ils
    n'ont jamais reçue de nous : c'est la précédente qu'il faut citer, sauf si l'on y revient.
    """
    assert webinaire.starts_at is not None  # vérifié par l'appelant
    connue = await avis.date_connue(session, webinaire.id_webinars)
    if connue is None or (nouvelle is not None and _minute(connue) == _minute(nouvelle)):
        connue = webinaire.starts_at
    return avis.date_lisible(webinaire, connue)


async def preparer(
    session: AsyncSession,
    webinaire: Webinar,
    kind: str,
    par: User,
    nouvelle: datetime | None = None,
) -> Preparation:
    """Faut-il annoncer, avec quel modèle et quel compte, et qu'est-ce qui empêche ?"""
    nombre = await _annonce_due(session, webinaire, kind, nouvelle)
    if not nombre:
        return Preparation()
    blocages: list[dict[str, str]] = []
    if SEND_NEWSLETTERS not in await codes_de(session, par.id_users):
        blocages.append(
            {
                "code": "send_right_missing",
                "message": "Prévenir les inscrits demande le droit « send_newsletters » : "
                "demandez à une personne qui l'a.",
            }
        )
    compte = await comptes_envoi.trouver_compte_par_defaut(session)
    if compte is None:
        blocages.append(
            {
                "code": "email_account_missing",
                "message": "Aucun compte d'envoi actif : configurez-en un avant d'enregistrer.",
            }
        )

    nature, detail = avis.textes_par_defaut(kind)
    variables = {"nature_du_changement": nature, "detail_du_changement": detail}
    if kind == REPORT and webinaire.starts_at is not None:
        variables[avis.VARIABLE_ANCIENNE_DATE] = await _date_connue(session, webinaire, nouvelle)
    if kind == ANNULATION:
        # La séance annulée est celle qu'ils attendent, pas une date reprise sans annonce.
        variables.update(await avis.seance_annulee(session, webinaire))

    nom_modele, a_un_prenom = None, False
    identifiant = await avis.modele_pour(session, kind)
    if identifiant is None:
        genre = "report" if kind == REPORT else "annulation"
        blocages.append(
            {
                "code": "template_missing",
                "message": f"Aucun modèle d'{genre} en service dans « Modèles de mail »."
                if kind == ANNULATION
                else f"Aucun modèle de {genre} en service dans « Modèles de mail ».",
            }
        )
    else:
        modele, _, _ = await service.charger_modele(session, identifiant)
        nom_modele = modele.name
        version = service.en_service(
            (await service.versions_de(session, [identifiant]))[identifiant]
        )
        if version is not None:
            texte = version.texte()
            cites = renderer.variables_de(texte.subject, texte.preheader or "", texte.body_html)
            sans_nom = [
                x for x in await envois.inscrits(session, webinaire.id_webinars) if not x.nom
            ]
            a_un_prenom = VARIABLE_PRENOM in cites and bool(sans_nom)

    return Preparation(
        required=True,
        recipient_count=nombre,
        id_mail_templates=identifiant,
        template_name=nom_modele,
        sender=compte.from_email if compte else None,
        variables=variables,
        needs_default_name=a_un_prenom,
        blockers=blocages,
    )


async def exiger(
    session: AsyncSession,
    webinaire: Webinar,
    kind: str,
    par: User,
    variables: dict[str, str] | None,
    nouvelle: datetime | None = None,
) -> NewsletterSendCreate | None:
    """À appeler **avant** de changer la fiche. Renvoie l'envoi à faire ensuite, ou `None`.

    Args:
        variables: le message validé à l'écran ; `None` : l'écran n'a rien demandé.

    Raises:
        ApiError: annonce obligatoire absente (`notice_required`) ou impossible.
    """
    pret = await preparer(session, webinaire, kind, par, nouvelle)
    if not pret.required:
        return None
    if pret.blockers:
        premier = pret.blockers[0]
        raise ApiError(premier["code"], premier["message"], 409)
    if variables is None:
        raise ApiError(
            "notice_required",
            f"{pret.recipient_count} inscrit(s) attendent cette séance : le report ou "
            "l'annulation doit leur être annoncé.",
            409,
        )
    assert pret.id_mail_templates is not None  # sinon un blocage a été levé
    saisies = {nom: valeur for nom, valeur in variables.items() if valeur.strip()}
    # Les dates annoncées ne se saisissent pas.
    return NewsletterSendCreate(
        id_mail_templates=pret.id_mail_templates,
        id_webinars=webinaire.id_webinars,
        webinar_audience=True,
        variables={**pret.variables, **saisies, **_fixes(pret)},
    )


def _fixes(pret: Preparation) -> dict[str, str]:
    """Les dates viennent de ce qu'IAGORA sait, jamais d'une saisie."""
    cles = (avis.VARIABLE_ANCIENNE_DATE, *avis.VARIABLES_DU_DEBUT)
    return {cle: pret.variables[cle] for cle in cles if cle in pret.variables}


async def _noter_l_echec(session: AsyncSession, id_newsletter_sends: int) -> None:
    """Un départ interrompu ne vaut pas annonce : l'envoi quitte « en cours ».

    Il se relance depuis la Boîte d'envois, et la fiche propose de nouveau de prévenir.
    """
    try:
        envoi = await session.get(NewsletterSend, id_newsletter_sends, with_for_update=True)
        if envoi is not None:
            await envois.recalculer(session, envoi, datetime.now(UTC))
            await session.commit()
    except Exception:
        logger.exception("Annonce %s : état non mis à jour après l'échec.", id_newsletter_sends)


async def envoyer(session: AsyncSession, envoi: NewsletterSendCreate, par: User) -> None:
    """Départ immédiat. Le changement et son annonce sont validés ensemble, puis le message part.

    Un message ne se rappelle pas : il ne part donc qu'une fois le changement enregistré. S'il
    n'est pas accepté, le changement reste, la personne en est avertie, et la fiche propose de
    nouveau « Prévenir les inscrits » quand rien n'est parti.

    Raises:
        ApiError: `notice_not_delivered`, après enregistrement.
    """
    # Tout ce qui peut être refusé l'est ici, avant que rien ne soit validé.
    detail = await envois.creer_envoi(session, envoi, par, partir=False)
    try:
        await envois.traiter(session, detail.id_newsletter_sends, tout=True)
    except Exception as erreur:
        logger.exception("Annonce %s : le départ a échoué.", detail.id_newsletter_sends)
        await _noter_l_echec(session, detail.id_newsletter_sends)
        raise ApiError(
            "notice_not_delivered",
            "Le changement est enregistré, mais l'envoi aux inscrits a échoué : vérifiez la "
            "« Boîte d'envois » avant de relancer.",
            502,
        ) from erreur
    apres = await service.obtenir_envoi(session, detail.id_newsletter_sends)
    manques = apres.recipient_count - apres.delivered_count
    if manques or not apres.recipient_count:
        raise ApiError(
            "notice_not_delivered",
            f"Le changement est enregistré, mais {manques} message(s) sur "
            f"{apres.recipient_count} n'ont pas été acceptés : voyez la « Boîte d'envois ».",
            502,
        )
