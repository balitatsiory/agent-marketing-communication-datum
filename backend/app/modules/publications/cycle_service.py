"""Cycle de vie des publications sur les tables cibles (lot P2).

Une publication porte le contenu commun ; chaque compte visé est une **cible** avec sa légende, sa
date et son statut. Tout ce qui change écrit, **dans la même transaction**, la ligne et sa ligne de
journal : `_ecrire_publication` et `_ecrire_cible` sont les seuls endroits qui modifient un statut.
Les journaux sont en ajout seul (déclencheur) : rien n'y est jamais réécrit.

Les règles viennent de `IAdocs/architecture.md` (« Publications : statuts, événements et règles »,
scénarios A à D). Les routes sont sous `/publications-v2`.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import ApiError, ConflictError, NotFoundError, PermissionDeniedError
from app.core.pagination import Page, PageParams
from app.modules.media.models import Media
from app.modules.notifications import service as notification_service
from app.modules.notifications.constants import (
    SOURCE_INTERNAL,
    TYPE_CORRECTION_SUGGESTED,
    TYPE_PUBLICATION_APPROVED,
    TYPE_PUBLICATION_REJECTED,
    TYPE_TEAM_ACTIVITY,
    TYPE_VALIDATION_REQUEST,
)
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.constants import (
    DROIT_CREER,
    DROIT_LIRE,
    DROIT_RELIRE,
    DROIT_VALIDER_LES_SIENNES,
)
from app.modules.publications.cycle_constants import (
    CIB_AWAITING,
    CIB_CANCELLED,
    CIB_FAILED,
    CIB_PUBLISHED,
    CIB_PUBLISHING,
    CIB_SCHEDULED,
    CIBLES_ANNULABLES,
    CIBLES_EN_VIE_EXCLUES,
    ENTITE_NOTIFICATION,
    EV_CIB_CANCELLED,
    EV_CIB_CREATED,
    EV_CIB_DESCRIPTION_EDITED,
    EV_CIB_DESCRIPTION_EDITED_ON_PLATFORM,
    EV_CIB_RESCHEDULED,
    EV_CIB_RETRIED,
    EV_CIB_SCHEDULED,
    EV_CIB_UNSCHEDULED,
    EV_PUB_APPROVED,
    EV_PUB_CANCELLED,
    EV_PUB_COMMENT,
    EV_PUB_CONTENT_MODIFIED,
    EV_PUB_CORRECTION_REQUESTED,
    EV_PUB_CREATED,
    EV_PUB_CREATED_SUBMITTED,
    EV_PUB_FAILED,
    EV_PUB_PARTIALLY_PUBLISHED,
    EV_PUB_PUBLISHED,
    EV_PUB_REJECTED,
    EV_PUB_RETRIED,
    EV_PUB_SCHEDULED,
    EV_PUB_SUBMITTED,
    PUB_APPROVED,
    PUB_CANCELLED,
    PUB_DRAFT,
    PUB_FAILED,
    PUB_NEEDS_CORRECTION,
    PUB_PARTIALLY_PUBLISHED,
    PUB_PENDING_REVIEW,
    PUB_PUBLISHED,
    PUB_PUBLISHING,
    PUB_REJECTED,
    PUB_SCHEDULED,
    PUBLICATIONS_ANNULABLES,
    PUBLICATIONS_DE_L_AUTEUR,
)
from app.modules.publications.cycle_schemas import (
    ApprobationInput,
    AuteurRead,
    CibleCreate,
    CibleRead,
    CibleUpdate,
    EvenementRead,
    MediaRead,
    ProgrammationInput,
    PublicationCycleCreate,
    PublicationCycleRead,
    PublicationCycleSummaryRead,
    PublicationCycleUpdate,
    RelanceInput,
)
from app.modules.publications.models_cibles import (
    DeliveryEventType,
    DeliveryStatus,
    PublicationEventType,
    PublicationHistory,
    PublicationMedia,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
    PublicationTargetHistory,
)
from app.modules.referentials import service as referentials_service
from app.modules.referentials.models import Format
from app.modules.social_accounts.constants import STATUT_DEBRANCHE
from app.modules.social_accounts.models import SocialAccount, SocialAccountStatus
from app.modules.users.deps import codes_de
from app.modules.users.models import Permission, User, UserPermission
from app.modules.webinars import service as webinars_service
from app.modules.webinars.schemas import PublicationLinkCreate

STATUT_COMPTE_DEBRANCHE = "disconnected"


# ---------------------------------------------------------------------------
# Référentiels : code <-> identifiant
# ---------------------------------------------------------------------------


@dataclass
class _Referentiels:
    """Les quatre vocabulaires, lus une fois par appel : ils sont petits et ne changent pas."""

    statut_pub: dict[str, int] = field(default_factory=dict)
    statut_pub_code: dict[int, str] = field(default_factory=dict)
    statut_pub_label: dict[int, str] = field(default_factory=dict)
    statut_cib: dict[str, int] = field(default_factory=dict)
    statut_cib_code: dict[int, str] = field(default_factory=dict)
    statut_cib_label: dict[int, str] = field(default_factory=dict)
    evenement_pub: dict[str, int] = field(default_factory=dict)
    evenement_pub_code: dict[int, str] = field(default_factory=dict)
    evenement_pub_label: dict[int, str] = field(default_factory=dict)
    evenement_cib: dict[str, int] = field(default_factory=dict)
    evenement_cib_code: dict[int, str] = field(default_factory=dict)
    evenement_cib_label: dict[int, str] = field(default_factory=dict)

    @classmethod
    async def charger(cls, session: AsyncSession) -> "_Referentiels":
        refs = cls()
        for ligne in (await session.execute(select(PublicationStatus))).scalars():
            refs.statut_pub[ligne.code] = ligne.id_publication_statuses
            refs.statut_pub_code[ligne.id_publication_statuses] = ligne.code
            refs.statut_pub_label[ligne.id_publication_statuses] = ligne.label
        for cible in (await session.execute(select(DeliveryStatus))).scalars():
            refs.statut_cib[cible.code] = cible.id_delivery_statuses
            refs.statut_cib_code[cible.id_delivery_statuses] = cible.code
            refs.statut_cib_label[cible.id_delivery_statuses] = cible.label
        for evt in (await session.execute(select(PublicationEventType))).scalars():
            refs.evenement_pub[evt.code] = evt.id_publication_event_types
            refs.evenement_pub_code[evt.id_publication_event_types] = evt.code
            refs.evenement_pub_label[evt.id_publication_event_types] = evt.label
        for evc in (await session.execute(select(DeliveryEventType))).scalars():
            refs.evenement_cib[evc.code] = evc.id_delivery_event_types
            refs.evenement_cib_code[evc.id_delivery_event_types] = evc.code
            refs.evenement_cib_label[evc.id_delivery_event_types] = evc.label
        return refs


@dataclass
class _Contexte:
    """Une publication chargée et verrouillée, avec ses cibles, les droits de l'utilisateur."""

    session: AsyncSession
    refs: _Referentiels
    pub: PublicationRecord
    cibles: list[PublicationTarget]
    utilisateur: User
    droits: frozenset[str]

    @property
    def statut(self) -> str:
        return self.refs.statut_pub_code[self.pub.id_publication_statuses]

    def statut_cible(self, cible: PublicationTarget) -> str:
        return self.refs.statut_cib_code[cible.id_delivery_statuses]

    @property
    def est_auteur(self) -> bool:
        return self.pub.id_users_created_by == self.utilisateur.id_users

    @property
    def cibles_en_vie(self) -> list[PublicationTarget]:
        return [c for c in self.cibles if self.statut_cible(c) not in CIBLES_EN_VIE_EXCLUES]

    @property
    def peut_approuver(self) -> bool:
        """`canApprove` : relire, et ne pas être l'auteur sauf droit de valider les siennes."""
        return DROIT_RELIRE in self.droits and (
            not self.est_auteur or DROIT_VALIDER_LES_SIENNES in self.droits
        )


