"""Création et départ des envois (lots N2 et N3).

Règles tenues ici :

- la version du modèle est prise **à l'envoi** (figée seulement pour les confirmations) ;
- les destinataires d'un envoi « inscrits du webinaire » sont pris à l'envoi ;
- une adresse désabonnée ne reçoit rien ;
- **jamais deux fois** : chaque destinataire est marqué « parti, résultat inconnu » et la marque
  est validée en base avant le départ. Une interruption ne relance donc rien toute seule.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.headerregistry import Address
from email.message import EmailMessage

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError, ConflictError, NotFoundError
from app.modules.email_accounts import service as comptes_envoi
from app.modules.email_accounts.schemas import EmailAccountRead
from app.modules.newsletter import annonces, desinscription, renderer, service, transport
from app.modules.newsletter.constants import (
    DELAIS_NOUVEL_ESSAI,
    DESTINATAIRES_MAX,
    ESSAIS_MAX,
    RETARD_RAPPEL_MAX_MINUTES,
    SEND_STATUS_CANCELLED,
    SEND_STATUS_FAILED,
    SEND_STATUS_IN_PROGRESS,
    SEND_STATUS_PARTIAL,
    SEND_STATUS_SCHEDULED,
    SEND_STATUS_SENT,
    VARIABLE_PRENOM,
    VARIABLES_FACULTATIVES,
)
from app.modules.newsletter.models import (
    MailTemplateVersionText,
    NewsletterReminderSchedule,
    NewsletterSend,
    NewsletterSendHistory,
    NewsletterSendRecipient,
    NewsletterSendStatus,
)
from app.modules.newsletter.schemas import NewsletterSendCreate, NewsletterSendDetailRead
from app.modules.publications.models_cibles import PublicationRecord
from app.modules.referentials.models import Language
from app.modules.users.models import User
from app.modules.webinars.models import Webinar, WebinarRegistration, WebinarStatus

logger = logging.getLogger(__name__)

RESULTAT_INCONNU = "Envoi interrompu : résultat inconnu."
# Temps pendant lequel un départ est réputé en cours : au-delà, il est abandonné.
DUREE_DU_DEPART = timedelta(minutes=15)


@dataclass
class Destinataire:
    email: str
    nom: str | None
    inscription: WebinarRegistration | None = None
    langue: str | None = None


def _utc(quand: datetime) -> datetime:
    return quand if quand.tzinfo else quand.replace(tzinfo=UTC)


def echeance_lisible(minutes: int) -> str:
    """Le mot du rappel : « Demain », « Dans une heure »."""
    if minutes == 1440:
        return "Demain"
    if minutes == 60:
        return "Dans une heure"
    if minutes % 1440 == 0:
        return f"Dans {minutes // 1440} jours"
    if minutes % 60 == 0:
        return f"Dans {minutes // 60} heures"
    return f"Dans {minutes} minutes"


async def inscrits(session: AsyncSession, id_webinars: int) -> list[Destinataire]:
    """Les inscrits à qui écrire : adresse connue, non effacés, non désabonnés."""
    lignes = (
        await session.execute(
            select(WebinarRegistration, Language.code)
            .outerjoin(Language, Language.id_languages == WebinarRegistration.id_languages)
            .where(
                WebinarRegistration.id_webinars == id_webinars,
                WebinarRegistration.email.is_not(None),
                WebinarRegistration.anonymized_at.is_(None),
            )
            .order_by(WebinarRegistration.email)
        )
    ).all()
    hors_liste = await desinscription.desabonnees(session, [i.email for i, _ in lignes if i.email])
    return [
        Destinataire(inscription.email.lower(), inscription.first_name, inscription, langue)
        for inscription, langue in lignes
        if inscription.email and inscription.email.lower() not in hors_liste
    ]


def valeurs_pour(communes: dict[str, str], destinataire: Destinataire) -> dict[str, str]:
    """Les valeurs propres à une personne : prénom, lien d'accès personnel, désinscription."""
    valeurs = dict(communes)
    valeurs["lien_desinscription"] = desinscription.lien(destinataire.email)
    if destinataire.nom:
        # Le prénom est le premier mot du nom : « Bonjour Mialy », pas « Mialy Rakoto ».
        valeurs[VARIABLE_PRENOM] = destinataire.nom.split()[0]
    inscription = destinataire.inscription
    if inscription is not None and inscription.zoom_join_url:
        valeurs["lien_acces"] = inscription.zoom_join_url
    return valeurs


