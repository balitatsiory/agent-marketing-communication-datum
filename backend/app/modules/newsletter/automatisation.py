"""Ce qui part sans que personne ne clique : programmés, rappels, nouveaux essais, confirmations.

Rien de tout cela ne tourne sans `NEWSLETTER_AUTOMATIC_SENDING=true`.
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.modules.email_accounts import service as comptes_envoi
from app.modules.newsletter import desinscription, envois, renderer, service
from app.modules.newsletter.constants import (
    CATEGORY_REGISTRATION_CONFIRMATION,
    CATEGORY_REMINDER,
    SEND_STATUS_CANCELLED,
    SEND_STATUS_IN_PROGRESS,
    SEND_STATUS_SCHEDULED,
)
from app.modules.newsletter.models import (
    MailCategory,
    MailTemplate,
    MailTemplateVersion,
    NewsletterReminderSchedule,
    NewsletterSend,
    NewsletterSendRecipient,
    NewsletterSendStatus,
)
from app.modules.webinars.constants import (
    REGISTRATION_IAGORA_FORM,
    REGISTRATION_ZOOM_PAGE,
    STATUS_SCHEDULED,
)
from app.modules.webinars.models import Webinar, WebinarRegistration, WebinarStatus
from app.modules.zoom_accounts.zoom_client import ZoomClient, get_zoom_client

logger = logging.getLogger(__name__)

# Espace des verrous consultatifs de ce module.
_VERROU_CONFIRMATION = 7301


def _utc(quand: datetime) -> datetime:
    return quand if quand.tzinfo else quand.replace(tzinfo=UTC)


async def _modeles_en_service(session: AsyncSession, categorie: str) -> list[tuple[int, int]]:
    """`(id du modèle, id de catégorie)` des modèles dont une version est en service."""
    lignes = await session.execute(
        select(MailTemplate.id_mail_templates, MailTemplate.id_mail_categories)
        .join(MailCategory, MailCategory.id_mail_categories == MailTemplate.id_mail_categories)
        .join(
            MailTemplateVersion,
            (MailTemplateVersion.id_mail_templates == MailTemplate.id_mail_templates)
            & MailTemplateVersion.is_in_service.is_(True),
        )
        .where(MailCategory.code == categorie, MailTemplate.deleted_at.is_(None))
        .order_by(MailTemplate.updated_at.desc(), MailTemplate.id_mail_templates.desc())
    )
    return [(m, c) for m, c in lignes.all()]


async def _nouvel_envoi(
    session: AsyncSession,
    id_mail_templates: int,
    id_mail_categories: int,
    webinaire: Webinar,
    id_email_accounts: int,
    quand: datetime,
    **champs: object,
) -> NewsletterSend:
    modele = await session.get(MailTemplate, id_mail_templates)
    assert modele is not None
    versions = (await service.versions_de(session, [id_mail_templates]))[id_mail_templates]
    version = service.en_service(versions)
    assert version is not None
    communes = service.valeurs_du_webinaire(webinaire)
    if champs.get("echeance"):
        communes["echeance"] = str(champs.pop("echeance"))
    statut = (
        await session.execute(
            select(NewsletterSendStatus.id_newsletter_send_statuses).where(
                NewsletterSendStatus.code == SEND_STATUS_SCHEDULED
            )
        )
    ).scalar_one()
    envoi = NewsletterSend(
        id_mail_templates=id_mail_templates,
        id_mail_categories=id_mail_categories,
        id_email_accounts=id_email_accounts,
        id_newsletter_send_statuses=statut,
        subject=renderer.composer_objet(version.texte().subject, communes)[:200],
        event_title=webinaire.title[:200],
        template_name_denormalized=modele.name,
        template_version_denormalized=f"v{version.numero}",
        id_webinars=webinaire.id_webinars,
        scheduled_at=quand,
        is_manual=False,
        **champs,
    )
    session.add(envoi)
    await session.flush()
    await envois.poser_statut(session, envoi, SEND_STATUS_SCHEDULED)
    return envoi


# ---------------------------------------------------------------------------
# Rappels
# ---------------------------------------------------------------------------


async def planifier_rappels(session: AsyncSession, maintenant: datetime) -> None:
    """Un envoi programmé par rappel à venir ; suit les reports et les annulations.

    Un rappel annulé par une personne n'est pas recréé, sauf si la séance change de date.
    """
    compte = await comptes_envoi.trouver_compte_par_defaut(session)
    delais = (
        (
            await session.execute(
                select(NewsletterReminderSchedule).where(
                    NewsletterReminderSchedule.is_enabled.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    modeles = dict(await _modeles_en_service(session, CATEGORY_REMINDER))
    delais = [d for d in delais if d.id_mail_templates in modeles]
    webinaires = (
        (
            await session.execute(
                select(Webinar)
                .join(
                    WebinarStatus, WebinarStatus.id_webinar_statuses == Webinar.id_webinar_statuses
                )
                .where(
                    WebinarStatus.code == STATUS_SCHEDULED,
                    Webinar.deleted_at.is_(None),
                    Webinar.starts_at > maintenant,
                )
            )
        )
        .scalars()
        .all()
    )

    prevus = (
        await session.execute(
            select(NewsletterSend, NewsletterSendStatus.code)
            .join(
                NewsletterSendStatus,
                NewsletterSendStatus.id_newsletter_send_statuses
                == NewsletterSend.id_newsletter_send_statuses,
            )
            .where(NewsletterSend.id_newsletter_reminder_schedules.is_not(None))
            .order_by(NewsletterSend.id_newsletter_sends)
        )
    ).all()
    par_cle: dict[tuple[int, int], list[tuple[NewsletterSend, str]]] = {}
    for envoi, code in prevus:
        cle = (envoi.id_webinars or 0, envoi.id_newsletter_reminder_schedules or 0)
        par_cle.setdefault(cle, []).append((envoi, code))

    attendus: set[tuple[int, int]] = set()
    for webinaire in webinaires:
        assert webinaire.starts_at is not None
        for delai in delais:
            quand = _utc(webinaire.starts_at) - timedelta(minutes=delai.minutes_before_send)
            cle = (webinaire.id_webinars, delai.id_newsletter_reminder_schedules)
            attendus.add(cle)
            existants = par_cle.get(cle, [])
            programme = next((e for e, c in existants if c == SEND_STATUS_SCHEDULED), None)
            if programme is not None:
                assert programme.scheduled_at is not None
                if _utc(programme.scheduled_at) == quand:
                    continue
                if quand > maintenant:
                    programme.scheduled_at = quand
                    await envois.poser_statut(
                        session,
                        programme,
                        SEND_STATUS_SCHEDULED,
                        commentaire="Rappel déplacé avec la séance.",
                    )
                else:
                    await envois.poser_statut(
                        session,
                        programme,
                        SEND_STATUS_CANCELLED,
                        commentaire="Heure du rappel dépassée.",
                    )
                continue
            if existants:
                dernier = existants[-1][0]
                if dernier.scheduled_at is not None and _utc(dernier.scheduled_at) == quand:
                    continue
            if quand <= maintenant or compte is None:
                continue
            await _nouvel_envoi(
                session,
                delai.id_mail_templates,
                modeles[delai.id_mail_templates],
                webinaire,
                compte.id_email_accounts,
                quand,
                id_newsletter_reminder_schedules=delai.id_newsletter_reminder_schedules,
                is_webinar_audience=True,
                echeance=envois.echeance_lisible(delai.minutes_before_send),
            )

    # Webinaire annulé, archivé ou passé, délai ou modèle retiré : le rappel prévu s'annule.
    for cle, existants in par_cle.items():
        if cle in attendus:
            continue
        for envoi, code in existants:
            if code == SEND_STATUS_SCHEDULED:
                await envois.poser_statut(
                    session,
                    envoi,
                    SEND_STATUS_CANCELLED,
                    commentaire="Rappel devenu sans objet.",
                )
    await session.commit()


# ---------------------------------------------------------------------------
# Passage du serveur
# ---------------------------------------------------------------------------


async def _reprendre_les_inscrits_zoom(
    session: AsyncSession, client: ZoomClient, maintenant: datetime
) -> None:
    """« Page Zoom » : IAGORA ne connaît les inscrits qu'en les demandant à Zoom."""
    # Import ici : le module des inscriptions importe celui-ci.
    from app.modules.webinars import registration_service

    webinaires = (
        (
            await session.execute(
                select(Webinar.id_webinars)
                .join(NewsletterSend, NewsletterSend.id_webinars == Webinar.id_webinars)
                .join(
                    NewsletterSendStatus,
                    NewsletterSendStatus.id_newsletter_send_statuses
                    == NewsletterSend.id_newsletter_send_statuses,
                )
                .where(
                    NewsletterSendStatus.code == SEND_STATUS_SCHEDULED,
                    NewsletterSend.scheduled_at <= maintenant,
                    NewsletterSend.is_webinar_audience.is_(True),
                    Webinar.registration_mode == REGISTRATION_ZOOM_PAGE,
                )
                .distinct()
            )
        )
        .scalars()
        .all()
    )
    for id_webinars in webinaires:
        try:
            await registration_service.sync_registrants(session, client, id_webinars)
            await session.commit()
        except Exception:
            # L'envoi part quand même, aux inscrits déjà connus.
            await session.rollback()
            logger.exception("Inscrits Zoom non repris pour le webinaire %s", id_webinars)


