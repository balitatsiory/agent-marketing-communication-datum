"""Modèles de mail (versions et langues) et lecture des envois.

La création et le départ des envois sont dans `envois.py`.

Deux principes tiennent ce fichier :

- **Un envoi raconte ce qui s'est passé, destinataire par destinataire.** Les
  cumuls (`recipient_count`, `delivered_count`) sont DÉDUITS des lignes de
  `newsletter_send_recipients`, jamais saisis : un total qui ne correspond pas
  au détail serait invérifiable.
- **Le module ne touche ni au mot de passe ni au client SMTP.** Il compose ses
  messages et les confie au service du module Comptes d'envoi.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import exists, false, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.errors import ApiError, ConflictError, NotFoundError
from app.core.pagination import Page, PageParams
from app.modules.email_accounts import service as comptes_envoi
from app.modules.email_accounts.schemas import EmailAccountRead
from app.modules.newsletter import renderer
from app.modules.newsletter.constants import (
    CATEGORY_REMINDER,
    MODELES_STANDARDS,
    SEND_STATUS_CANCELLED,
    SEND_STATUS_FAILED,
    SEND_STATUS_IN_PROGRESS,
    SEND_STATUS_PARTIAL,
    SEND_STATUS_SCHEDULED,
    SEND_STATUS_SENT,
    TEMPLATE_STATUS_DRAFT,
    TEMPLATE_STATUS_PUBLISHED,
    VALEURS_EXEMPLE,
    VARIABLE_PRENOM,
    VARIABLES_COQUILLE,
)
from app.modules.newsletter.models import (
    MailCategory,
    MailTemplate,
    MailTemplateVersion,
    MailTemplateVersionText,
    NewsletterReminderSchedule,
    NewsletterSend,
    NewsletterSendHistory,
    NewsletterSendRecipient,
    NewsletterSendStatus,
)
from app.modules.newsletter.schemas import (
    CompteRead,
    MailCategoryRead,
    MailTemplateCreate,
    MailTemplatePreviewRead,
    MailTemplateRead,
    MailTemplateUpdate,
    MailTemplateVersionRead,
    NewsletterSendDetailRead,
    NewsletterSendHistoryRead,
    NewsletterSendRead,
    NewsletterSendRecipientRead,
    NewsletterStatsRead,
    SendStatusRead,
)
from app.modules.referentials.models import Language
from app.modules.users.models import User
from app.modules.webinars.models import Webinar

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------


async def lister_categories(session: AsyncSession) -> list[MailCategoryRead]:
    """Catégories, dans l'ordre du cycle de vie d'un événement."""
    lignes = (
        await session.execute(select(MailCategory).order_by(MailCategory.sort_order))
    ).scalars()
    return [MailCategoryRead.model_validate(ligne) for ligne in lignes]


async def lister_statuts(session: AsyncSession) -> list[SendStatusRead]:
    lignes = (
        await session.execute(
            select(NewsletterSendStatus).order_by(NewsletterSendStatus.sort_order)
        )
    ).scalars()
    return [SendStatusRead.model_validate(ligne) for ligne in lignes]


async def _categorie_par_code(session: AsyncSession, code: str) -> MailCategory:
    categorie = (
        await session.execute(select(MailCategory).where(MailCategory.code == code))
    ).scalar_one_or_none()
    if categorie is None:
        raise ApiError(
            "mail_category_unknown", f"Catégorie de courriel inconnue : « {code} ».", 422
        )
    return categorie


async def _statut_par_code(session: AsyncSession, code: str) -> NewsletterSendStatus:
    statut = (
        await session.execute(select(NewsletterSendStatus).where(NewsletterSendStatus.code == code))
    ).scalar_one()
    return statut


# ---------------------------------------------------------------------------
# Modèles de mail
# ---------------------------------------------------------------------------

LANGUE_PAR_DEFAUT = "fr"
# D28 : la veille et une heure avant.
RAPPELS_PAR_DEFAUT = (1440, 60)


@dataclass
class Version:
    """Une version d'un modèle et ses textes, par code de langue."""

    ligne: MailTemplateVersion
    textes: dict[str, MailTemplateVersionText]

    @property
    def numero(self) -> int:
        return self.ligne.version_number

    def texte(self, langue: str | None = None) -> MailTemplateVersionText:
        """Le texte dans la langue demandée, sinon en français (toujours présent)."""
        return self.textes.get(langue or LANGUE_PAR_DEFAUT) or self.textes[LANGUE_PAR_DEFAUT]