def composer(
    compte: EmailAccountRead,
    texte: MailTemplateVersionText,
    valeurs: dict[str, str],
    destinataire: Destinataire,
) -> EmailMessage:
    """Le message d'un destinataire : texte d'abord, HTML en second.

    Raises:
        ApiError: une variable reste sans valeur. Un « {{variable}} » ne part jamais.
    """
    sujet = renderer.composer_objet(texte.subject, valeurs)
    html_rendu = renderer.rendre_html(texte.body_html, texte.subject, texte.preheader, valeurs)
    # Les commentaires HTML ne s'affichent pas : ce qu'ils citent ne compte pas.
    restantes = renderer.variables_de(sujet, renderer.MOTIF_COMMENTAIRE.sub("", html_rendu))
    if restantes:
        raise ApiError(
            "unresolved_variables",
            "Le message contient encore des variables sans valeur : " + ", ".join(restantes) + ".",
            422,
        )
    message = EmailMessage()
    message["Subject"] = sujet
    message["List-Unsubscribe"] = f"<{desinscription.lien(destinataire.email)}>"
    message["From"] = (
        Address(display_name=compte.from_name, addr_spec=compte.from_email)
        if compte.from_name
        else Address(addr_spec=compte.from_email)
    )
    message["To"] = (
        Address(display_name=destinataire.nom, addr_spec=destinataire.email)
        if destinataire.nom
        else Address(addr_spec=destinataire.email)
    )
    if compte.reply_to_email:
        message["Reply-To"] = Address(addr_spec=compte.reply_to_email)
    message.set_content(renderer.rendre_texte(html_rendu))
    message.add_alternative(html_rendu, subtype="html")
    return message


async def compte_expediteur(
    session: AsyncSession, id_email_accounts: int | None
) -> EmailAccountRead:
    """Le compte demandé, ou le compte d'envoi actif à défaut."""
    if id_email_accounts is not None:
        return await comptes_envoi.obtenir_compte(session, id_email_accounts)
    compte = await comptes_envoi.trouver_compte_par_defaut(session)
    if compte is None:
        raise ApiError(
            "email_account_missing",
            "Aucun compte d'envoi actif : configurez-en un avant d'envoyer.",
            409,
        )
    return compte


async def _statuts(session: AsyncSession) -> dict[str, int]:
    lignes = await session.execute(
        select(NewsletterSendStatus.code, NewsletterSendStatus.id_newsletter_send_statuses)
    )
    return dict(lignes.all())


async def code_statut(session: AsyncSession, envoi: NewsletterSend) -> str:
    statuts = await _statuts(session)
    return next(c for c, i in statuts.items() if i == envoi.id_newsletter_send_statuses)


async def poser_statut(
    session: AsyncSession,
    envoi: NewsletterSend,
    code: str,
    par: User | None = None,
    commentaire: str | None = None,
) -> None:
    """Change le statut et l'écrit au journal. Sans effet si rien ne change."""
    identifiant = (await _statuts(session))[code]
    deja = await session.scalar(
        select(func.count())
        .select_from(NewsletterSendHistory)
        .where(NewsletterSendHistory.id_newsletter_sends == envoi.id_newsletter_sends)
    )
    if deja and envoi.id_newsletter_send_statuses == identifiant and commentaire is None:
        return
    envoi.id_newsletter_send_statuses = identifiant
    session.add(
        NewsletterSendHistory(
            id_newsletter_sends=envoi.id_newsletter_sends,
            id_newsletter_send_statuses=identifiant,
            id_users_changed_by=par.id_users if par else None,
            commentaires_users=commentaire,
        )
    )
    await session.flush()


