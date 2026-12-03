"""Routes du module Newsletter. Aucune règle métier ici."""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.core.config import get_settings
from app.core.deps import SessionDep
from app.core.pagination import Page, PageParams, page_params
from app.modules.newsletter import avis, desinscription, envois, service, transport
from app.modules.newsletter.constants import (
    FICHIER_ANNULATION,
    MANAGE_MAIL_TEMPLATES,
    SEND_NEWSLETTERS,
)
from app.modules.newsletter.schemas import (
    MailCategoryRead,
    MailTemplateCreate,
    MailTemplatePreviewRead,
    MailTemplatePreviewRequest,
    MailTemplateRead,
    MailTemplateUpdate,
    MailTemplateVersionRead,
    NewsletterSendCancel,
    NewsletterSendCreate,
    NewsletterSendDetailRead,
    NewsletterSendRead,
    NewsletterSettingsRead,
    NewsletterStatsRead,
    ReminderSchedulesWrite,
    SendStatusRead,
    UnsubscriptionRead,
    WebinarNoticeRead,
    WebinarVariablesRead,
)
from app.modules.users.deps import CurrentUser, require
from app.modules.users.models import User

router = APIRouter(prefix="/newsletter", tags=["newsletter"])
# Sans connexion : le lien signé d'un e-mail suffit.
public_router = APIRouter(prefix="/public/unsubscribe", tags=["newsletter"])

PageDep = Annotated[PageParams, Depends(page_params)]
RedacteurModeles = Annotated[User, Depends(require(MANAGE_MAIL_TEMPLATES))]
Expediteur = Annotated[User, Depends(require(SEND_NEWSLETTERS))]


# ---------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------


@router.get(
    "/categories",
    response_model=list[MailCategoryRead],
    summary="Lister les catégories de courriel",
)
async def lister_categories(session: SessionDep, _: CurrentUser) -> list[MailCategoryRead]:
    return await service.lister_categories(session)


@router.get(
    "/send-statuses",
    response_model=list[SendStatusRead],
    summary="Lister les états d'envoi",
)
async def lister_statuts(session: SessionDep, _: CurrentUser) -> list[SendStatusRead]:
    return await service.lister_statuts(session)


# ---------------------------------------------------------------------------
# Modèles de mail
# ---------------------------------------------------------------------------


@router.get(
    "/mail-templates",
    response_model=Page[MailTemplateRead],
    summary="Lister les modèles de mail",
)
async def lister_modeles(
    session: SessionDep,
    _: CurrentUser,
    params: PageDep,
    category_code: Annotated[str | None, Query(max_length=40)] = None,
    status_filtre: Annotated[str | None, Query(alias="status", max_length=20)] = None,
    recherche: Annotated[str | None, Query(alias="search", max_length=120)] = None,
) -> Page[MailTemplateRead]:
    return await service.lister_modeles(session, params, category_code, status_filtre, recherche)


@router.post(
    "/mail-templates",
    response_model=MailTemplateRead,
    status_code=status.HTTP_201_CREATED,
    summary="Créer un modèle de mail",
)
async def creer_modele(
    corps: MailTemplateCreate,
    session: SessionDep,
    par: RedacteurModeles,
    reponse: Response,
) -> MailTemplateRead:
    modele = await service.creer_modele(session, corps, par)
    reponse.headers["Location"] = f"/api/v1/newsletter/mail-templates/{modele.id_mail_templates}"
    return modele


@router.post(
    "/mail-templates/install-standards",
    response_model=list[MailTemplateRead],
    summary="Installer les modèles standards (sans écraser l'existant)",
)
async def installer_les_standards(
    session: SessionDep, par: RedacteurModeles
) -> list[MailTemplateRead]:
    return await service.installer_les_standards(session, par)


@router.post(
    "/mail-templates/install-cancellation",
    response_model=list[MailTemplateRead],
    summary="Installer le seul modèle d'annulation",
)
async def installer_le_modele_d_annulation(
    session: SessionDep, par: RedacteurModeles
) -> list[MailTemplateRead]:
    return await service.installer_les_standards(session, par, fichier=FICHIER_ANNULATION)