# ---------------------------------------------------------------------------
# Fonction d'écriture unique : la ligne et son journal, ensemble
# ---------------------------------------------------------------------------


def _ecrire_publication(
    ctx: _Contexte,
    evenement: str,
    statut: str,
    *,
    personne: bool = True,
    commentaire: str | None = None,
) -> None:
    """Pose le statut de la publication et écrit sa ligne de journal."""
    refs = ctx.refs
    ctx.pub.id_publication_statuses = refs.statut_pub[statut]
    ctx.session.add(
        PublicationHistory(
            id_publications=ctx.pub.id_publications,
            id_publication_event_types=refs.evenement_pub[evenement],
            id_publication_statuses=refs.statut_pub[statut],
            id_users_changed_by=ctx.utilisateur.id_users if personne else None,
            commentaires_users=commentaire,
        )
    )


def _ecrire_cible(
    ctx: _Contexte,
    cible: PublicationTarget,
    evenement: str,
    statut: str,
    *,
    personne: bool = True,
    commentaire: str | None = None,
    scheduled_at: datetime | None = None,
    description: str | None = None,
    erreur: dict[str, Any] | None = None,
) -> None:
    """Pose le statut d'une cible et écrit sa ligne de journal.

    `scheduled_at` n'est écrite que pour `created`, `scheduled`, `rescheduled` et `retried`,
    `description` que pour `created` (légende de départ), `description_edited` et
    `description_edited_on_platform`.
    """
    refs = ctx.refs
    cible.id_delivery_statuses = refs.statut_cib[statut]
    ctx.session.add(
        PublicationTargetHistory(
            id_publication_targets=cible.id_publication_targets,
            id_delivery_event_types=refs.evenement_cib[evenement],
            id_delivery_statuses=refs.statut_cib[statut],
            new_scheduled_at=scheduled_at,
            new_description_publication_targets=description,
            id_users_changed_by=ctx.utilisateur.id_users if personne else None,
            commentaires_users=commentaire,
            error_message_json=erreur,
        )
    )


def resume_statut(statuts_des_cibles: list[str]) -> str | None:
    """Statut d'une publication programmée, résumé de ses cibles vivantes.

    Aucune cible partie → `scheduled` ; au moins une partie et d'autres pas terminées →
    `publishing` ; toutes terminées → `published`, `partially_published` ou `failed`.
    `None` : plus aucune cible vivante, ou des cibles pas encore programmées.
    """
    vivantes = [s for s in statuts_des_cibles if s not in CIBLES_EN_VIE_EXCLUES]
    if not vivantes or CIB_AWAITING in vivantes:
        return None
    if all(s == CIB_SCHEDULED for s in vivantes):
        return PUB_SCHEDULED
    if any(s in (CIB_PUBLISHING, CIB_SCHEDULED) for s in vivantes):
        return PUB_PUBLISHING
    parues = [s for s in vivantes if s == CIB_PUBLISHED]
    if len(parues) == len(vivantes):
        return PUB_PUBLISHED
    if not parues:
        return PUB_FAILED
    return PUB_PARTIALLY_PUBLISHED


def recalculer_statut(ctx: _Contexte, *, personne: bool = False) -> None:
    """Remet le statut de la publication d'accord avec ses cibles (planificateur : sans nom)."""
    nouveau = resume_statut([ctx.statut_cible(c) for c in ctx.cibles])
    if nouveau is None or nouveau == ctx.statut:
        return
    evenement = {
        PUB_PUBLISHED: EV_PUB_PUBLISHED,
        PUB_PARTIALLY_PUBLISHED: EV_PUB_PARTIALLY_PUBLISHED,
        PUB_FAILED: EV_PUB_FAILED,
        PUB_SCHEDULED: EV_PUB_SCHEDULED,
        PUB_PUBLISHING: EV_PUB_RETRIED,
    }[nouveau]
    _ecrire_publication(ctx, evenement, nouveau, personne=personne)


# ---------------------------------------------------------------------------
# Chargement
# ---------------------------------------------------------------------------


async def _droits(session: AsyncSession, utilisateur: User) -> frozenset[str]:
    return frozenset(await codes_de(session, utilisateur.id_users))


async def _charger(
    session: AsyncSession,
    id_publications: int,
    utilisateur: User,
    *,
    verrouiller: bool,
) -> _Contexte:
    """La publication, ses cibles et les droits. Verrouillée pour toute écriture."""
    requete = select(PublicationRecord).where(PublicationRecord.id_publications == id_publications)
    if verrouiller:
        requete = requete.with_for_update().execution_options(populate_existing=True)
    pub = (await session.execute(requete)).scalar_one_or_none()
    if pub is None:
        raise NotFoundError("Publication introuvable.")
    cibles = list(
        (
            await session.execute(
                select(PublicationTarget)
                .where(PublicationTarget.id_publications == id_publications)
                .order_by(PublicationTarget.id_publication_targets)
                .execution_options(populate_existing=verrouiller)
            )
        )
        .scalars()
        .all()
    )
    return _Contexte(
        session=session,
        refs=await _Referentiels.charger(session),
        pub=pub,
        cibles=cibles,
        utilisateur=utilisateur,
        droits=await _droits(session, utilisateur),
    )


def _cible_de(ctx: _Contexte, id_publication_targets: int) -> PublicationTarget:
    for cible in ctx.cibles:
        if cible.id_publication_targets == id_publication_targets:
            return cible
    raise NotFoundError("Cette cible n'existe pas dans cette publication.")


# ---------------------------------------------------------------------------
# Validation du contenu
# ---------------------------------------------------------------------------


def _en_utc(quand: datetime) -> datetime:
    return quand if quand.tzinfo is not None else quand.replace(tzinfo=UTC)


def _exiger_future(quand: datetime, *, ce_qui: str = "La date de publication") -> None:
    if _en_utc(quand) <= datetime.now(UTC):
        raise ApiError("validation_error", f"{ce_qui} doit être dans le futur.", status_code=422)


async def _comptes(
    session: AsyncSession, cibles: list[CibleCreate], format_: Format
) -> dict[int, tuple[SocialAccount, SocialPlatform]]:
    """Les comptes visés : raccordés, et dont le réseau accepte le format."""
    identifiants = [c.id_social_accounts for c in cibles]
    if len(set(identifiants)) != len(identifiants):
        raise ApiError(
            "validation_error", "Un compte ne peut être visé qu'une fois.", status_code=422
        )
    lignes = (
        await session.execute(
            select(SocialAccount, SocialPlatform, SocialAccountStatus.code)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(
                SocialAccount.id_social_accounts.in_(identifiants),
                SocialAccount.deleted_at.is_(None),
            )
        )
    ).all()
    trouves = {compte.id_social_accounts: (compte, plateforme) for compte, plateforme, _ in lignes}
    for compte, _, statut in lignes:
        if statut == STATUT_COMPTE_DEBRANCHE:
            raise ApiError(
                "validation_error",
                f"Le compte « {compte.account_display_name} » est débranché.",
                status_code=422,
            )
    for identifiant in identifiants:
        if identifiant not in trouves:
            raise ApiError(
                "validation_error", f"Le compte n°{identifiant} n'existe pas.", status_code=422
            )
    codes = [trouves[i][1].code for i in identifiants]
    await referentials_service.verifier_formats_acceptes(session, format_.code, codes)
    return trouves


def _verifier_legende(
    description: str | None, plateforme: SocialPlatform, compte: SocialAccount
) -> None:
    limite = plateforme.max_description_length
    if description and limite is not None and len(description) > limite:
        raise ApiError(
            "validation_error",
            f"La légende de « {compte.account_display_name} » dépasse {limite} caractères.",
            status_code=422,
        )