async def _webinaire(session: AsyncSession, id_webinars: int) -> Webinar:
    webinaire = await session.get(Webinar, id_webinars)
    if webinaire is None or webinaire.deleted_at is not None:
        raise NotFoundError("Webinaire introuvable.")
    return webinaire


async def _communes(
    session: AsyncSession, envoi: NewsletterSend, webinaire: Webinar | None
) -> dict[str, str]:
    """Valeurs partagées : celles du webinaire à l'instant de l'envoi, puis les saisies."""
    valeurs = service.valeurs_du_webinaire(webinaire) if webinaire else {}
    if envoi.id_newsletter_reminder_schedules is not None:
        rappel = await session.get(
            NewsletterReminderSchedule, envoi.id_newsletter_reminder_schedules
        )
        if rappel is not None:
            valeurs["echeance"] = echeance_lisible(rappel.minutes_before_send)
    return {**valeurs, **(envoi.variables_json or {})}


# ---------------------------------------------------------------------------
# Création
# ---------------------------------------------------------------------------


async def creer_envoi(
    session: AsyncSession, donnees: NewsletterSendCreate, par: User, *, partir: bool = True
) -> NewsletterSendDetailRead:
    """Envoie tout de suite, ou programme, un modèle dont une version est en service.

    Chacun reçoit son propre message : une copie cachée afficherait le même « Bonjour » à tout
    le monde et exposerait les adresses les unes aux autres.

    Args:
        partir: faux pour seulement enregistrer un envoi immédiat ; l'appelant le fait partir.
    """
    modele, categorie, _ = await service.charger_modele(session, donnees.id_mail_templates)
    versions = (await service.versions_de(session, [modele.id_mail_templates]))[
        modele.id_mail_templates
    ]
    version = service.en_service(versions)
    if version is None:
        raise ApiError(
            "mail_template_not_published",
            "Aucune version de ce modèle n'est en service.",
            409,
        )
    maintenant = datetime.now(UTC)
    if donnees.scheduled_at is not None and _utc(donnees.scheduled_at) <= maintenant:
        raise ApiError("schedule_in_the_past", "La date programmée doit être à venir.", 422)
    webinaire = (
        await _webinaire(session, donnees.id_webinars) if donnees.id_webinars is not None else None
    )
    if donnees.webinar_audience:
        if webinaire is None:
            raise ApiError("webinar_required", "Choisissez le webinaire des inscrits.", 422)
        if donnees.recipients:
            raise ApiError(
                "validation_error", "Les inscrits ou des adresses saisies, pas les deux.", 422
            )
    elif not donnees.recipients:
        raise ApiError("no_recipients", "Ajoutez au moins un destinataire.", 422)
    if len(donnees.recipients) > DESTINATAIRES_MAX:
        raise ApiError(
            "too_many_recipients",
            f"Un envoi est limité à {DESTINATAIRES_MAX} adresses saisies.",
            422,
        )
    if donnees.id_publications is not None and (
        await session.get(PublicationRecord, donnees.id_publications) is None
    ):
        raise ApiError("unknown_publication", "Publication inconnue.", 422)

    # N0 : une adresse désabonnée ne reçoit plus rien, même saisie à la main.
    ecartes = 0
    if donnees.webinar_audience:
        assert webinaire is not None
        cibles = await inscrits(session, webinaire.id_webinars)
        if not cibles and donnees.scheduled_at is None:
            raise ApiError("no_recipients", "Ce webinaire n'a aucun inscrit à qui écrire.", 422)
    else:
        hors_liste = await desinscription.desabonnees(
            session, [str(r.email) for r in donnees.recipients]
        )
        vues: dict[str, Destinataire] = {}
        for brut in donnees.recipients:
            adresse = str(brut.email).strip().lower()
            if adresse not in hors_liste:
                vues.setdefault(
                    adresse, Destinataire(adresse, (brut.display_name or "").strip() or None)
                )
        ecartes = len(hors_liste)
        cibles = list(vues.values())
        if not cibles:
            raise ApiError(
                "all_unsubscribed",
                "Toutes ces adresses sont désabonnées : rien ne leur sera envoyé.",
                422,
            )

    # NL-1 : un envoi exige de vraies valeurs. Ce qui n'est ni saisi ni fourni par le webinaire
    # bloque l'envoi, avant tout enregistrement.
    saisies = {nom: valeur.strip() for nom, valeur in donnees.variables.items() if valeur.strip()}
    communes = {**(service.valeurs_du_webinaire(webinaire) if webinaire else {}), **saisies}
    texte = version.texte()
    manquantes = [
        n
        for n in service.variables_a_renseigner(texte)
        if n not in communes and n not in VARIABLES_FACULTATIVES
    ]
    if manquantes:
        raise ApiError(
            "missing_variables",
            "Il manque des valeurs pour ce message : "
            + ", ".join(manquantes)
            + ". Saisissez-les, ou choisissez le webinaire qui les fournit.",
            422,
        )
    cites = renderer.variables_de(texte.subject, texte.preheader or "", texte.body_html)
    if VARIABLE_PRENOM in cites and VARIABLE_PRENOM not in communes:
        sans_nom = [c.email for c in cibles if not c.nom]
        if sans_nom:
            exemples = ", ".join(sans_nom[:5]) + (" …" if len(sans_nom) > 5 else "")
            raise ApiError(
                "missing_recipient_name",
                f"Le message s'adresse à chacun par son prénom : renseignez le nom de {exemples}, "
                "ou saisissez un prénom par défaut.",
                422,
            )

    compte = await compte_expediteur(session, donnees.id_email_accounts)
    for cible in cibles:
        composer(compte, version.texte(cible.langue), valeurs_pour(communes, cible), cible)

    envoi = NewsletterSend(
        id_mail_templates=modele.id_mail_templates,
        id_mail_categories=categorie.id_mail_categories,
        id_email_accounts=compte.id_email_accounts,
        id_newsletter_send_statuses=(await _statuts(session))[SEND_STATUS_SCHEDULED],
        subject=renderer.composer_objet(texte.subject, communes)[:200],
        event_title=(donnees.event_title or "").strip()
        or (webinaire.title[:200] if webinaire else None),
        template_name_denormalized=modele.name,
        template_version_denormalized=f"v{version.numero}",
        id_webinars=webinaire.id_webinars if webinaire else None,
        id_publications=donnees.id_publications,
        scheduled_at=donnees.scheduled_at or maintenant,
        is_manual=True,
        is_webinar_audience=donnees.webinar_audience,
        variables_json=saisies or None,
        recipient_count=0 if donnees.webinar_audience else len(cibles),
        id_users_created_by=par.id_users,
    )
    session.add(envoi)
    await session.flush()
    if not donnees.webinar_audience:
        session.add_all(
            NewsletterSendRecipient(
                id_newsletter_sends=envoi.id_newsletter_sends,
                email=cible.email,
                display_name=cible.nom,
            )
            for cible in cibles
        )
    await poser_statut(session, envoi, SEND_STATUS_SCHEDULED, par)
    await session.commit()

    if donnees.scheduled_at is None and partir:
        await traiter(session, envoi.id_newsletter_sends, tout=True)
    detail = await service.obtenir_envoi(session, envoi.id_newsletter_sends)
    return detail.model_copy(update={"excluded_unsubscribed": ecartes})