async def traiter_les_dus(session: AsyncSession, maintenant: datetime) -> None:
    """Programmés dont l'heure est venue, destinataires en attente, nouveaux essais.

    Les envois dont un départ est resté sans résultat sont repris aussi, pour le clore.
    """
    a_envoyer = select(NewsletterSendRecipient.id_newsletter_sends).where(
        envois.condition_a_envoyer(maintenant)
    )
    abandonnes = select(NewsletterSendRecipient.id_newsletter_sends).where(
        NewsletterSendRecipient.sending_until <= maintenant
    )
    lignes = (
        await session.execute(
            select(NewsletterSend.id_newsletter_sends, NewsletterSendStatus.code)
            .join(
                NewsletterSendStatus,
                NewsletterSendStatus.id_newsletter_send_statuses
                == NewsletterSend.id_newsletter_send_statuses,
            )
            .where(
                NewsletterSendStatus.code != SEND_STATUS_CANCELLED,
                or_(
                    (NewsletterSendStatus.code == SEND_STATUS_SCHEDULED)
                    & (NewsletterSend.scheduled_at <= maintenant),
                    # Les confirmations en cours se ferment au début de la séance.
                    (NewsletterSendStatus.code == SEND_STATUS_IN_PROGRESS),
                    (NewsletterSendStatus.code != SEND_STATUS_SCHEDULED)
                    & (
                        NewsletterSend.id_newsletter_sends.in_(a_envoyer)
                        | NewsletterSend.id_newsletter_sends.in_(abandonnes)
                    ),
                ),
            )
            .order_by(NewsletterSend.scheduled_at, NewsletterSend.id_newsletter_sends)
        )
    ).all()
    for identifiant, _ in lignes:
        try:
            await envois.traiter(session, identifiant, maintenant)
        except Exception:
            await session.rollback()
            logger.exception("Envoi %s en erreur.", identifiant)