def _nature(media: Media) -> str:
    if media.file_type.startswith("image/"):
        return "image"
    if media.file_type.startswith("video/"):
        return "video"
    return "document"


async def _medias(session: AsyncSession, identifiants: list[int], format_: Format) -> list[Media]:
    """Les fichiers de la Médiathèque : présents, uniques, du bon genre, en nombre permis."""
    if len(set(identifiants)) != len(identifiants):
        raise ApiError(
            "validation_error", "Un même média ne peut figurer qu'une fois.", status_code=422
        )
    if len(identifiants) > format_.max_media_count:
        raise ApiError(
            "validation_error",
            f"Le format « {format_.label} » accepte {format_.max_media_count} média(s) au plus.",
            status_code=422,
        )
    lignes = {
        m.id_media: m
        for m in (
            await session.execute(
                select(Media).where(Media.id_media.in_(identifiants), Media.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    }
    medias: list[Media] = []
    for identifiant in identifiants:
        media = lignes.get(identifiant)
        if media is None:
            raise ApiError(
                "media_not_found",
                f"Le média n°{identifiant} n'existe pas dans la Médiathèque.",
                status_code=422,
            )
        if _nature(media) not in format_.accepted_media_kinds_json:
            raise ApiError(
                "validation_error",
                f"« {media.display_name} » ne convient pas au format « {format_.label} ».",
                status_code=422,
            )
        medias.append(media)
    return medias


async def _format_de(session: AsyncSession, id_formats: int) -> Format:
    return (
        await session.execute(select(Format).where(Format.id_formats == id_formats))
    ).scalar_one()


async def _exiger_soumettable(ctx: _Contexte) -> None:
    """À la soumission : une cible au moins, chacune avec sa légende et une date à venir."""
    vivantes = ctx.cibles_en_vie
    if not vivantes:
        raise ApiError(
            "validation_error", "Choisissez au moins un compte à viser.", status_code=422
        )
    format_ = await _format_de(ctx.session, ctx.pub.id_formats)
    nombre = int(
        (
            await ctx.session.execute(
                select(func.count()).where(
                    PublicationMedia.id_publications == ctx.pub.id_publications
                )
            )
        ).scalar_one()
    )
    if nombre < format_.min_media_count:
        raise ApiError(
            "validation_error",
            f"Le format « {format_.label} » demande au moins {format_.min_media_count} média(s).",
            status_code=422,
        )
    for cible in vivantes:
        if cible.current_scheduled_at_denormalized is None:
            raise ApiError(
                "validation_error",
                "Chaque compte visé a besoin d'une date de publication.",
                status_code=422,
            )
        _exiger_future(cible.current_scheduled_at_denormalized)
        if format_.code != "text" and format_.max_media_count == 0:
            continue
        if not (cible.description_publication_targets or "").strip():
            raise ApiError(
                "validation_error",
                "Chaque compte visé a besoin d'une légende.",
                status_code=422,
            )


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------


async def _ids_avec_droit(session: AsyncSession, code_droit: str) -> set[int]:
    return set(
        (
            await session.execute(
                select(UserPermission.id_users)
                .join(Permission, Permission.id_permissions == UserPermission.id_permissions)
                .where(Permission.code == code_droit, UserPermission.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )


async def _relecteurs(ctx: _Contexte) -> list[int]:
    """Qui reçoit la demande de validation : l'équipe qui relit, sauf l'auteur."""
    relecteurs = await _ids_avec_droit(ctx.session, DROIT_RELIRE)
    autres = (
        (
            await ctx.session.execute(
                select(User.id_users).where(
                    User.id_users.in_(relecteurs),
                    User.id_users != ctx.pub.id_users_created_by,
                    User.deleted_at.is_(None),
                    User.is_active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if autres:
        return list(autres)
    # Équipe d'une personne : l'auteur relit lui-même s'il en a le droit.
    if ctx.pub.id_users_created_by in relecteurs and ctx.est_auteur and ctx.peut_approuver:
        return [ctx.pub.id_users_created_by]
    return []


async def _notifier(
    ctx: _Contexte,
    destinataire: int,
    type_: str,
    titre: str,
    texte: str,
    *,
    action: str | None = None,
    requiert_action: bool = False,
) -> None:
    await notification_service.creer(
        ctx.session,
        id_users_recipient=destinataire,
        id_users_actor=ctx.utilisateur.id_users,
        notification_type=type_,
        source_scope=SOURCE_INTERNAL,
        platform_code=None,
        title=titre,
        body=texte,
        requires_action=requiert_action,
        action_label=action,
        action_url=f"/publications/cycle/{ctx.pub.id_publications}",
        entity_type=ENTITE_NOTIFICATION,
        entity_id=ctx.pub.id_publications,
    )


async def _demander_validation(ctx: _Contexte, *, premiere_fois: bool) -> None:
    await notification_service.marquer_lues_par_entite(
        ctx.session,
        id_users_recipient=ctx.pub.id_users_created_by,
        entity_type=ENTITE_NOTIFICATION,
        entity_id=ctx.pub.id_publications,
    )
    verbe = "a envoyé à la validation" if premiere_fois else "a renvoyé pour validation"
    for destinataire in await _relecteurs(ctx):
        await _notifier(
            ctx,
            destinataire,
            TYPE_VALIDATION_REQUEST,
            f"Validation demandée — « {ctx.pub.title} »",
            f"{ctx.utilisateur.nom_affiche} {verbe} cette publication.",
            action="Voir et valider",
            requiert_action=True,
        )


# ---------------------------------------------------------------------------
# Création
# ---------------------------------------------------------------------------


async def _lier_au_webinaire(
    session: AsyncSession,
    pub: PublicationRecord,
    id_webinars: int,
    role: str | None,
    auteur: User,
) -> None:
    """W3 : rattache la publication au webinaire, avec les mêmes règles que sa fiche.

    Comme avec l'ancien circuit (PUB-5), le droit d'écrire la publication suffit : le droit de
    gérer les webinaires n'est pas demandé.
    """
    if not role:
        raise ApiError(
            "validation_error",
            "Choisissez le rôle de la publication pour ce webinaire.",
            status_code=422,
        )
    await webinars_service.add_publication_link(
        session,
        id_webinars,
        PublicationLinkCreate(type_code=role, id_publications=pub.id_publications),
        auteur,
    )


async def creer(
    session: AsyncSession, data: PublicationCycleCreate, auteur: User
) -> PublicationCycleRead:
    """Crée une publication : brouillon, ou envoyée à la validation (`submit`)."""
    droits = await _droits(session, auteur)
    if DROIT_CREER not in droits:
        raise PermissionDeniedError(f"Créer une publication demande le droit « {DROIT_CREER} ».")
    format_ = await referentials_service.exiger_format(session, data.format_code)
    medias = await _medias(session, data.media_ids, format_)
    comptes = await _comptes(session, data.targets, format_)
    for cible in data.targets:
        compte, plateforme = comptes[cible.id_social_accounts]
        _verifier_legende(cible.description, plateforme, compte)

    refs = await _Referentiels.charger(session)
    pub = PublicationRecord(
        id_publication_statuses=refs.statut_pub[PUB_DRAFT],
        id_formats=format_.id_formats,
        title=data.title,
        id_users_created_by=auteur.id_users,
    )
    session.add(pub)
    await session.flush()
    for position, media in enumerate(medias, start=1):
        session.add(
            PublicationMedia(
                id_publications=pub.id_publications,
                id_media=media.id_media,
                carousel_position=position,
            )
        )
    cibles = [
        PublicationTarget(
            id_publications=pub.id_publications,
            id_social_accounts=c.id_social_accounts,
            id_generation_proposals=c.id_generation_proposals,
            description_publication_targets=c.description or None,
            current_scheduled_at_denormalized=c.scheduled_at,
            id_delivery_statuses=refs.statut_cib[CIB_AWAITING],
        )
        for c in data.targets
    ]
    session.add_all(cibles)
    await session.flush()
    if data.id_webinars is None and data.webinar_role_code:
        raise ApiError("validation_error", "Choisissez le webinaire lié.", status_code=422)
    if data.id_webinars is not None:
        await _lier_au_webinaire(session, pub, data.id_webinars, data.webinar_role_code, auteur)

    ctx = _Contexte(session, refs, pub, cibles, auteur, droits)
    if data.submit:
        await _soumettre(ctx, premiere_fois=True)
    else:
        _ecrire_publication(ctx, EV_PUB_CREATED, PUB_DRAFT)
    await session.commit()
    return await lire(session, pub.id_publications, auteur)


# ---------------------------------------------------------------------------
# Modification du contenu (brouillon ou publication à corriger)
# ---------------------------------------------------------------------------


async def modifier(
    session: AsyncSession, id_publications: int, data: PublicationCycleUpdate, utilisateur: User
) -> PublicationCycleRead:
    """Titre, format, médias et comptes visés : l'auteur, tant que rien n'est parti en relecture.

    À l'étape « à corriger », rien n'est écrit au journal : il l'est d'un seul coup à la nouvelle
    soumission, qui compare ce qui a changé.
    """
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if not ctx.est_auteur or DROIT_CREER not in ctx.droits:
        raise PermissionDeniedError("Seul l'auteur de la publication peut en modifier le contenu.")
    if ctx.statut not in (PUB_DRAFT, PUB_NEEDS_CORRECTION):
        raise ConflictError(
            "Le contenu ne se modifie plus à cette étape : médias, format et comptes sont "
            "verrouillés. Annulez la publication et recréez-la."
        )

    format_ = await _format_de(session, ctx.pub.id_formats)
    if data.format_code is not None:
        format_ = await referentials_service.exiger_format(session, data.format_code)
    if data.title is not None:
        ctx.pub.title = data.title

    # Comptes : la liste donnée remplace l'actuelle.
    if data.targets is not None:
        comptes = await _comptes(session, data.targets, format_)
        await _remplacer_cibles(ctx, data.targets, comptes)
    elif data.format_code is not None:
        vivantes = ctx.cibles_en_vie
        plateformes = await _codes_plateformes(session, [c.id_social_accounts for c in vivantes])
        await referentials_service.verifier_formats_acceptes(
            session, format_.code, [plateformes[c.id_social_accounts] for c in vivantes]
        )
    ctx.pub.id_formats = format_.id_formats

    if data.media_ids is not None:
        medias = await _medias(session, data.media_ids, format_)
        await session.execute(
            delete(PublicationMedia).where(
                PublicationMedia.id_publications == ctx.pub.id_publications
            )
        )
        await session.flush()
        for position, media in enumerate(medias, start=1):
            session.add(
                PublicationMedia(
                    id_publications=ctx.pub.id_publications,
                    id_media=media.id_media,
                    carousel_position=position,
                )
            )
    elif data.format_code is not None:
        await _medias(session, await _ids_medias(session, ctx.pub.id_publications), format_)

    await session.commit()
    return await lire(session, id_publications, utilisateur)


async def _codes_plateformes(session: AsyncSession, ids_comptes: list[int]) -> dict[int, str]:
    lignes = (
        await session.execute(
            select(SocialAccount.id_social_accounts, SocialPlatform.code)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(SocialAccount.id_social_accounts.in_(ids_comptes))
        )
    ).all()
    return dict(lignes)


async def _ids_medias(session: AsyncSession, id_publications: int) -> list[int]:
    return list(
        (
            await session.execute(
                select(PublicationMedia.id_media)
                .where(PublicationMedia.id_publications == id_publications)
                .order_by(PublicationMedia.carousel_position)
            )
        )
        .scalars()
        .all()
    )


async def _remplacer_cibles(
    ctx: _Contexte,
    voulues: list[CibleCreate],
    comptes: dict[int, tuple[SocialAccount, SocialPlatform]],
) -> None:
    """Met les cibles en face de la liste voulue : mise à jour, ajout, retrait."""
    refs = ctx.refs
    existantes = {c.id_social_accounts: c for c in ctx.cibles}
    voulus = {v.id_social_accounts for v in voulues}
    for cible_voulue in voulues:
        compte, plateforme = comptes[cible_voulue.id_social_accounts]
        _verifier_legende(cible_voulue.description, plateforme, compte)
        cible = existantes.get(cible_voulue.id_social_accounts)
        if cible is None:
            nouvelle = PublicationTarget(
                id_publications=ctx.pub.id_publications,
                id_social_accounts=cible_voulue.id_social_accounts,
                id_generation_proposals=cible_voulue.id_generation_proposals,
                description_publication_targets=cible_voulue.description or None,
                current_scheduled_at_denormalized=cible_voulue.scheduled_at,
                id_delivery_statuses=refs.statut_cib[CIB_AWAITING],
            )
            ctx.session.add(nouvelle)
            ctx.cibles.append(nouvelle)
            continue
        if ctx.statut_cible(cible) in CIBLES_EN_VIE_EXCLUES:
            raise ApiError(
                "validation_error",
                f"Le compte « {compte.account_display_name} » a été retiré de cette publication : "
                "recréez la publication pour le viser de nouveau.",
                status_code=422,
            )
        cible.description_publication_targets = cible_voulue.description or None
        cible.current_scheduled_at_denormalized = cible_voulue.scheduled_at
        cible.id_generation_proposals = cible_voulue.id_generation_proposals
    for identifiant, cible in existantes.items():
        if identifiant in voulus or ctx.statut_cible(cible) in CIBLES_EN_VIE_EXCLUES:
            continue
        if await _a_un_journal(ctx.session, cible):
            _ecrire_cible(ctx, cible, EV_CIB_CANCELLED, "cancelled")
        else:
            await ctx.session.delete(cible)
            ctx.cibles.remove(cible)
    await ctx.session.flush()


async def _a_un_journal(session: AsyncSession, cible: PublicationTarget) -> bool:
    return (
        await session.execute(
            select(PublicationTargetHistory.id_history_publication_targets)
            .where(PublicationTargetHistory.id_publication_targets == cible.id_publication_targets)
            .limit(1)
        )
    ).first() is not None


# ---------------------------------------------------------------------------
# Soumission
# ---------------------------------------------------------------------------


async def _etat_journalise(
    session: AsyncSession, cible: PublicationTarget
) -> tuple[str | None, datetime | None, bool]:
    """Légende et date telles que le journal les connaît, et s'il existe un journal."""
    lignes = (
        (
            await session.execute(
                select(PublicationTargetHistory)
                .where(
                    PublicationTargetHistory.id_publication_targets == cible.id_publication_targets
                )
                .order_by(PublicationTargetHistory.id_history_publication_targets)
            )
        )
        .scalars()
        .all()
    )
    description: str | None = None
    date: datetime | None = None
    for ligne in lignes:
        if ligne.new_description_publication_targets is not None:
            description = ligne.new_description_publication_targets
        if ligne.new_scheduled_at is not None:
            date = ligne.new_scheduled_at
    return description, date, bool(lignes)


async def _soumettre(ctx: _Contexte, *, premiere_fois: bool) -> None:
    """Envoie à la validation : le journal reçoit tout ce qui a changé, au même instant."""
    await _exiger_soumettable(ctx)
    if premiere_fois:
        _ecrire_publication(ctx, EV_PUB_CREATED_SUBMITTED, PUB_PENDING_REVIEW)
    else:
        _ecrire_publication(ctx, EV_PUB_SUBMITTED, PUB_PENDING_REVIEW)
    for cible in ctx.cibles_en_vie:
        description, date, journalisee = await _etat_journalise(ctx.session, cible)
        if not journalisee:
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_CREATED,
                CIB_AWAITING,
                scheduled_at=cible.current_scheduled_at_denormalized,
                description=cible.description_publication_targets,
            )
            continue
        if cible.description_publication_targets != description:
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_DESCRIPTION_EDITED,
                CIB_AWAITING,
                description=cible.description_publication_targets or "",
            )
        if cible.current_scheduled_at_denormalized != date:
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_RESCHEDULED,
                CIB_AWAITING,
                scheduled_at=cible.current_scheduled_at_denormalized,
            )
    await ctx.session.flush()
    await _demander_validation(ctx, premiere_fois=premiere_fois)


async def soumettre(
    session: AsyncSession, id_publications: int, utilisateur: User
) -> PublicationCycleRead:
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if not ctx.est_auteur or DROIT_CREER not in ctx.droits:
        raise PermissionDeniedError("Seul l'auteur peut envoyer sa publication à la validation.")
    if ctx.statut not in (PUB_DRAFT, PUB_NEEDS_CORRECTION):
        raise ConflictError("Seul un brouillon ou une publication à corriger peut être soumis.")
    await _soumettre(ctx, premiere_fois=ctx.statut == PUB_DRAFT)
    await session.commit()
    return await lire(session, id_publications, utilisateur)


# ---------------------------------------------------------------------------
# Relecture : correction demandée, approbation
# ---------------------------------------------------------------------------


async def demander_correction(
    session: AsyncSession, id_publications: int, utilisateur: User, commentaire: str
) -> PublicationCycleRead:
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if DROIT_RELIRE not in ctx.droits:
        raise PermissionDeniedError(f"Demander une correction demande le droit « {DROIT_RELIRE} ».")
    if ctx.statut != PUB_PENDING_REVIEW:
        raise ConflictError("Cette publication n'est pas en attente de validation.")
    _ecrire_publication(
        ctx, EV_PUB_CORRECTION_REQUESTED, PUB_NEEDS_CORRECTION, commentaire=commentaire
    )
    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=utilisateur.id_users,
        entity_type=ENTITE_NOTIFICATION,
        entity_id=ctx.pub.id_publications,
    )
    await _notifier(
        ctx,
        ctx.pub.id_users_created_by,
        TYPE_CORRECTION_SUGGESTED,
        f"Correction suggérée — « {ctx.pub.title} »",
        f"{utilisateur.nom_affiche} : « {commentaire} »",
        action="Voir et corriger",
        requiert_action=True,
    )
    await session.commit()
    return await lire(session, id_publications, utilisateur)


async def refuser(
    session: AsyncSession, id_publications: int, utilisateur: User, motif: str
) -> PublicationCycleRead:
    """Refuse une publication en relecture : définitif, ses comptes sont annulés (D21).

    Pour la retravailler, on demande une correction ; après un refus, l'auteur en crée une autre.
    """
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if ctx.statut != PUB_PENDING_REVIEW:
        raise ConflictError("Cette publication n'est pas en attente de validation.")
    if not ctx.peut_approuver:
        raise PermissionDeniedError(
            f"Refuser demande le droit « {DROIT_RELIRE} », et de ne pas être l'auteur sauf droit "
            "de valider les siennes."
        )
    for cible in ctx.cibles_en_vie:
        _ecrire_cible(ctx, cible, EV_CIB_CANCELLED, CIB_CANCELLED, commentaire=motif)
    _ecrire_publication(ctx, EV_PUB_REJECTED, PUB_REJECTED, commentaire=motif)
    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=utilisateur.id_users,
        entity_type=ENTITE_NOTIFICATION,
        entity_id=ctx.pub.id_publications,
    )
    if ctx.pub.id_users_created_by != utilisateur.id_users:
        await _notifier(
            ctx,
            ctx.pub.id_users_created_by,
            TYPE_PUBLICATION_REJECTED,
            f"Publication refusée — « {ctx.pub.title} »",
            f"{utilisateur.nom_affiche} : « {motif} »",
            action="Voir la publication",
        )
    await session.commit()
    return await lire(session, id_publications, utilisateur)


async def _version(session: AsyncSession, id_publications: int) -> int:
    """Version d'une publication : le plus grand identifiant du journal de ses cibles."""
    return int(
        (
            await session.execute(
                select(
                    func.coalesce(
                        func.max(PublicationTargetHistory.id_history_publication_targets), 0
                    )
                )
                .join(
                    PublicationTarget,
                    PublicationTarget.id_publication_targets
                    == PublicationTargetHistory.id_publication_targets,
                )
                .where(PublicationTarget.id_publications == id_publications)
            )
        ).scalar_one()
    )


async def approuver(
    session: AsyncSession, id_publications: int, utilisateur: User, data: ApprobationInput
) -> PublicationCycleRead:
    """Approuve une publication en relecture ; programme ses cibles si leur date est à venir.

    La publication est verrouillée, puis la version lue par le relecteur est comparée à la
    dernière : si l'auteur a modifié quelque chose entre-temps, c'est un 409.
    """
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if ctx.statut != PUB_PENDING_REVIEW:
        raise ConflictError("Cette publication n'est pas en attente de validation.")
    if DROIT_RELIRE not in ctx.droits:
        raise PermissionDeniedError(f"Approuver demande le droit « {DROIT_RELIRE} ».")
    if not ctx.peut_approuver:
        raise PermissionDeniedError(
            "Vous ne pouvez pas approuver votre propre publication sans le droit "
            f"« {DROIT_VALIDER_LES_SIENNES} »."
        )
    if data.version != await _version(session, id_publications):
        raise ConflictError(
            "Version périmée : la publication a été modifiée depuis votre lecture. Actualisez."
        )

    _ecrire_publication(ctx, EV_PUB_APPROVED, PUB_APPROVED, commentaire=data.comment)
    maintenant = datetime.now(UTC)
    vivantes = ctx.cibles_en_vie
    if vivantes and all(
        c.current_scheduled_at_denormalized is not None
        and _en_utc(c.current_scheduled_at_denormalized) > maintenant
        for c in vivantes
    ):
        _programmer_cibles(ctx, vivantes)
        _ecrire_publication(ctx, EV_PUB_SCHEDULED, PUB_SCHEDULED)
    await notification_service.marquer_lues_par_entite(
        session,
        id_users_recipient=utilisateur.id_users,
        entity_type=ENTITE_NOTIFICATION,
        entity_id=ctx.pub.id_publications,
    )
    if ctx.pub.id_users_created_by != utilisateur.id_users:
        programmee = ctx.statut == PUB_SCHEDULED
        suite = " : elle est programmée." if programmee else " : il reste à la programmer."
        if programmee and not get_settings().PUBLICATION_SENDING_ENABLED:
            # Jamais laisser croire qu'elle partira : l'envoi est coupé sur ce serveur.
            suite += " L'envoi vers les réseaux n'est pas activé : elle ne partira pas toute seule."
        await _notifier(
            ctx,
            ctx.pub.id_users_created_by,
            TYPE_PUBLICATION_APPROVED,
            f"Publication approuvée — « {ctx.pub.title} »",
            f"{utilisateur.nom_affiche} a approuvé votre publication{suite}",
        )
    await session.commit()
    return await lire(session, id_publications, utilisateur)


def _programmer_cibles(ctx: _Contexte, cibles: list[PublicationTarget]) -> None:
    for cible in cibles:
        if ctx.statut_cible(cible) == CIB_AWAITING:
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_SCHEDULED,
                CIB_SCHEDULED,
                scheduled_at=cible.current_scheduled_at_denormalized,
            )


async def programmer(
    session: AsyncSession, id_publications: int, utilisateur: User, data: ProgrammationInput
) -> PublicationCycleRead:
    """Programme à la main une publication approuvée dont la date était passée à l'approbation."""
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if DROIT_RELIRE not in ctx.droits:
        raise PermissionDeniedError(f"Programmer demande le droit « {DROIT_RELIRE} ».")
    if ctx.statut != PUB_APPROVED:
        raise ConflictError("Seule une publication approuvée, pas encore programmée, se programme.")
    vivantes = ctx.cibles_en_vie
    for cible in vivantes:
        if data.scheduled_at is not None:
            cible.current_scheduled_at_denormalized = data.scheduled_at
        if cible.current_scheduled_at_denormalized is None:
            raise ApiError(
                "validation_error",
                "Choisissez la date de publication.",
                status_code=422,
            )
        _exiger_future(cible.current_scheduled_at_denormalized)
    _programmer_cibles(ctx, vivantes)
    _ecrire_publication(ctx, EV_PUB_SCHEDULED, PUB_SCHEDULED)
    await session.commit()
    return await lire(session, id_publications, utilisateur)


# ---------------------------------------------------------------------------
# Légende et date d'une cible, selon l'étape
# ---------------------------------------------------------------------------


def _unscheduled(ctx: _Contexte) -> None:
    """Un contenu changé après l'approbation : les cibles programmées sortent de la file."""
    for cible in ctx.cibles_en_vie:
        if ctx.statut_cible(cible) == CIB_SCHEDULED:
            _ecrire_cible(ctx, cible, EV_CIB_UNSCHEDULED, CIB_AWAITING)


async def modifier_cible(
    session: AsyncSession,
    id_publications: int,
    id_publication_targets: int,
    data: CibleUpdate,
    utilisateur: User,
) -> PublicationCycleRead:
    """Change la légende et/ou la date d'un compte visé, selon l'étape de la publication.

    | Étape | Légende | Date |
    |---|---|---|
    | brouillon, à corriger | l'auteur (journal à la soumission) | l'auteur (idem) |
    | en relecture | l'auteur | l'auteur |
    | approuvée, programmée | qui peut approuver, ou l'auteur (relecture) | droit de publier |
    | cible en échec | qui peut approuver | par la relance |
    | cible publiée | droit de publier (correction faite sur le réseau) | — |
    | en cours d'envoi | verrouillé | verrouillé |
    """
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    cible = _cible_de(ctx, id_publication_targets)
    statut_cible = ctx.statut_cible(cible)
    champs = data.model_fields_set
    change_legende = "description" in champs and (data.description or None) != (
        cible.description_publication_targets
    )
    change_date = "scheduled_at" in champs and data.scheduled_at != (
        cible.current_scheduled_at_denormalized
    )
    if not change_legende and not change_date:
        return await lire(session, id_publications, utilisateur)

    if statut_cible in CIBLES_EN_VIE_EXCLUES:
        raise ConflictError("Ce compte n'est plus visé par la publication.")
    if statut_cible == CIB_PUBLISHING or ctx.statut == PUB_PUBLISHING:
        raise ConflictError("L'envoi est en cours : la publication est verrouillée.")

    plateforme_compte = await _plateforme_et_compte(session, cible)
    if change_legende:
        _verifier_legende(data.description, plateforme_compte[1], plateforme_compte[0])
    if change_date:
        if data.scheduled_at is None:
            raise ApiError(
                "validation_error",
                "La date de publication ne s'efface pas : choisissez-en une autre.",
                status_code=422,
            )
        _exiger_future(data.scheduled_at)

    nouvelle_legende = data.description or None
    statut = ctx.statut
    auteur_avec_droit = ctx.est_auteur and DROIT_CREER in ctx.droits

    # ---- brouillon et publication à corriger : rien n'est journalisé avant la soumission ----
    if statut in (PUB_DRAFT, PUB_NEEDS_CORRECTION):
        if not auteur_avec_droit:
            raise PermissionDeniedError("Seul l'auteur peut modifier cette publication.")
        if change_legende:
            cible.description_publication_targets = nouvelle_legende
        if change_date:
            cible.current_scheduled_at_denormalized = data.scheduled_at

    # ---- en relecture : l'auteur, avec journal immédiat ----
    elif statut == PUB_PENDING_REVIEW:
        if not auteur_avec_droit:
            raise PermissionDeniedError("Seul l'auteur peut modifier une publication en relecture.")
        _appliquer(ctx, cible, data, change_legende, change_date, statut_cible)

    # ---- approuvée ou programmée ----
    elif statut in (PUB_APPROVED, PUB_SCHEDULED):
        if change_date and DROIT_RELIRE not in ctx.droits:
            raise PermissionDeniedError(f"Reprogrammer demande le droit « {DROIT_RELIRE} ».")
        renvoi_en_relecture = False
        if change_legende:
            if not (ctx.peut_approuver or auteur_avec_droit):
                raise PermissionDeniedError("Modifier la légende demande de pouvoir la valider.")
            # Un auteur sans le droit de relire : la publication repart en relecture.
            renvoi_en_relecture = not ctx.peut_approuver
        _appliquer(ctx, cible, data, change_legende, change_date, statut_cible)
        if renvoi_en_relecture:
            _ecrire_publication(ctx, EV_PUB_CONTENT_MODIFIED, PUB_PENDING_REVIEW)
            _unscheduled(ctx)

    # ---- publiée, partiellement publiée, en échec ----
    elif statut in (PUB_PUBLISHED, PUB_PARTIALLY_PUBLISHED, PUB_FAILED):
        if change_date:
            raise ConflictError("La date d'un compte déjà parti ne se change pas : relancez-le.")
        if statut_cible == CIB_PUBLISHED:
            if DROIT_RELIRE not in ctx.droits:
                raise PermissionDeniedError(
                    f"Corriger une légende sur le réseau demande le droit « {DROIT_RELIRE} »."
                )
            cible.description_publication_targets = nouvelle_legende
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_DESCRIPTION_EDITED_ON_PLATFORM,
                CIB_PUBLISHED,
                description=nouvelle_legende or "",
            )
        elif statut_cible == CIB_FAILED:
            if not ctx.peut_approuver:
                raise PermissionDeniedError("Modifier la légende demande de pouvoir la valider.")
            cible.description_publication_targets = nouvelle_legende
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_DESCRIPTION_EDITED,
                CIB_FAILED,
                description=nouvelle_legende or "",
            )
        else:
            raise ConflictError("Cette cible ne se modifie plus.")
    else:
        raise ConflictError("Cette publication ne se modifie plus.")

    await session.commit()
    return await lire(session, id_publications, utilisateur)


def _appliquer(
    ctx: _Contexte,
    cible: PublicationTarget,
    data: CibleUpdate,
    change_legende: bool,
    change_date: bool,
    statut_cible: str,
) -> None:
    """Écrit la nouvelle légende et/ou la nouvelle date, avec leur ligne de journal."""
    if change_legende:
        cible.description_publication_targets = data.description or None
        _ecrire_cible(
            ctx,
            cible,
            EV_CIB_DESCRIPTION_EDITED,
            statut_cible,
            description=data.description or "",
        )
    if change_date:
        cible.current_scheduled_at_denormalized = data.scheduled_at
        _ecrire_cible(ctx, cible, EV_CIB_RESCHEDULED, statut_cible, scheduled_at=data.scheduled_at)


async def _plateforme_et_compte(
    session: AsyncSession, cible: PublicationTarget
) -> tuple[SocialAccount, SocialPlatform]:
    ligne = (
        await session.execute(
            select(SocialAccount, SocialPlatform)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(SocialAccount.id_social_accounts == cible.id_social_accounts)
        )
    ).one()
    return ligne[0], ligne[1]


# ---------------------------------------------------------------------------
# Annulation avant envoi, relance
# ---------------------------------------------------------------------------


def _peut_annuler(ctx: _Contexte) -> bool:
    if DROIT_RELIRE in ctx.droits:
        return True
    return ctx.est_auteur and ctx.statut in PUBLICATIONS_DE_L_AUTEUR


async def annuler(
    session: AsyncSession, id_publications: int, utilisateur: User, commentaire: str | None
) -> PublicationCycleRead:
    """Abandonne ce qui n'est pas encore parti. Définitif : pour renvoyer, on recrée."""
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if ctx.statut == PUB_CANCELLED:
        raise ConflictError("Cette publication est déjà annulée.")
    if ctx.statut not in PUBLICATIONS_ANNULABLES:
        raise ConflictError(
            "Cette publication est déjà partie ou en cours d'envoi : elle ne s'annule plus."
        )
    if not _peut_annuler(ctx):
        raise PermissionDeniedError(
            f"Annuler demande le droit « {DROIT_RELIRE} » ou d'être l'auteur."
        )
    for cible in ctx.cibles_en_vie:
        if ctx.statut_cible(cible) in CIBLES_ANNULABLES:
            _ecrire_cible(ctx, cible, EV_CIB_CANCELLED, "cancelled", commentaire=commentaire)
    _ecrire_publication(ctx, EV_PUB_CANCELLED, PUB_CANCELLED, commentaire=commentaire)
    if not ctx.est_auteur:
        await _notifier(
            ctx,
            ctx.pub.id_users_created_by,
            TYPE_TEAM_ACTIVITY,
            f"Publication annulée — « {ctx.pub.title} »",
            f"{utilisateur.nom_affiche} a annulé cette publication avant son envoi."
            + (f" Motif : « {commentaire} »" if commentaire else ""),
        )
    await session.commit()
    return await lire(session, id_publications, utilisateur)


async def annuler_cible(
    session: AsyncSession,
    id_publications: int,
    id_publication_targets: int,
    utilisateur: User,
    commentaire: str | None,
) -> PublicationCycleRead:
    """Annule un seul compte. Quand tous le sont, la publication l'est d'elle-même."""
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    cible = _cible_de(ctx, id_publication_targets)
    if ctx.statut_cible(cible) not in CIBLES_ANNULABLES:
        raise ConflictError(
            "Seul un compte pas encore parti s'annule : un échec reste visible, un envoi en cours "
            "ne s'arrête plus."
        )
    if not _peut_annuler(ctx):
        raise PermissionDeniedError(
            f"Annuler demande le droit « {DROIT_RELIRE} » ou d'être l'auteur."
        )
    _ecrire_cible(ctx, cible, EV_CIB_CANCELLED, "cancelled", commentaire=commentaire)
    if not ctx.cibles_en_vie:
        _ecrire_publication(ctx, EV_PUB_CANCELLED, PUB_CANCELLED, commentaire=commentaire)
    elif ctx.statut == PUB_SCHEDULED:
        recalculer_statut(ctx, personne=True)
    await session.commit()
    return await lire(session, id_publications, utilisateur)


async def relancer_cible(
    session: AsyncSession,
    id_publications: int,
    id_publication_targets: int,
    utilisateur: User,
    data: RelanceInput,
) -> PublicationCycleRead:
    """Relance un compte en échec : il repasse en `scheduled`, la publication en `publishing`."""
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    cible = _cible_de(ctx, id_publication_targets)
    if DROIT_RELIRE not in ctx.droits:
        raise PermissionDeniedError(f"Relancer demande le droit « {DROIT_RELIRE} ».")
    if ctx.statut_cible(cible) != CIB_FAILED:
        raise ConflictError("Seul un compte en échec peut être relancé.")
    quand = data.scheduled_at or datetime.now(UTC)
    if data.scheduled_at is not None:
        _exiger_future(data.scheduled_at)
    cible.current_scheduled_at_denormalized = quand
    _ecrire_cible(ctx, cible, EV_CIB_RETRIED, CIB_SCHEDULED, scheduled_at=quand)
    _ecrire_publication(ctx, EV_PUB_RETRIED, PUB_PUBLISHING)
    await session.commit()
    return await lire(session, id_publications, utilisateur)


async def commenter(
    session: AsyncSession, id_publications: int, utilisateur: User, commentaire: str
) -> PublicationCycleRead:
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=True)
    if DROIT_LIRE not in ctx.droits:
        raise PermissionDeniedError(f"Commenter demande le droit « {DROIT_LIRE} ».")
    _ecrire_publication(ctx, EV_PUB_COMMENT, ctx.statut, commentaire=commentaire)
    await session.commit()
    return await lire(session, id_publications, utilisateur)


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


def actions_permises(ctx: _Contexte) -> list[str]:
    """Ce que cet utilisateur peut faire de cette publication, dans son état actuel."""
    statut = ctx.statut
    droits = ctx.droits
    auteur = ctx.est_auteur and DROIT_CREER in droits
    actions: list[str] = []
    if DROIT_LIRE in droits:
        actions.append("comment")
    if auteur and statut in (PUB_DRAFT, PUB_NEEDS_CORRECTION):
        actions += ["edit", "submit"]
    if auteur and statut in (PUB_PENDING_REVIEW, PUB_APPROVED, PUB_SCHEDULED):
        actions.append("edit_targets")
    if statut == PUB_PENDING_REVIEW:
        if DROIT_RELIRE in droits:
            actions.append("request_changes")
        if ctx.peut_approuver:
            actions += ["approve", "reject"]
    if (
        statut in (PUB_APPROVED, PUB_SCHEDULED)
        and ctx.peut_approuver
        and "edit_targets" not in actions
    ):
        actions.append("edit_targets")
    if statut == PUB_APPROVED and DROIT_RELIRE in droits:
        actions.append("schedule")
    if statut in (PUB_APPROVED, PUB_SCHEDULED) and DROIT_RELIRE in droits:
        actions.append("reschedule")
    if statut in (PUB_PARTIALLY_PUBLISHED, PUB_FAILED) and DROIT_RELIRE in droits:
        actions.append("retry")
    if statut in PUBLICATIONS_ANNULABLES and _peut_annuler(ctx):
        actions.append("cancel")
    return actions


def _evenement_pub(
    ctx: _Contexte, ligne: PublicationHistory, auteurs: dict[int, User]
) -> EvenementRead:
    refs = ctx.refs
    return EvenementRead(
        id=ligne.id_history_publications,
        event_code=refs.evenement_pub_code[ligne.id_publication_event_types],
        event_label=refs.evenement_pub_label[ligne.id_publication_event_types],
        status_code=refs.statut_pub_code[ligne.id_publication_statuses],
        status_label=refs.statut_pub_label[ligne.id_publication_statuses],
        created_at=ligne.created_at,
        author=_auteur(auteurs.get(ligne.id_users_changed_by or 0)),
        comment=ligne.commentaires_users,
    )


def _auteur(utilisateur: User | None) -> AuteurRead | None:
    if utilisateur is None:
        return None
    return AuteurRead(id_users=utilisateur.id_users, name=utilisateur.nom_affiche)


async def _detail(session: AsyncSession, ctx: _Contexte) -> PublicationCycleRead:
    refs = ctx.refs
    pub = ctx.pub
    historique = list(
        (
            await session.execute(
                select(PublicationHistory)
                .where(PublicationHistory.id_publications == pub.id_publications)
                .order_by(PublicationHistory.id_history_publications)
            )
        )
        .scalars()
        .all()
    )
    ids_cibles = [c.id_publication_targets for c in ctx.cibles]
    historique_cibles = list(
        (
            await session.execute(
                select(PublicationTargetHistory)
                .where(PublicationTargetHistory.id_publication_targets.in_(ids_cibles))
                .order_by(PublicationTargetHistory.id_history_publication_targets)
            )
        )
        .scalars()
        .all()
    )
    ids_users = {pub.id_users_created_by}
    ids_users |= {h.id_users_changed_by for h in historique if h.id_users_changed_by}
    ids_users |= {h.id_users_changed_by for h in historique_cibles if h.id_users_changed_by}
    auteurs = {
        u.id_users: u
        for u in (await session.execute(select(User).where(User.id_users.in_(ids_users))))
        .scalars()
        .all()
    }

    comptes = {
        compte.id_social_accounts: (compte, plateforme)
        for compte, plateforme in (
            await session.execute(
                select(SocialAccount, SocialPlatform)
                .join(
                    SocialPlatform,
                    SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
                )
                .where(
                    SocialAccount.id_social_accounts.in_([c.id_social_accounts for c in ctx.cibles])
                )
            )
        ).all()
    }
    cibles_lues: list[CibleRead] = []
    for cible in ctx.cibles:
        compte, plateforme = comptes[cible.id_social_accounts]
        evenements = [
            EvenementRead(
                id=h.id_history_publication_targets,
                event_code=refs.evenement_cib_code[h.id_delivery_event_types],
                event_label=refs.evenement_cib_label[h.id_delivery_event_types],
                status_code=refs.statut_cib_code[h.id_delivery_statuses],
                status_label=refs.statut_cib_label[h.id_delivery_statuses],
                created_at=h.created_at,
                author=_auteur(auteurs.get(h.id_users_changed_by or 0)),
                comment=h.commentaires_users,
                new_scheduled_at=h.new_scheduled_at,
                new_description=h.new_description_publication_targets,
                error=h.error_message_json,
            )
            for h in historique_cibles
            if h.id_publication_targets == cible.id_publication_targets
        ]
        cibles_lues.append(
            CibleRead(
                id_publication_targets=cible.id_publication_targets,
                id_social_accounts=cible.id_social_accounts,
                account_name=compte.account_display_name,
                platform_code=plateforme.code,
                platform_label=plateforme.label,
                status_code=ctx.statut_cible(cible),
                status_label=refs.statut_cib_label[cible.id_delivery_statuses],
                description=cible.description_publication_targets,
                scheduled_at=cible.current_scheduled_at_denormalized,
                id_generation_proposals=cible.id_generation_proposals,
                id_social_posts=cible.id_social_posts,
                events=evenements,
            )
        )
    medias = [
        MediaRead(
            id_media=media.id_media,
            name=media.display_name,
            kind=_nature(media),
            position=ligne.carousel_position,
            storage_key=media.storage_key,
        )
        for ligne, media in (
            await session.execute(
                select(PublicationMedia, Media)
                .join(Media, Media.id_media == PublicationMedia.id_media)
                .where(PublicationMedia.id_publications == pub.id_publications)
                .order_by(PublicationMedia.carousel_position)
            )
        ).all()
    ]
    vivantes = ctx.cibles_en_vie
    dates = [
        c.current_scheduled_at_denormalized
        for c in vivantes
        if c.current_scheduled_at_denormalized is not None
    ]
    format_ = await _format_de(session, pub.id_formats)
    return PublicationCycleRead(
        id_publications=pub.id_publications,
        title=pub.title,
        format_code=format_.code,
        status_code=ctx.statut,
        status_label=refs.statut_pub_label[pub.id_publication_statuses],
        author=_auteur(auteurs[pub.id_users_created_by]) or AuteurRead(id_users=0, name=""),
        platform_codes=[
            plateforme.code for _, plateforme in (comptes[c.id_social_accounts] for c in vivantes)
        ],
        first_scheduled_at=min(dates) if dates else None,
        created_at=pub.created_at,
        updated_at=pub.updated_at,
        version=await _version(session, pub.id_publications),
        targets=cibles_lues,
        media=medias,
        events=[_evenement_pub(ctx, h, auteurs) for h in historique],
        allowed_actions=actions_permises(ctx),
        sending_enabled=get_settings().PUBLICATION_SENDING_ENABLED,
    )


async def comptes_par_reseau(session: AsyncSession, codes: list[str]) -> dict[str, list[int]]:
    """Les comptes raccordés de chaque réseau (un compte débranché n'est pas proposé)."""
    lignes = (
        await session.execute(
            select(SocialPlatform.code, SocialAccount.id_social_accounts)
            .join(
                SocialAccount,
                SocialAccount.id_social_platforms == SocialPlatform.id_social_platforms,
            )
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(
                SocialPlatform.code.in_(codes),
                SocialAccount.deleted_at.is_(None),
                SocialAccountStatus.code != STATUT_DEBRANCHE,
            )
            .order_by(SocialAccount.id_social_accounts)
        )
    ).all()
    resultat: dict[str, list[int]] = {code: [] for code in codes}
    for code, identifiant in lignes:
        resultat[code].append(identifiant)
    return resultat


async def lire(
    session: AsyncSession, id_publications: int, utilisateur: User
) -> PublicationCycleRead:
    ctx = await _charger(session, id_publications, utilisateur, verrouiller=False)
    if DROIT_LIRE not in ctx.droits and not ctx.est_auteur:
        raise PermissionDeniedError(f"Lire une publication demande le droit « {DROIT_LIRE} ».")
    return await _detail(session, ctx)


async def lister(
    session: AsyncSession,
    utilisateur: User,
    params: PageParams,
    *,
    statut: str | None = None,
    miennes: bool = False,
) -> Page[PublicationCycleSummaryRead]:
    """Les publications, les plus récentes d'abord. Sans droit de lire : les siennes seulement."""
    droits = await _droits(session, utilisateur)
    requete = select(PublicationRecord)
    if DROIT_LIRE not in droits or miennes:
        requete = requete.where(PublicationRecord.id_users_created_by == utilisateur.id_users)
    if statut:
        requete = requete.join(
            PublicationStatus,
            PublicationStatus.id_publication_statuses == PublicationRecord.id_publication_statuses,
        ).where(PublicationStatus.code == statut)
    total = int(
        (await session.execute(select(func.count()).select_from(requete.subquery()))).scalar_one()
    )
    publications = list(
        (
            await session.execute(
                requete.order_by(PublicationRecord.id_publications.desc())
                .offset(params.offset)
                .limit(params.size)
            )
        )
        .scalars()
        .all()
    )
    refs = await _Referentiels.charger(session)
    ids = [p.id_publications for p in publications]
    cibles = (
        await session.execute(
            select(PublicationTarget, SocialPlatform.code)
            .join(
                SocialAccount,
                SocialAccount.id_social_accounts == PublicationTarget.id_social_accounts,
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(PublicationTarget.id_publications.in_(ids))
            .order_by(PublicationTarget.id_publication_targets)
        )
    ).all()
    par_publication: dict[int, list[tuple[PublicationTarget, str]]] = {}
    for cible, code in cibles:
        if refs.statut_cib_code[cible.id_delivery_statuses] not in CIBLES_EN_VIE_EXCLUES:
            par_publication.setdefault(cible.id_publications, []).append((cible, code))
    auteurs = {
        u.id_users: u
        for u in (
            await session.execute(
                select(User).where(User.id_users.in_({p.id_users_created_by for p in publications}))
            )
        )
        .scalars()
        .all()
    }
    formats = {
        f.id_formats: f.code
        for f in (
            await session.execute(
                select(Format).where(Format.id_formats.in_({p.id_formats for p in publications}))
            )
        )
        .scalars()
        .all()
    }
    items: list[PublicationCycleSummaryRead] = []
    for pub in publications:
        vivantes = par_publication.get(pub.id_publications, [])
        dates = [
            c.current_scheduled_at_denormalized
            for c, _ in vivantes
            if c.current_scheduled_at_denormalized is not None
        ]
        items.append(
            PublicationCycleSummaryRead(
                id_publications=pub.id_publications,
                title=pub.title,
                format_code=formats[pub.id_formats],
                status_code=refs.statut_pub_code[pub.id_publication_statuses],
                status_label=refs.statut_pub_label[pub.id_publication_statuses],
                author=_auteur(auteurs[pub.id_users_created_by]) or AuteurRead(id_users=0, name=""),
                platform_codes=[code for _, code in vivantes],
                first_scheduled_at=min(dates) if dates else None,
                created_at=pub.created_at,
                updated_at=pub.updated_at,
            )
        )
    return Page.build(items, total, params)