# ---------------------------------------------------------------------------
# Départ
# ---------------------------------------------------------------------------


async def _lignes(session: AsyncSession, id_newsletter_sends: int) -> list[NewsletterSendRecipient]:
    return list(
        (
            await session.execute(
                select(NewsletterSendRecipient)
                .where(NewsletterSendRecipient.id_newsletter_sends == id_newsletter_sends)
                .order_by(NewsletterSendRecipient.id_newsletter_send_recipients)
            )
        ).scalars()
    )


def en_depart(ligne: NewsletterSendRecipient, maintenant: datetime) -> bool:
    """Le message est entre les mains du serveur d'envoi : ne pas le reprendre."""
    return ligne.sending_until is not None and _utc(ligne.sending_until) > maintenant


def condition_a_envoyer(maintenant: datetime):  # type: ignore[no-untyped-def]
    """Jamais parti, ou nouvel essai dont l'heure est venue."""
    return or_(
        (NewsletterSendRecipient.sent_at.is_(None))
        & NewsletterSendRecipient.is_rejected.is_(False),
        (NewsletterSendRecipient.retry_after <= maintenant)
        & NewsletterSendRecipient.is_delivered.is_(False)
        & NewsletterSendRecipient.is_rejected.is_(False),
    )


async def recalculer(session: AsyncSession, envoi: NewsletterSend, maintenant: datetime) -> None:
    """Les cumuls et le statut viennent des lignes, jamais d'une saisie."""
    lignes = await _lignes(session, envoi.id_newsletter_sends)
    remis = sum(1 for ligne in lignes if ligne.is_delivered)
    envoi.recipient_count = len(lignes)
    envoi.delivered_count = remis
    if any(ligne.sent_at for ligne in lignes):
        envoi.sent_at = max(ligne.sent_at for ligne in lignes if ligne.sent_at)
    envoi.failure_note = next(
        (x.error_message for x in lignes if x.sent_at and not x.is_delivered), None
    )

    ouvert = False
    if envoi.is_registration_confirmation and envoi.id_webinars is not None:
        webinaire = await session.get(Webinar, envoi.id_webinars)
        ouvert = bool(webinaire and webinaire.starts_at and _utc(webinaire.starts_at) > maintenant)
    attente = any(ligne.sent_at is None and not ligne.is_rejected for ligne in lignes)
    commentaire = None
    # Une annulation est définitive : les résultats tardifs ne la remplacent pas.
    if await code_statut(session, envoi) == SEND_STATUS_CANCELLED:
        return
    if ouvert or attente:
        code = SEND_STATUS_IN_PROGRESS
    elif not lignes:
        code, commentaire = SEND_STATUS_CANCELLED, "Aucun destinataire."
    elif remis == len(lignes):
        code = SEND_STATUS_SENT
    elif remis == 0:
        code = SEND_STATUS_FAILED
    else:
        code = SEND_STATUS_PARTIAL
    await poser_statut(session, envoi, code, commentaire=commentaire)