async def versions_de(
    session: AsyncSession, identifiants: list[int], utiles: bool = False
) -> dict[int, list[Version]]:
    """Les versions de ces modèles, de la première à la dernière.

    Args:
        utiles: seulement la dernière et celle en service, ce qu'affiche une liste. L'historique
            complet ne se charge que pour qui le demande.
    """
    if not identifiants:
        return {}
    requete = (
        select(MailTemplateVersion, MailTemplateVersionText, Language.code)
        .join(
            MailTemplateVersionText,
            MailTemplateVersionText.id_mail_template_versions
            == MailTemplateVersion.id_mail_template_versions,
        )
        .join(Language, Language.id_languages == MailTemplateVersionText.id_languages)
        .where(MailTemplateVersion.id_mail_templates.in_(identifiants))
        .order_by(MailTemplateVersion.version_number)
        .execution_options(populate_existing=True)
    )
    if utiles:
        requete = requete.where(
            MailTemplateVersion.is_in_service.is_(True)
            | (MailTemplateVersion.version_number == _dernier_numero())
        )
    lignes = (await session.execute(requete)).all()
    par_version: dict[int, Version] = {}
    resultat: dict[int, list[Version]] = {}
    for ligne, texte, langue in lignes:
        version = par_version.get(ligne.id_mail_template_versions)
        if version is None:
            version = Version(ligne, {})
            par_version[ligne.id_mail_template_versions] = version
            resultat.setdefault(ligne.id_mail_templates, []).append(version)
        version.textes[langue] = texte
    return resultat


def _dernier_numero() -> Any:
    """Le numéro de la dernière version du modèle de la ligne courante."""
    autre = aliased(MailTemplateVersion)
    return (
        select(func.max(autre.version_number))
        .where(autre.id_mail_templates == MailTemplateVersion.id_mail_templates)
        .correlate(MailTemplateVersion)
        .scalar_subquery()
    )


def en_service(versions: list[Version]) -> Version | None:
    return next((v for v in versions if v.ligne.is_in_service), None)


def variables_a_renseigner(texte: MailTemplateVersionText) -> list[str]:
    """Variables à renseigner pour envoyer ce texte.

    Celles de l'objet, du pré-entête et du corps, sans celles que l'application fournit
    (la coquille) ni le prénom, qui vient du nom de chaque destinataire.
    """
    cites = renderer.variables_de(texte.subject, texte.preheader or "", texte.body_html)
    return [n for n in cites if n not in VARIABLES_COQUILLE and n != VARIABLE_PRENOM]


_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
_MOIS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
# Antananarivo : GMT+3, sans heure d'été. Repli quand le webinaire n'a pas de fuseau lisible.
_DECALAGE_PAR_DEFAUT = timedelta(hours=3)


def _decalage_du_webinaire(webinaire: Webinar, quand: datetime) -> timedelta:
    if webinaire.timezone:
        try:
            decalage = quand.astimezone(ZoneInfo(webinaire.timezone)).utcoffset()
        except (ZoneInfoNotFoundError, ValueError):
            decalage = None
        if decalage is not None:
            return decalage
    return _DECALAGE_PAR_DEFAUT


def _duree_lisible(minutes: int) -> str:
    heures, reste = divmod(minutes, 60)
    if heures == 0:
        return f"{reste} min"
    return f"{heures} h" if reste == 0 else f"{heures} h {reste:02d}"