async def passer(
    session: AsyncSession,
    maintenant: datetime | None = None,
    client_zoom: ZoomClient | None = None,
) -> None:
    maintenant = maintenant or datetime.now(UTC)
    await planifier_rappels(session, maintenant)
    await _reprendre_les_inscrits_zoom(session, client_zoom or get_zoom_client(), maintenant)
    await traiter_les_dus(session, maintenant)


async def boucle(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    intervalle: float,
    arret: asyncio.Event | None = None,
) -> None:
    arret = arret or asyncio.Event()
    logger.info("Envoi automatique des newsletters activé (toutes les %s s).", intervalle)
    while not arret.is_set():
        try:
            async with fabrique_sessions() as session:
                await passer(session)
        except Exception:
            logger.exception("Passage de l'envoi des newsletters en erreur.")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(arret.wait(), timeout=intervalle)


# ---------------------------------------------------------------------------
# Confirmation d'inscription (D27)
# ---------------------------------------------------------------------------


def zoom_confirme(webinaire: Webinar, inscription: WebinarRegistration) -> bool:
    """Vrai quand Zoom envoie lui-même la confirmation à cette personne."""
    if inscription.external_zoom_registrant_id is None:
        return False
    reglages = (webinaire.zoom_snapshot_json or {}).get("settings") or {}
    if "registrants_email_notification" in reglages:
        return bool(reglages["registrants_email_notification"])
    return bool((webinaire.meeting_settings_json or {}).get("email_notification", True))