@router.get(
    "/mail-templates/{id_mail_templates}",
    response_model=MailTemplateRead,
    summary="Lire un modèle de mail",
)
async def obtenir_modele(
    id_mail_templates: int,
    session: SessionDep,
    _: CurrentUser,
    language: Annotated[str, Query(max_length=10)] = "fr",
) -> MailTemplateRead:
    return await service.obtenir_modele(session, id_mail_templates, language)


@router.patch(
    "/mail-templates/{id_mail_templates}",
    response_model=MailTemplateRead,
    summary="Modifier un modèle (l'état précédent part dans l'historique)",
)
async def modifier_modele(
    id_mail_templates: int,
    corps: MailTemplateUpdate,
    session: SessionDep,
    par: RedacteurModeles,
) -> MailTemplateRead:
    return await service.modifier_modele(session, id_mail_templates, corps, par)


@router.delete(
    "/mail-templates/{id_mail_templates}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archiver un modèle de mail",
)
async def archiver_modele(
    id_mail_templates: int, session: SessionDep, par: RedacteurModeles
) -> None:
    await service.archiver_modele(session, id_mail_templates, par)


@router.get(
    "/mail-templates/{id_mail_templates}/versions",
    response_model=list[MailTemplateVersionRead],
    summary="Historique des versions d'un modèle",
)
async def lister_versions(
    id_mail_templates: int, session: SessionDep, _: CurrentUser
) -> list[MailTemplateVersionRead]:
    return await service.lister_versions(session, id_mail_templates)


@router.post(
    "/mail-templates/{id_mail_templates}/preview",
    response_model=MailTemplatePreviewRead,
    summary="Aperçu du message, variables substituées",
)
async def apercu_modele(
    id_mail_templates: int,
    corps: MailTemplatePreviewRequest,
    session: SessionDep,
    _: CurrentUser,
) -> MailTemplatePreviewRead:
    return await service.apercu_modele(
        session, id_mail_templates, corps.variables, corps.version, corps.language
    )


@router.post(
    "/mail-templates/{id_mail_templates}/versions/{version_number}/activate",
    response_model=MailTemplateRead,
    summary="Mettre une version en service",
)
async def activer_version(
    id_mail_templates: int,
    version_number: int,
    session: SessionDep,
    par: RedacteurModeles,
) -> MailTemplateRead:
    return await service.activer_version(session, id_mail_templates, version_number, par)


@router.put(
    "/mail-templates/{id_mail_templates}/reminders",
    response_model=MailTemplateRead,
    summary="Définir les délais de rappel d'un modèle de rappel",
)
async def definir_rappels(
    id_mail_templates: int,
    corps: ReminderSchedulesWrite,
    session: SessionDep,
    _: RedacteurModeles,
) -> MailTemplateRead:
    return await service.definir_rappels(session, id_mail_templates, corps.minutes)


# ---------------------------------------------------------------------------
# Envois
# ---------------------------------------------------------------------------


@router.get(
    "/sends",
    response_model=Page[NewsletterSendRead],
    summary="Lister les envois (tous comptes, ou un seul)",
)
async def lister_envois(
    session: SessionDep,
    _: CurrentUser,
    params: PageDep,
    id_email_accounts: Annotated[int | None, Query()] = None,
    category_code: Annotated[str | None, Query(max_length=40)] = None,
    status_code: Annotated[str | None, Query(max_length=40)] = None,
    recherche: Annotated[str | None, Query(alias="search", max_length=120)] = None,
    id_webinars: Annotated[int | None, Query(ge=1, le=2_147_483_647)] = None,
) -> Page[NewsletterSendRead]:
    return await service.lister_envois(
        session, params, id_email_accounts, category_code, status_code, recherche, id_webinars
    )


@router.get(
    "/sends/stats",
    response_model=NewsletterStatsRead,
    summary="Chiffres d'en-tête de la boîte d'envois, recalculés à la demande",
)
async def statistiques(
    session: SessionDep,
    _: CurrentUser,
    id_email_accounts: Annotated[int | None, Query()] = None,
) -> NewsletterStatsRead:
    return await service.statistiques(session, id_email_accounts)