def valeurs_du_webinaire(webinaire: Webinar) -> dict[str, str]:
    """Les valeurs de message qu'un webinaire fournit. Seules celles qu'il connaît."""
    valeurs: dict[str, str] = {"titre_webinaire": webinaire.title}
    if webinaire.starts_at is not None:
        debut = webinaire.starts_at
        if debut.tzinfo is None:
            debut = debut.replace(tzinfo=UTC)
        decalage = _decalage_du_webinaire(webinaire, debut)
        local = debut.astimezone(UTC) + decalage
        jour, mois = _JOURS[local.weekday()], _MOIS[local.month - 1]
        valeurs["date"] = f"{jour} {local.day} {mois} {local.year}"
        if webinaire.is_time_known:
            valeurs["heure"] = f"{local.hour} h {local.minute:02d}"
            heures = int(decalage.total_seconds() // 3600)
            valeurs["fuseau"] = f"GMT{heures:+d}"
    if webinaire.duration_minutes:
        valeurs["duree"] = _duree_lisible(webinaire.duration_minutes)
    if webinaire.join_url:
        valeurs["lien_acces"] = webinaire.join_url
    if webinaire.replay_url:
        valeurs["lien_rediffusion"] = webinaire.replay_url
    return valeurs


async def variables_depuis_webinaire(session: AsyncSession, id_webinars: int) -> dict[str, str]:
    """NL-1 : ce que le webinaire dit déjà, pour pré-remplir le message."""
    webinaire = await session.get(Webinar, id_webinars)
    if webinaire is None or webinaire.deleted_at is not None:
        raise NotFoundError("Webinaire introuvable.")
    return valeurs_du_webinaire(webinaire)


def _modele_to_read(
    modele: MailTemplate,
    categorie: MailCategory,
    auteur: User | None,
    usages: int,
    versions: list[Version],
    rappels: list[int],
    langue: str = LANGUE_PAR_DEFAUT,
) -> MailTemplateRead:
    derniere = versions[-1]
    service = en_service(versions)
    reference = service or derniere
    texte = derniere.texte(langue)
    return MailTemplateRead(
        id_mail_templates=modele.id_mail_templates,
        category_code=categorie.code,
        category_label=categorie.label,
        category_note=categorie.note,
        name=modele.name,
        subject=texte.subject,
        preheader=texte.preheader,
        body_html=texte.body_html,
        variables=renderer.variables_de(texte.subject, texte.body_html),
        variables_to_fill=variables_a_renseigner(reference.texte()),
        uses_first_name=VARIABLE_PRENOM
        in renderer.variables_de(
            reference.texte().subject,
            reference.texte().preheader or "",
            reference.texte().body_html,
        ),
        status="published" if service else "draft",
        version_label=f"v{reference.numero}",
        latest_version=derniere.numero,
        in_service_version=service.numero if service else None,
        language=langue if langue in derniere.textes else LANGUE_PAR_DEFAUT,
        languages=sorted(derniere.textes),
        reminder_minutes=rappels,
        is_standard=modele.is_standard,
        usage_count=usages,
        created_by_name=auteur.nom_affiche if auteur is not None else None,
        created_at=modele.created_at,
        updated_at=modele.updated_at,
    )


async def _usages_par_modele(session: AsyncSession) -> dict[int, int]:
    """Nombre d'envois produits par chaque modèle."""
    lignes = (
        await session.execute(
            select(NewsletterSend.id_mail_templates, func.count())
            .where(NewsletterSend.id_mail_templates.is_not(None))
            .group_by(NewsletterSend.id_mail_templates)
        )
    ).all()
    return {int(id_modele): int(nombre) for id_modele, nombre in lignes if id_modele is not None}


async def _rappels_par_modele(session: AsyncSession) -> dict[int, list[int]]:
    lignes = await session.execute(
        select(
            NewsletterReminderSchedule.id_mail_templates,
            NewsletterReminderSchedule.minutes_before_send,
        )
        .where(NewsletterReminderSchedule.is_enabled.is_(True))
        .order_by(NewsletterReminderSchedule.minutes_before_send.desc())
    )
    resultat: dict[int, list[int]] = {}
    for identifiant, minutes in lignes.all():
        resultat.setdefault(identifiant, []).append(minutes)
    return resultat


async def charger_modele(
    session: AsyncSession, id_mail_templates: int
) -> tuple[MailTemplate, MailCategory, User | None]:
    ligne = (
        await session.execute(
            select(MailTemplate, MailCategory, User)
            .join(MailCategory, MailCategory.id_mail_categories == MailTemplate.id_mail_categories)
            .outerjoin(User, User.id_users == MailTemplate.id_users_created_by)
            .where(
                MailTemplate.id_mail_templates == id_mail_templates,
                MailTemplate.deleted_at.is_(None),
            )
        )
    ).first()
    if ligne is None:
        raise NotFoundError("Modèle de mail introuvable.")
    modele, categorie, auteur = ligne
    return modele, categorie, auteur


async def _fiche_modele(
    session: AsyncSession, id_mail_templates: int, langue: str = LANGUE_PAR_DEFAUT
) -> MailTemplateRead:
    modele, categorie, auteur = await charger_modele(session, id_mail_templates)
    await session.refresh(modele)
    usages = await _usages_par_modele(session)
    versions = await versions_de(session, [id_mail_templates], utiles=True)
    rappels = await _rappels_par_modele(session)
    return _modele_to_read(
        modele,
        categorie,
        auteur,
        usages.get(id_mail_templates, 0),
        versions[id_mail_templates],
        rappels.get(id_mail_templates, []),
        langue,
    )


async def lister_modeles(
    session: AsyncSession,
    params: PageParams,
    category_code: str | None = None,
    status: str | None = None,
    recherche: str | None = None,
) -> Page[MailTemplateRead]:
    """Modèles actifs, catégorie par catégorie."""
    conditions: list[Any] = [MailTemplate.deleted_at.is_(None)]
    if category_code:
        conditions.append(MailCategory.code == category_code)
    if status:
        en_service_existe = exists().where(
            MailTemplateVersion.id_mail_templates == MailTemplate.id_mail_templates,
            MailTemplateVersion.is_in_service.is_(True),
        )
        if status == TEMPLATE_STATUS_PUBLISHED:
            conditions.append(en_service_existe)
        elif status == TEMPLATE_STATUS_DRAFT:
            conditions.append(~en_service_existe)
        else:
            conditions.append(false())
    if recherche:
        motif = f"%{recherche.strip().lower()}%"
        # Le sujet affiché dans la liste : dernière version, en français.
        objet = exists(
            select(MailTemplateVersion.id_mail_template_versions)
            .join(
                MailTemplateVersionText,
                MailTemplateVersionText.id_mail_template_versions
                == MailTemplateVersion.id_mail_template_versions,
            )
            .join(Language, Language.id_languages == MailTemplateVersionText.id_languages)
            .where(
                MailTemplateVersion.id_mail_templates == MailTemplate.id_mail_templates,
                MailTemplateVersion.version_number == _dernier_numero(),
                Language.code == LANGUE_PAR_DEFAUT,
                func.lower(MailTemplateVersionText.subject).like(motif),
            )
            .correlate(MailTemplate)
        )
        conditions.append(func.lower(MailTemplate.name).like(motif) | objet)

    base = (
        select(MailTemplate, MailCategory, User)
        .join(MailCategory, MailCategory.id_mail_categories == MailTemplate.id_mail_categories)
        .outerjoin(User, User.id_users == MailTemplate.id_users_created_by)
        .where(*conditions)
    )
    total = (
        await session.execute(
            select(func.count())
            .select_from(MailTemplate)
            .join(MailCategory, MailCategory.id_mail_categories == MailTemplate.id_mail_categories)
            .where(*conditions)
        )
    ).scalar_one()

    lignes = (
        await session.execute(
            base.order_by(MailCategory.sort_order, MailTemplate.name)
            .offset(params.offset)
            .limit(params.size)
        )
    ).all()
    usages = await _usages_par_modele(session)
    versions = await versions_de(
        session, [m.id_mail_templates for m, _, _ in lignes], utiles=True
    )
    rappels = await _rappels_par_modele(session)
    items = [
        _modele_to_read(
            modele,
            categorie,
            auteur,
            usages.get(modele.id_mail_templates, 0),
            versions[modele.id_mail_templates],
            rappels.get(modele.id_mail_templates, []),
        )
        for modele, categorie, auteur in lignes
    ]
    return Page.build(items, int(total), params)


async def obtenir_modele(
    session: AsyncSession, id_mail_templates: int, langue: str = LANGUE_PAR_DEFAUT
) -> MailTemplateRead:
    return await _fiche_modele(session, id_mail_templates, langue)


async def _refuser_nom_pris(session: AsyncSession, nom: str, sauf: int | None = None) -> None:
    requete = select(MailTemplate.id_mail_templates).where(
        MailTemplate.deleted_at.is_(None), MailTemplate.name == nom
    )
    if sauf is not None:
        requete = requete.where(MailTemplate.id_mail_templates != sauf)
    if (await session.execute(requete)).first() is not None:
        raise ConflictError(f"Un modèle porte déjà le nom « {nom} ».")


async def _langues(session: AsyncSession, toutes: bool = False) -> dict[str, int]:
    requete = select(Language.code, Language.id_languages)
    if not toutes:
        requete = requete.where(Language.is_enabled.is_(True))
    lignes = await session.execute(requete)
    return dict(lignes.all())


async def _ajouter_version(
    session: AsyncSession,
    id_mail_templates: int,
    numero: int,
    textes: dict[str, tuple[str, str | None, str]],
    note: str | None,
    par: User,
) -> MailTemplateVersion:
    """Dépose une nouvelle version, hors service. Elle ne se modifiera plus."""
    version = MailTemplateVersion(
        id_mail_templates=id_mail_templates,
        version_number=numero,
        is_in_service=False,
        change_note=note,
        id_users_created_by=par.id_users,
    )
    session.add(version)
    await session.flush()
    # Toutes les langues : une langue désactivée garde ses textes d'une version à l'autre.
    langues = await _langues(session, toutes=True)
    for code, (objet, preheader, corps) in textes.items():
        session.add(
            MailTemplateVersionText(
                id_mail_template_versions=version.id_mail_template_versions,
                id_languages=langues[code],
                subject=objet,
                preheader=preheader,
                body_html=corps,
            )
        )
    await session.flush()
    return version


async def _verrouiller_modele(session: AsyncSession, id_mail_templates: int) -> None:
    """Une écriture à la fois par modèle : numéros de version et mise en service."""
    await session.execute(
        select(MailTemplate.id_mail_templates)
        .where(MailTemplate.id_mail_templates == id_mail_templates)
        .with_for_update(key_share=True)
    )


async def _mettre_en_service(
    session: AsyncSession, id_mail_templates: int, numero: int | None
) -> None:
    """Met la version `numero` en service, ou aucune."""
    lignes = (
        await session.execute(
            select(MailTemplateVersion).where(
                MailTemplateVersion.id_mail_templates == id_mail_templates
            )
        )
    ).scalars().all()
    # On retire d'abord : l'index n'accepte qu'une version en service à la fois.
    for ligne in lignes:
        if ligne.is_in_service and ligne.version_number != numero:
            ligne.is_in_service = False
    await session.flush()
    for ligne in lignes:
        if ligne.version_number == numero:
            ligne.is_in_service = True
    await session.flush()


async def creer_modele(
    session: AsyncSession, donnees: MailTemplateCreate, par: User
) -> MailTemplateRead:
    """Enregistre un modèle et sa première version, en français."""
    categorie = await _categorie_par_code(session, donnees.category_code)
    nom = donnees.name.strip()
    await _refuser_nom_pris(session, nom)

    modele = MailTemplate(
        id_mail_categories=categorie.id_mail_categories,
        name=nom,
        id_users_created_by=par.id_users,
        id_users_changed_by=par.id_users,
    )
    session.add(modele)
    await session.flush()
    texte = (donnees.subject.strip(), (donnees.preheader or "").strip() or None, donnees.body_html)
    await _ajouter_version(
        session, modele.id_mail_templates, 1, {LANGUE_PAR_DEFAUT: texte}, "Création du modèle.", par
    )
    if donnees.status == TEMPLATE_STATUS_PUBLISHED:
        await _mettre_en_service(session, modele.id_mail_templates, 1)
    if categorie.code == CATEGORY_REMINDER:
        await _poser_rappels(session, modele.id_mail_templates, list(RAPPELS_PAR_DEFAUT))
    await session.commit()
    logger.info("Modèle de mail %s créé", modele.id_mail_templates)
    return await _fiche_modele(session, modele.id_mail_templates)


async def modifier_modele(
    session: AsyncSession, id_mail_templates: int, donnees: MailTemplateUpdate, par: User
) -> MailTemplateRead:
    """Modifie un modèle.

    Un changement de texte crée une version **hors service** : ce qui part ne change qu'à la
    mise en service. `status` « published » met la dernière version en service, « draft » n'en
    laisse aucune.
    """
    await _verrouiller_modele(session, id_mail_templates)
    modele, categorie, _ = await charger_modele(session, id_mail_templates)
    champs = donnees.model_dump(exclude_unset=True)
    langue = donnees.language_code

    if champs.get("category_code"):
        categorie = await _categorie_par_code(session, str(champs["category_code"]))
        modele.id_mail_categories = categorie.id_mail_categories
    if champs.get("name"):
        modele.name = str(champs["name"]).strip()
        with session.no_autoflush:
            await _refuser_nom_pris(session, modele.name, sauf=id_mail_templates)
    modele.id_users_changed_by = par.id_users

    derniere = (await versions_de(session, [id_mail_templates]))[id_mail_templates][-1]
    numero = derniere.numero
    if {"subject", "preheader", "body_html"} & champs.keys():
        if langue not in await _langues(session):
            raise ApiError("language_unknown", f"Langue inconnue : « {langue} ».", 422)
        ancien = derniere.textes.get(langue)
        if ancien is None and not (champs.get("subject") and champs.get("body_html")):
            raise ApiError(
                "translation_incomplete",
                "Une nouvelle langue demande au moins l'objet et le corps.",
                422,
            )
        objet = str(champs.get("subject") or (ancien.subject if ancien else "")).strip()
        preheader = (
            (str(champs["preheader"] or "")).strip() or None
            if "preheader" in champs
            else (ancien.preheader if ancien else None)
        )
        corps = str(champs.get("body_html") or (ancien.body_html if ancien else ""))
        if ancien is None or (objet, preheader, corps) != (
            ancien.subject,
            ancien.preheader,
            ancien.body_html,
        ):
            textes = {
                code: (t.subject, t.preheader, t.body_html) for code, t in derniere.textes.items()
            }
            textes[langue] = (objet, preheader, corps)
            numero += 1
            await _ajouter_version(
                session, id_mail_templates, numero, textes, donnees.change_note, par
            )

    if champs.get("status") == TEMPLATE_STATUS_PUBLISHED:
        await _mettre_en_service(session, id_mail_templates, numero)
    elif champs.get("status"):
        await _mettre_en_service(session, id_mail_templates, None)

    await session.commit()
    logger.info("Modèle de mail %s modifié", id_mail_templates)
    return await _fiche_modele(session, id_mail_templates, langue)


async def activer_version(
    session: AsyncSession, id_mail_templates: int, numero: int, par: User
) -> MailTemplateRead:
    """Met une version en service, la dernière ou une plus ancienne."""
    await _verrouiller_modele(session, id_mail_templates)
    modele, _, _ = await charger_modele(session, id_mail_templates)
    versions = (await versions_de(session, [id_mail_templates]))[id_mail_templates]
    if numero not in [v.numero for v in versions]:
        raise NotFoundError("Version introuvable.")
    modele.id_users_changed_by = par.id_users
    await _mettre_en_service(session, id_mail_templates, numero)
    await session.commit()
    return await _fiche_modele(session, id_mail_templates)


async def _poser_rappels(
    session: AsyncSession, id_mail_templates: int, minutes: list[int]
) -> None:
    """Active exactement ces délais ; les autres sont désactivés, pas supprimés."""
    existants = {
        ligne.minutes_before_send: ligne
        for ligne in (
            await session.execute(
                select(NewsletterReminderSchedule).where(
                    NewsletterReminderSchedule.id_mail_templates == id_mail_templates
                )
            )
        ).scalars()
    }
    for delai, ligne in existants.items():
        ligne.is_enabled = delai in minutes
    for delai in sorted(set(minutes)):
        if delai not in existants:
            session.add(
                NewsletterReminderSchedule(
                    id_mail_templates=id_mail_templates, minutes_before_send=delai
                )
            )
    await session.flush()


async def definir_rappels(
    session: AsyncSession, id_mail_templates: int, minutes: list[int]
) -> MailTemplateRead:
    _, categorie, _ = await charger_modele(session, id_mail_templates)
    if categorie.code != CATEGORY_REMINDER:
        raise ConflictError("Seul un modèle de rappel porte des délais.")
    await _poser_rappels(session, id_mail_templates, minutes)
    await session.commit()
    return await _fiche_modele(session, id_mail_templates)


async def archiver_modele(session: AsyncSession, id_mail_templates: int, par: User) -> None:
    """Archive le modèle. Les envois produits continuent d'y renvoyer."""
    modele, _, _ = await charger_modele(session, id_mail_templates)
    modele.deleted_at = datetime.now(UTC)
    modele.id_users_changed_by = par.id_users
    await session.commit()
    logger.info("Modèle de mail %s archivé", id_mail_templates)


async def lister_versions(
    session: AsyncSession, id_mail_templates: int
) -> list[MailTemplateVersionRead]:
    """Historique des versions, la plus récente en tête."""
    await charger_modele(session, id_mail_templates)
    versions = (await versions_de(session, [id_mail_templates]))[id_mail_templates]
    auteurs = {
        utilisateur.id_users: utilisateur.nom_affiche
        for utilisateur in (
            await session.execute(
                select(User).where(
                    User.id_users.in_([v.ligne.id_users_created_by for v in versions])
                )
            )
        ).scalars()
    }
    return [
        MailTemplateVersionRead(
            id_mail_template_versions=v.ligne.id_mail_template_versions,
            version_number=v.numero,
            label=f"v{v.numero}",
            is_in_service=v.ligne.is_in_service,
            languages=sorted(v.textes),
            subject=v.texte().subject,
            change_note=v.ligne.change_note,
            author_name=auteurs.get(v.ligne.id_users_created_by or 0),
            created_at=v.ligne.created_at,
        )
        for v in reversed(versions)
    ]


async def installer_les_standards(
    session: AsyncSession, par: User, fichier: str | None = None
) -> list[MailTemplateRead]:
    """Installe les modèles livrés avec l'application, ou seulement celui de `fichier`.

    Idempotent : un modèle standard déjà présent n'est ni recréé ni réécrit —
    il a pu être modifié depuis, et l'écraser perdrait ce travail.
    """
    crees: list[int] = []
    for standard in MODELES_STANDARDS:
        if fichier is not None and standard["fichier"] != fichier:
            continue
        existe = (
            await session.execute(
                select(MailTemplate.id_mail_templates).where(
                    MailTemplate.name == standard["name"], MailTemplate.deleted_at.is_(None)
                )
            )
        ).first()
        if existe is not None:
            continue

        categorie = await _categorie_par_code(session, standard["category"])
        modele = MailTemplate(
            id_mail_categories=categorie.id_mail_categories,
            name=standard["name"],
            is_standard=True,
            id_users_created_by=par.id_users,
            id_users_changed_by=par.id_users,
        )
        session.add(modele)
        await session.flush()
        texte = (
            standard["subject"],
            standard["preheader"],
            renderer.corps_standard(standard["fichier"]),
        )
        await _ajouter_version(
            session,
            modele.id_mail_templates,
            1,
            {LANGUE_PAR_DEFAUT: texte},
            "Modèle standard installé.",
            par,
        )
        await _mettre_en_service(session, modele.id_mail_templates, 1)
        if categorie.code == CATEGORY_REMINDER:
            await _poser_rappels(session, modele.id_mail_templates, list(RAPPELS_PAR_DEFAUT))
        crees.append(modele.id_mail_templates)

    await session.commit()
    logger.info("Modèles standards : %s installé(s)", len(crees))
    return [await _fiche_modele(session, identifiant) for identifiant in crees]


def _valeurs_completees(variables: dict[str, str]) -> dict[str, str]:
    """Valeurs fournies, complétées par les valeurs d'exemple."""
    return {**VALEURS_EXEMPLE, **{k: v for k, v in variables.items() if v != ""}}


async def apercu_modele(
    session: AsyncSession,
    id_mail_templates: int,
    variables: dict[str, str],
    version: int | None = None,
    langue: str | None = None,
) -> MailTemplatePreviewRead:
    """Le message tel qu'il partira, variables substituées."""
    await charger_modele(session, id_mail_templates)
    versions = (await versions_de(session, [id_mail_templates]))[id_mail_templates]
    choisie = versions[-1] if version is None else next(
        (v for v in versions if v.numero == version), None
    )
    if choisie is None:
        raise NotFoundError("Version introuvable.")
    texte = choisie.texte(langue)
    valeurs = _valeurs_completees(variables)
    attendues = renderer.variables_de(texte.subject, texte.body_html)
    html_rendu = renderer.rendre_html(texte.body_html, texte.subject, texte.preheader, valeurs)
    return MailTemplatePreviewRead(
        subject=renderer.substituer(texte.subject, valeurs, echapper=False),
        preheader=renderer.substituer(texte.preheader or texte.subject, valeurs, echapper=False),
        html=html_rendu,
        text=renderer.rendre_texte(html_rendu),
        variables=attendues,
        missing_variables=[nom for nom in attendues if nom not in valeurs],
    )


# ---------------------------------------------------------------------------
# Envois
# ---------------------------------------------------------------------------


def _taux(delivered: int, targeted: int) -> int:
    return round(delivered / targeted * 100) if targeted else 0


def _envoi_to_read(
    envoi: NewsletterSend,
    categorie: MailCategory,
    statut: NewsletterSendStatus,
    auteur: User | None,
    compte: EmailAccountRead | None,
) -> NewsletterSendRead:
    tente = statut.code in (SEND_STATUS_SENT, SEND_STATUS_PARTIAL)
    rejets = max(0, envoi.recipient_count - envoi.delivered_count) if tente else 0
    return NewsletterSendRead(
        id_newsletter_sends=envoi.id_newsletter_sends,
        category_code=categorie.code,
        category_label=categorie.label,
        status_code=statut.code,
        status_label=statut.label,
        subject=envoi.subject,
        event_title=envoi.event_title,
        template_name=envoi.template_name_denormalized,
        template_version=envoi.template_version_denormalized,
        id_mail_templates=envoi.id_mail_templates,
        id_email_accounts=envoi.id_email_accounts,
        account_label=compte.label if compte else "Compte archivé",
        account_from_email=compte.from_email if compte else "—",
        recipient_count=envoi.recipient_count,
        delivered_count=envoi.delivered_count,
        bounce_count=rejets,
        delivery_rate=_taux(envoi.delivered_count, envoi.recipient_count) if tente else 0,
        failure_note=envoi.failure_note,
        scheduled_at=envoi.scheduled_at,
        sent_at=envoi.sent_at,
        created_by_name=auteur.nom_affiche if auteur is not None else None,
        created_at=envoi.created_at,
        id_webinars=envoi.id_webinars,
        is_manual=envoi.is_manual,
        is_registration_confirmation=envoi.is_registration_confirmation,
        is_webinar_audience=envoi.is_webinar_audience,
    )


async def _comptes_par_id(session: AsyncSession) -> dict[int, EmailAccountRead]:
    """Les comptes d'envoi, lus par le service du module qui les détient."""
    comptes = await comptes_envoi.lister_comptes(session)
    return {compte.id_email_accounts: compte for compte in comptes}


def _conditions_envois(
    id_email_accounts: int | None,
    category_code: str | None,
    status_code: str | None,
    recherche: str | None,
    id_webinars: int | None = None,
) -> list[Any]:
    conditions: list[Any] = []
    if id_webinars is not None:
        conditions.append(NewsletterSend.id_webinars == id_webinars)
    if id_email_accounts is not None:
        conditions.append(NewsletterSend.id_email_accounts == id_email_accounts)
    if category_code:
        conditions.append(MailCategory.code == category_code)
    if status_code:
        conditions.append(NewsletterSendStatus.code == status_code)
    if recherche:
        motif = f"%{recherche.strip().lower()}%"
        conditions.append(
            func.lower(NewsletterSend.subject).like(motif)
            | func.lower(NewsletterSend.template_name_denormalized).like(motif)
            | func.lower(func.coalesce(NewsletterSend.event_title, "")).like(motif)
        )
    return conditions


def _jointures(requete: Any) -> Any:
    """Pose les deux jointures communes aux requetes d'envois.

    Typee en `Any` a dessein : `Select` est un generique VARIADIQUE, et le
    traverser dans une fonction perd la liste de ses colonnes. L'ecrire
    precisement couterait plus cher que ce que ca rapporte ici.
    """
    return requete.join(
        MailCategory, MailCategory.id_mail_categories == NewsletterSend.id_mail_categories
    ).join(
        NewsletterSendStatus,
        NewsletterSendStatus.id_newsletter_send_statuses
        == NewsletterSend.id_newsletter_send_statuses,
    )


async def lister_envois(
    session: AsyncSession,
    params: PageParams,
    id_email_accounts: int | None = None,
    category_code: str | None = None,
    status_code: str | None = None,
    recherche: str | None = None,
    id_webinars: int | None = None,
) -> Page[NewsletterSendRead]:
    """Envois, du plus récent au plus ancien.

    `id_email_accounts` vide signifie « tous les comptes cumulés ».
    """
    conditions = _conditions_envois(
        id_email_accounts, category_code, status_code, recherche, id_webinars
    )

    total: int = (
        await session.execute(
            _jointures(select(func.count()).select_from(NewsletterSend)).where(*conditions)
        )
    ).scalar_one()

    lignes = (
        await session.execute(
            _jointures(select(NewsletterSend, MailCategory, NewsletterSendStatus, User))
            .outerjoin(User, User.id_users == NewsletterSend.id_users_created_by)
            .where(*conditions)
            .order_by(
                func.coalesce(NewsletterSend.sent_at, NewsletterSend.created_at).desc(),
                NewsletterSend.id_newsletter_sends.desc(),
            )
            .offset(params.offset)
            .limit(params.size)
        )
    ).all()

    comptes = await _comptes_par_id(session)
    items = [
        _envoi_to_read(envoi, categorie, statut, auteur, comptes.get(envoi.id_email_accounts))
        for envoi, categorie, statut, auteur in lignes
    ]
    return Page.build(items, int(total), params)


async def _empreinte_envoi(session: AsyncSession, id_newsletter_sends: int) -> Any:
    return (
        await session.execute(
            select(
                NewsletterSend.id_newsletter_send_statuses,
                NewsletterSend.updated_at,
                func.count(NewsletterSendHistory.id_history_newsletter_sends),
            )
            .outerjoin(
                NewsletterSendHistory,
                NewsletterSendHistory.id_newsletter_sends == NewsletterSend.id_newsletter_sends,
            )
            .where(NewsletterSend.id_newsletter_sends == id_newsletter_sends)
            .group_by(NewsletterSend.id_newsletter_sends)
        )
    ).first()


async def obtenir_envoi(
    session: AsyncSession, id_newsletter_sends: int
) -> NewsletterSendDetailRead:
    """La fiche d'un envoi, relue si le serveur l'a changée pendant la lecture."""
    for _ in range(3):
        avant = await _empreinte_envoi(session, id_newsletter_sends)
        fiche = await _lire_envoi(session, id_newsletter_sends)
        if await _empreinte_envoi(session, id_newsletter_sends) == avant:
            break
    return fiche


async def _lire_envoi(
    session: AsyncSession, id_newsletter_sends: int
) -> NewsletterSendDetailRead:
    """Un envoi et le sort de chacun de ses destinataires."""
    ligne = (
        await session.execute(
            _jointures(select(NewsletterSend, MailCategory, NewsletterSendStatus, User))
            .outerjoin(User, User.id_users == NewsletterSend.id_users_created_by)
            .where(NewsletterSend.id_newsletter_sends == id_newsletter_sends)
            .execution_options(populate_existing=True)
        )
    ).first()
    if ligne is None:
        raise NotFoundError("Envoi introuvable.")
    envoi, categorie, statut, auteur = ligne

    destinataires = (
        await session.execute(
            select(NewsletterSendRecipient)
            .where(NewsletterSendRecipient.id_newsletter_sends == id_newsletter_sends)
            .order_by(
                NewsletterSendRecipient.is_delivered,
                NewsletterSendRecipient.email,
            )
        )
    ).scalars()

    comptes = await _comptes_par_id(session)
    fiche = _envoi_to_read(envoi, categorie, statut, auteur, comptes.get(envoi.id_email_accounts))
    lignes_destinataires = [
        NewsletterSendRecipientRead.model_validate(destinataire) for destinataire in destinataires
    ]
    journal = await session.execute(
        select(NewsletterSendHistory, NewsletterSendStatus, User)
        .join(
            NewsletterSendStatus,
            NewsletterSendStatus.id_newsletter_send_statuses
            == NewsletterSendHistory.id_newsletter_send_statuses,
        )
        .outerjoin(User, User.id_users == NewsletterSendHistory.id_users_changed_by)
        .where(NewsletterSendHistory.id_newsletter_sends == id_newsletter_sends)
        .order_by(NewsletterSendHistory.id_history_newsletter_sends)
    )
    maintenant = datetime.now(UTC)
    en_echec = any(
        r.sent_at
        and not r.is_delivered
        and not (r.sending_until and r.sending_until > maintenant)
        for r in lignes_destinataires
    )
    return NewsletterSendDetailRead(
        **fiche.model_dump(),
        recipients=lignes_destinataires,
        history=[
            NewsletterSendHistoryRead(
                status_code=etat.code,
                status_label=etat.label,
                created_at=ligne_journal.created_at,
                author_name=personne.nom_affiche if personne else None,
                comment=ligne_journal.commentaires_users,
            )
            for ligne_journal, etat, personne in journal.all()
        ],
        can_cancel=statut.code in (SEND_STATUS_SCHEDULED, SEND_STATUS_IN_PROGRESS)
        and not envoi.is_registration_confirmation,
        can_retry=en_echec and statut.code != SEND_STATUS_CANCELLED,
    )


async def statistiques(
    session: AsyncSession, id_email_accounts: int | None = None
) -> NewsletterStatsRead:
    """Chiffres d'en-tête, recalculés à la demande.

    Rien n'est mis en cache : le bouton « Actualiser » de l'écran doit pouvoir
    montrer l'effet d'un envoi fait à la seconde d'avant.
    """
    conditions = _conditions_envois(id_email_accounts, None, None, None)

    lignes = (
        await session.execute(
            _jointures(
                select(
                    NewsletterSendStatus.code,
                    func.count(),
                    func.sum(NewsletterSend.recipient_count),
                    func.sum(NewsletterSend.delivered_count),
                ).select_from(NewsletterSend)
            )
            .where(*conditions)
            .group_by(NewsletterSendStatus.code)
        )
    ).all()

    envois = 0
    tentes = 0
    vises = 0
    remis = 0
    a_reprendre = 0
    for code, nombre, destinataires, delivres in lignes:
        envois += int(nombre)
        if code in (SEND_STATUS_SENT, SEND_STATUS_PARTIAL):
            tentes += int(nombre)
            vises += int(destinataires or 0)
            remis += int(delivres or 0)
        if code in (SEND_STATUS_PARTIAL, SEND_STATUS_FAILED):
            a_reprendre += int(nombre)

    par_categorie = (
        await session.execute(
            _jointures(
                select(
                    MailCategory.code, MailCategory.label, func.count(), MailCategory.sort_order
                ).select_from(NewsletterSend)
            )
            .where(*conditions)
            .group_by(MailCategory.code, MailCategory.label, MailCategory.sort_order)
            .order_by(MailCategory.sort_order)
        )
    ).all()

    par_statut = (
        await session.execute(
            _jointures(
                select(
                    NewsletterSendStatus.code,
                    NewsletterSendStatus.label,
                    func.count(),
                    NewsletterSendStatus.sort_order,
                ).select_from(NewsletterSend)
            )
            .where(*conditions)
            .group_by(
                NewsletterSendStatus.code,
                NewsletterSendStatus.label,
                NewsletterSendStatus.sort_order,
            )
            .order_by(NewsletterSendStatus.sort_order)
        )
    ).all()

    return NewsletterStatsRead(
        sends=envois,
        attempted=tentes,
        targeted=vises,
        delivered=remis,
        bounced=max(0, vises - remis),
        delivery_rate=_taux(remis, vises),
        needing_attention=a_reprendre,
        by_category=[
            CompteRead(code=code, label=label, count=int(nombre))
            for code, label, nombre, _ in par_categorie
        ],
        by_status=[
            CompteRead(code=code, label=label, count=int(nombre))
            for code, label, nombre, _ in par_statut
        ],
        computed_at=datetime.now(UTC),
    )