async def confirmer_inscription(
    session: AsyncSession, webinaire: Webinar, inscription: WebinarRegistration
) -> None:
    """Ajoute l'inscrit au lot des confirmations, si c'est à IAGORA de confirmer.

    Seulement pour un formulaire IAGORA, quand Zoom ne confirme pas. Un échec ici n'annule
    jamais l'inscription.
    """
    if not get_settings().NEWSLETTER_AUTOMATIC_SENDING:
        return
    if webinaire.registration_mode != REGISTRATION_IAGORA_FORM or not inscription.email:
        return
    if zoom_confirme(webinaire, inscription):
        return
    try:
        async with session.begin_nested():
            await _ajouter_a_la_confirmation(session, webinaire, inscription)
    except Exception:
        logger.exception(
            "Confirmation non préparée pour l'inscription %s",
            inscription.id_webinar_registrations,
        )


async def _ajouter_a_la_confirmation(
    session: AsyncSession, webinaire: Webinar, inscription: WebinarRegistration
) -> None:
    assert inscription.email is not None
    adresse = inscription.email.lower()
    if await desinscription.desabonnees(session, [adresse]):
        return
    # Deux inscriptions simultanées : l'une attend que l'autre ait validé le lot.
    await session.execute(
        select(func.pg_advisory_xact_lock(_VERROU_CONFIRMATION, webinaire.id_webinars))
    )
    lot = (
        await session.execute(
            select(NewsletterSend)
            .where(
                NewsletterSend.id_webinars == webinaire.id_webinars,
                NewsletterSend.is_registration_confirmation.is_(True),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if lot is None:
        modeles = await _modeles_en_service(session, CATEGORY_REGISTRATION_CONFIRMATION)
        compte = await comptes_envoi.trouver_compte_par_defaut(session)
        if not modeles or compte is None:
            logger.warning("Confirmation impossible : aucun modèle en service ou aucun compte.")
            return
        id_modele, id_categorie = modeles[0]
        lot = await _nouvel_envoi(
            session,
            id_modele,
            id_categorie,
            webinaire,
            compte.id_email_accounts,
            datetime.now(UTC),
            is_registration_confirmation=True,
        )
        # La version d'une confirmation est figée à la création du lot (règle R3).
        versions = (await service.versions_de(session, [id_modele]))[id_modele]
        version = service.en_service(versions)
        assert version is not None
        lot.id_mail_template_versions = version.ligne.id_mail_template_versions
    elif await envois.code_statut(session, lot) == SEND_STATUS_CANCELLED:
        return

    deja = await session.execute(
        select(NewsletterSendRecipient.id_newsletter_send_recipients).where(
            NewsletterSendRecipient.id_newsletter_sends == lot.id_newsletter_sends,
            NewsletterSendRecipient.email == adresse,
        )
    )
    if deja.first() is not None:
        return
    session.add(
        NewsletterSendRecipient(
            id_newsletter_sends=lot.id_newsletter_sends,
            email=adresse,
            display_name=inscription.first_name,
            id_webinar_registrations=inscription.id_webinar_registrations,
        )
    )
    await session.flush()
    await envois.poser_statut(session, lot, SEND_STATUS_IN_PROGRESS)
    # Compté sur les lignes, jamais incrémenté.
    lot.recipient_count = await session.scalar(  # type: ignore[assignment]
        select(func.count())
        .select_from(NewsletterSendRecipient)
        .where(NewsletterSendRecipient.id_newsletter_sends == lot.id_newsletter_sends)
    )
    await session.flush()