async def _abandonner(session: AsyncSession, envoi: NewsletterSend, code: str, motif: str) -> None:
    envoi.failure_note = motif
    await poser_statut(session, envoi, code, commentaire=motif)
    await session.commit()


async def traiter(
    session: AsyncSession,
    id_newsletter_sends: int,
    maintenant: datetime | None = None,
    tout: bool = False,
) -> None:
    """Fait partir ce qui est dû pour un envoi, par paquets.

    Args:
        tout: enchaîne les paquets (envoi immédiat demandé par une personne).
    """
    maintenant = maintenant or datetime.now(UTC)
    while await _traiter_un_paquet(session, id_newsletter_sends, maintenant) and tout:
        pass


async def _traiter_un_paquet(
    session: AsyncSession, id_newsletter_sends: int, maintenant: datetime
) -> bool:
    """Vrai s'il reste des destinataires jamais tentés."""
    envoi = (
        await session.execute(
            select(NewsletterSend)
            .where(NewsletterSend.id_newsletter_sends == id_newsletter_sends)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if envoi is None:
        return False
    code = await code_statut(session, envoi)
    if code == SEND_STATUS_CANCELLED:
        return False

    rappel = envoi.id_newsletter_reminder_schedules is not None
    if (
        rappel
        and code == SEND_STATUS_SCHEDULED
        and envoi.scheduled_at is not None
        and _utc(envoi.scheduled_at) < maintenant - timedelta(minutes=RETARD_RAPPEL_MAX_MINUTES)
    ):
        if envoi.id_webinars is not None:
            await annonces.non_envoye(
                session,
                envoi,
                await session.get(Webinar, envoi.id_webinars),
                len(await inscrits(session, envoi.id_webinars)),
            )
        await _abandonner(session, envoi, SEND_STATUS_CANCELLED, "Heure du rappel dépassée.")
        return False

    webinaire = (
        await session.get(Webinar, envoi.id_webinars) if envoi.id_webinars is not None else None
    )
    if webinaire is not None and (rappel or envoi.is_registration_confirmation):
        statut_webinaire = await session.get(WebinarStatus, webinaire.id_webinar_statuses)
        if webinaire.deleted_at is not None or (
            statut_webinaire is not None and statut_webinaire.code == "cancelled"
        ):
            await _abandonner(session, envoi, SEND_STATUS_CANCELLED, "Webinaire annulé.")
            return False

    # Un départ qui n'a jamais rendu de résultat (arrêt du serveur) est clos : le message
    # reste « résultat inconnu » et n'est pas renvoyé tout seul.
    for ligne in await _lignes(session, id_newsletter_sends):
        if ligne.sending_until is not None and not en_depart(ligne, maintenant):
            ligne.sending_until = None

    if envoi.id_mail_templates is None:
        return False
    versions = (await service.versions_de(session, [envoi.id_mail_templates]))[
        envoi.id_mail_templates
    ]
    version = next(
        (
            v
            for v in versions
            if v.ligne.id_mail_template_versions == envoi.id_mail_template_versions
        ),
        None,
    ) or service.en_service(versions)
    if version is None:
        if webinaire is not None:
            await annonces.non_envoye(
                session, envoi, webinaire, len(await inscrits(session, webinaire.id_webinars))
            )
        await _abandonner(
            session, envoi, SEND_STATUS_FAILED, "Aucune version du modèle n'est en service."
        )
        return False
    envoi.id_mail_template_versions = version.ligne.id_mail_template_versions
    envoi.template_version_denormalized = f"v{version.numero}"

    constitue = bool(await _lignes(session, id_newsletter_sends))
    if envoi.is_webinar_audience and webinaire is not None and not constitue:
        session.add_all(
            NewsletterSendRecipient(
                id_newsletter_sends=id_newsletter_sends,
                email=cible.email,
                display_name=cible.nom,
                id_webinar_registrations=cible.inscription.id_webinar_registrations
                if cible.inscription
                else None,
            )
            for cible in await inscrits(session, webinaire.id_webinars)
        )
        await session.flush()

    pendants = list(
        (
            await session.execute(
                select(NewsletterSendRecipient)
                .where(
                    NewsletterSendRecipient.id_newsletter_sends == id_newsletter_sends,
                    condition_a_envoyer(maintenant),
                )
                .order_by(NewsletterSendRecipient.id_newsletter_send_recipients)
                .limit(DESTINATAIRES_MAX)
            )
        ).scalars()
    )
    hors_liste = await desinscription.desabonnees(session, [p.email for p in pendants])
    for ligne in [p for p in pendants if p.email.lower() in hors_liste]:
        await session.delete(ligne)
        pendants.remove(ligne)
    await session.flush()
    if not pendants:
        await recalculer(session, envoi, maintenant)
        await annonces.apres_depart(
            session, envoi, webinaire, await _lignes(session, id_newsletter_sends)
        )
        await session.commit()
        return False

    compte = await compte_expediteur(session, envoi.id_email_accounts)
    communes = await _communes(session, envoi, webinaire)
    messages: list[EmailMessage] = []
    partants: list[NewsletterSendRecipient] = []
    for ligne in pendants:
        inscription = (
            await session.get(WebinarRegistration, ligne.id_webinar_registrations)
            if ligne.id_webinar_registrations is not None
            else None
        )
        langue = None
        if inscription is not None and inscription.id_languages is not None:
            langue_lue = await session.get(Language, inscription.id_languages)
            langue = langue_lue.code if langue_lue else None
        destinataire = Destinataire(ligne.email, ligne.display_name, inscription, langue)
        try:
            messages.append(
                composer(
                    compte,
                    version.texte(langue),
                    valeurs_pour(communes, destinataire),
                    destinataire,
                )
            )
        except ApiError as erreur:
            ligne.sent_at = maintenant
            ligne.is_rejected = True
            ligne.error_message = erreur.message
        else:
            partants.append(ligne)

    # Marqués avant le départ : une interruption ne doit rien renvoyer toute seule.
    for ligne in partants:
        ligne.sent_at = maintenant
        ligne.attempts += 1
        ligne.retry_after = None
        ligne.error_message = RESULTAT_INCONNU
        ligne.sending_until = datetime.now(UTC) + DUREE_DU_DEPART
    await poser_statut(session, envoi, SEND_STATUS_IN_PROGRESS)
    await session.commit()

    try:
        resultats = (
            await transport.envoyer(session, compte.id_email_accounts, messages) if messages else []
        )
    except Exception:
        # La tentative est finie : le résultat reste inconnu, mais la relance redevient possible.
        for ligne in partants:
            ligne.sending_until = None
        await session.commit()
        raise
    # Relu sous verrou : une annulation a pu être posée pendant le transport.
    envoi = await _verrouiller(session, id_newsletter_sends)
    annule = await code_statut(session, envoi) == SEND_STATUS_CANCELLED
    automatique = get_settings().NEWSLETTER_AUTOMATIC_SENDING
    for ligne, resultat in zip(partants, resultats, strict=True):
        ligne.is_delivered = resultat.ok
        ligne.error_message = None if resultat.ok else resultat.message
        ligne.sending_until = None
        if not resultat.ok and not annule:
            if ligne.attempts >= ESSAIS_MAX:
                ligne.is_rejected = True
            elif automatique:
                delai = DELAIS_NOUVEL_ESSAI[min(ligne.attempts, len(DELAIS_NOUVEL_ESSAI)) - 1]
                ligne.retry_after = maintenant + timedelta(minutes=delai)
    await session.flush()
    await recalculer(session, envoi, maintenant)
    if not annule:
        await annonces.apres_depart(
            session, envoi, webinaire, await _lignes(session, id_newsletter_sends)
        )
    reste = await session.scalar(
        select(func.count())
        .select_from(NewsletterSendRecipient)
        .where(
            NewsletterSendRecipient.id_newsletter_sends == id_newsletter_sends,
            NewsletterSendRecipient.sent_at.is_(None),
            NewsletterSendRecipient.is_rejected.is_(False),
        )
    )
    await session.commit()
    logger.info(
        "Envoi %s : %s message(s) accepté(s) sur %s",
        id_newsletter_sends,
        sum(1 for r in resultats if r.ok),
        len(messages),
    )
    return bool(reste) and not annule


# ---------------------------------------------------------------------------
# Annulation et relance
# ---------------------------------------------------------------------------


async def _verrouiller(session: AsyncSession, id_newsletter_sends: int) -> NewsletterSend:
    envoi = (
        await session.execute(
            select(NewsletterSend)
            .where(NewsletterSend.id_newsletter_sends == id_newsletter_sends)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if envoi is None:
        raise NotFoundError("Envoi introuvable.")
    return envoi


async def annuler(
    session: AsyncSession, id_newsletter_sends: int, par: User, motif: str | None
) -> NewsletterSendDetailRead:
    """Annule un envoi programmé ou en cours. Ce qui est parti ne se rappelle pas."""
    envoi = await _verrouiller(session, id_newsletter_sends)
    if envoi.is_registration_confirmation:
        raise ConflictError("Le lot des confirmations d'inscription ne s'annule pas.")
    if await code_statut(session, envoi) not in (SEND_STATUS_SCHEDULED, SEND_STATUS_IN_PROGRESS):
        raise ConflictError("Seul un envoi programmé ou en cours s'annule.")
    for ligne in await _lignes(session, id_newsletter_sends):
        ligne.retry_after = None
    await poser_statut(session, envoi, SEND_STATUS_CANCELLED, par, (motif or "").strip() or None)
    await session.commit()
    return await service.obtenir_envoi(session, id_newsletter_sends)


async def relancer(
    session: AsyncSession, id_newsletter_sends: int, par: User
) -> NewsletterSendDetailRead:
    """Renvoie aux seuls destinataires en échec (NL-5)."""
    envoi = await _verrouiller(session, id_newsletter_sends)
    if await code_statut(session, envoi) == SEND_STATUS_CANCELLED:
        raise ConflictError("Un envoi annulé ne se relance pas.")
    maintenant = datetime.now(UTC)
    non_remis = [
        ligne
        for ligne in await _lignes(session, id_newsletter_sends)
        if ligne.sent_at is not None and not ligne.is_delivered
    ]
    # Un départ en cours n'est pas un échec : le renvoyer ferait un doublon.
    en_echec = [ligne for ligne in non_remis if not en_depart(ligne, maintenant)]
    if not en_echec:
        if non_remis:
            raise ConflictError("L'envoi est en cours : attendez son résultat avant de relancer.")
        raise ConflictError("Aucun destinataire en échec.")
    for ligne in en_echec:
        ligne.sent_at = None
        ligne.is_rejected = False
        ligne.retry_after = None
    await poser_statut(
        session, envoi, SEND_STATUS_IN_PROGRESS, par, f"Relance de {len(en_echec)} destinataire(s)."
    )
    await session.commit()
    await traiter(session, id_newsletter_sends, tout=True)
    return await service.obtenir_envoi(session, id_newsletter_sends)


async def oublier_inscrit(
    session: AsyncSession, id_webinars: int, id_registration: int, adresse: str | None
) -> None:
    """Efface les traces d'une inscription anonymisée dans les envois du webinaire."""
    conditions = [NewsletterSendRecipient.id_webinar_registrations == id_registration]
    if adresse:
        conditions.append(
            (NewsletterSendRecipient.email == adresse.lower())
            & NewsletterSendRecipient.id_newsletter_sends.in_(
                select(NewsletterSend.id_newsletter_sends).where(
                    NewsletterSend.id_webinars == id_webinars
                )
            )
        )
    lignes = (
        await session.execute(select(NewsletterSendRecipient).where(or_(*conditions)))
    ).scalars()
    for ligne in lignes:
        # L'adresse reste unique dans l'envoi sans plus désigner personne.
        ligne.email = f"efface-{ligne.id_newsletter_send_recipients}@invalid"
        ligne.display_name = None
        ligne.error_message = None
        ligne.retry_after = None
        if ligne.sent_at is None:
            ligne.is_rejected = True
    await session.flush()


async def envoyer_lien_de_reabonnement(session: AsyncSession, adresse: str) -> None:
    """Écrit au titulaire d'une adresse désabonnée qui demande à recevoir à nouveau.

    Le réabonnement se fait sur la page du lien : seul qui lit cette boîte peut l'activer.
    Un échec est journalisé, jamais montré : la réponse du formulaire reste la même.
    """
    empreinte_adresse = desinscription.empreinte(adresse)
    if not await desinscription.noter_demande_de_reabonnement(session, empreinte_adresse):
        return
    compte = await comptes_envoi.trouver_compte_par_defaut(session)
    if compte is None:
        logger.warning("Lien de réabonnement non envoyé : aucun compte d'envoi actif.")
        return
    texte = MailTemplateVersionText(
        subject="Confirmez votre réabonnement",
        preheader="Un clic suffit pour recevoir à nouveau nos messages.",
        body_html=(
            '<tr><td class="px" style="padding:32px;font-family:Arial,sans-serif;font-size:15px;'
            'line-height:24px;color:#44525A;">Une inscription a été faite avec votre adresse, '
            "avec la demande de recevoir à nouveau nos messages. Si c'est vous, "
            '<a href="{{lien_reabonnement}}">confirmez votre réabonnement</a>. Sinon, ignorez ce '
            "message : rien ne change.</td></tr>"
        ),
    )
    destinataire = Destinataire(adresse.strip().lower(), None)
    valeurs = {
        "lien_desinscription": desinscription.lien(destinataire.email),
        "lien_reabonnement": desinscription.lien(destinataire.email),
    }
    try:
        resultats = await transport.envoyer(
            session, compte.id_email_accounts, [composer(compte, texte, valeurs, destinataire)]
        )
    except Exception:
        logger.exception("Lien de réabonnement non envoyé.")
        return
    if not all(resultat.ok for resultat in resultats):
        logger.warning("Lien de réabonnement refusé par le serveur d'envoi.")