@router.post(
    "/sends",
    response_model=NewsletterSendDetailRead,
    status_code=status.HTTP_201_CREATED,
    summary="Envoyer tout de suite, ou programmer, un modèle en service",
)
async def creer_envoi(
    corps: NewsletterSendCreate,
    session: SessionDep,
    par: Expediteur,
    reponse: Response,
) -> NewsletterSendDetailRead:
    envoi = await envois.creer_envoi(session, corps, par)
    reponse.headers["Location"] = f"/api/v1/newsletter/sends/{envoi.id_newsletter_sends}"
    return envoi


@router.get(
    "/sends/{id_newsletter_sends}",
    response_model=NewsletterSendDetailRead,
    summary="Lire un envoi et le sort de chaque destinataire",
)
async def obtenir_envoi(
    id_newsletter_sends: int, session: SessionDep, _: CurrentUser
) -> NewsletterSendDetailRead:
    return await service.obtenir_envoi(session, id_newsletter_sends)


@router.post(
    "/sends/{id_newsletter_sends}/cancel",
    response_model=NewsletterSendDetailRead,
    summary="Annuler un envoi programmé ou en cours",
)
async def annuler_envoi(
    id_newsletter_sends: int,
    corps: NewsletterSendCancel,
    session: SessionDep,
    par: Expediteur,
) -> NewsletterSendDetailRead:
    return await envois.annuler(session, id_newsletter_sends, par, corps.comment)


@router.post(
    "/sends/{id_newsletter_sends}/retry",
    response_model=NewsletterSendDetailRead,
    summary="Renvoyer aux seuls destinataires en échec",
)
async def relancer_envoi(
    id_newsletter_sends: int, session: SessionDep, par: Expediteur
) -> NewsletterSendDetailRead:
    return await envois.relancer(session, id_newsletter_sends, par)


@router.get(
    "/settings",
    response_model=NewsletterSettingsRead,
    summary="Ce que le serveur fait partir tout seul, et s'il simule",
)
async def reglages(_: CurrentUser) -> NewsletterSettingsRead:
    parametres = get_settings()
    return NewsletterSettingsRead(
        simulation=parametres.NEWSLETTER_SIMULATION,
        automatic_sending=parametres.NEWSLETTER_AUTOMATIC_SENDING,
        simulation_folder=str(transport.dossier_de_simulation())
        if parametres.NEWSLETTER_SIMULATION
        else None,
    )


@router.get(
    "/webinar-variables/{id_webinars}",
    response_model=WebinarVariablesRead,
    summary="Valeurs de message que ce webinaire fournit (titre, date, heure, durée, liens)",
)
async def variables_du_webinaire(
    id_webinars: int, session: SessionDep, _: Expediteur
) -> WebinarVariablesRead:
    valeurs = await service.variables_depuis_webinaire(session, id_webinars)
    return WebinarVariablesRead(variables=valeurs)


@router.get(
    "/webinar-notice/{id_webinars}",
    response_model=WebinarNoticeRead,
    summary="Reste-t-il un report ou une annulation à annoncer aux inscrits ?",
)
async def avis_du_webinaire(
    id_webinars: int, session: SessionDep, _: Expediteur
) -> WebinarNoticeRead:
    return WebinarNoticeRead.model_validate(
        asdict(await avis.avis_de_changement(session, id_webinars))
    )


# ---------------------------------------------------------------------------
# Désinscription (public)
# ---------------------------------------------------------------------------


@public_router.get("/{jeton}", response_model=UnsubscriptionRead, summary="État de l'adresse")
async def lire_desinscription(jeton: str, session: SessionDep) -> UnsubscriptionRead:
    valeur = desinscription.lire_jeton(jeton)
    return UnsubscriptionRead(
        is_unsubscribed=await desinscription.est_desabonnee(session, valeur)
    )


@public_router.post("/{jeton}", response_model=UnsubscriptionRead, summary="Se désabonner")
async def se_desabonner(jeton: str, session: SessionDep) -> UnsubscriptionRead:
    await desinscription.desabonner(session, desinscription.lire_jeton(jeton))
    return UnsubscriptionRead(is_unsubscribed=True)


@public_router.post(
    "/{jeton}/resubscribe", response_model=UnsubscriptionRead, summary="Se réabonner"
)
async def se_reabonner(jeton: str, session: SessionDep) -> UnsubscriptionRead:
    await desinscription.reabonner(session, desinscription.lire_jeton(jeton))
    return UnsubscriptionRead(is_unsubscribed=False)
