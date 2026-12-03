"""État d'un compte après une panne ou un retour à la normale, et alerte de l'équipe (RES-3).

Tout changement d'état passe par ici, que le constat vienne d'une vérification, d'une collecte
ou d'un envoi : la règle « quand telle panne survient, fais ceci » est lue dans
`social_account_error_causes`, et l'équipe est prévenue quand un compte cesse de fonctionner.
Une alerte technique arrive à tout le monde (décision D18).

Aucune de ces fonctions ne valide la transaction.
"""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.modules.notifications import service as notification_service
from app.modules.notifications.constants import SOURCE_PLATFORM, TYPE_ACCOUNT_ALERT
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.constants import (
    STATUT_A_RECONNECTER,
    STATUT_ACTIF,
    STATUT_AUTORISATION_INCOMPLETE,
    STATUT_DEBRANCHE,
)
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountErrorCause,
    SocialAccountStatus,
)
from app.modules.users.models import User

ENTITE_COMPTE = "social_account"

# États qui demandent qu'une personne agisse, et le début du titre de l'alerte.
_ALERTES = {
    STATUT_A_RECONNECTER: "Compte à reconnecter",
    STATUT_AUTORISATION_INCOMPLETE: "Autorisation incomplète",
}
# Codes des connecteurs qui ne sont pas des codes de notre table.
_EQUIVALENTS = {"token_revoked": "authorization_removed"}


async def statut_par_code(session: AsyncSession, code: str) -> SocialAccountStatus:
    statut = (
        await session.execute(select(SocialAccountStatus).where(SocialAccountStatus.code == code))
    ).scalar_one_or_none()
    if statut is None:
        raise ApiError("unknown_status", f"État de compte introuvable : {code}.", 500)
    return statut


async def cause_par_code(session: AsyncSession, code: str) -> SocialAccountErrorCause | None:
    """La cause de notre vocabulaire ; « unknown » pour un code que la table ne connaît pas."""
    for candidat in (code, _EQUIVALENTS.get(code, "unknown"), "unknown"):
        cause = (
            await session.execute(
                select(SocialAccountErrorCause).where(SocialAccountErrorCause.code == candidat)
            )
        ).scalar_one_or_none()
        if cause is not None:
            return cause
    return None


async def _code_statut(session: AsyncSession, id_statut: int) -> str:
    statut = await session.get(SocialAccountStatus, id_statut)
    return statut.code if statut is not None else ""


async def appliquer_cause(
    session: AsyncSession,
    compte: SocialAccount,
    cause: SocialAccountErrorCause | None,
    message_brut: str | None,
    par: User | None,
) -> None:
    """Inscrit la panne sur la fiche si la cause le demande, et prévient si l'état change.

    Sans effet sur un compte débranché : quelqu'un l'a retiré, il n'y a rien à réparer.
    """
    if cause is None or not cause.writes_on_account:
        return
    avant = compte.id_social_account_statuses_current
    if await _code_statut(session, avant) == STATUT_DEBRANCHE:
        return
    compte.id_social_account_error_causes_current = cause.id_social_account_error_causes
    compte.current_error_message = message_brut
    if cause.id_social_account_statuses_target is not None:
        compte.id_social_account_statuses_current = cause.id_social_account_statuses_target
    compte.id_users_changed_by = par.id_users if par else None
    await session.flush()

    if compte.id_social_account_statuses_current != avant:
        code = await _code_statut(session, compte.id_social_account_statuses_current)
        if code in _ALERTES:
            await _prevenir_l_equipe(session, compte, cause, _ALERTES[code])


async def remettre_en_service(
    session: AsyncSession, compte: SocialAccount, par: User | None
) -> None:
    """Le compte fonctionne : état actif, panne effacée, alertes soldées pour tout le monde."""
    actif = await statut_par_code(session, STATUT_ACTIF)
    compte.id_social_account_statuses_current = actif.id_social_account_statuses
    compte.id_social_account_error_causes_current = None
    compte.current_error_message = None
    compte.id_users_changed_by = par.id_users if par else None
    await session.flush()
    await solder_les_alertes(session, compte.id_social_accounts)


async def solder_les_alertes(session: AsyncSession, id_social_accounts: int) -> None:
    """Marque lues, chez chacun, les alertes de ce compte : il n'y a plus rien à faire."""
    await notification_service.marquer_lues_pour_tous(
        session,
        notification_type=TYPE_ACCOUNT_ALERT,
        entity_type=ENTITE_COMPTE,
        entity_id=id_social_accounts,
    )


async def _prevenir_l_equipe(
    session: AsyncSession,
    compte: SocialAccount,
    cause: SocialAccountErrorCause,
    debut_du_titre: str,
) -> None:
    plateforme = await session.get(SocialPlatform, compte.id_social_platforms)
    texte = cause.recommended_action
    if compte.credential_mode == "inherited" and compte.id_social_accounts_parent:
        parent = await session.get(SocialAccount, compte.id_social_accounts_parent)
        if parent is not None:
            texte += (
                f" Ce compte emprunte les clés de « {parent.account_display_name} » : "
                "c'est ce compte-là qu'il faut reconnecter."
            )
    # Une alerte encore non lue sur ce compte est dépassée par celle-ci.
    await solder_les_alertes(session, compte.id_social_accounts)
    destinataires = (
        await session.execute(
            select(User.id_users).where(User.deleted_at.is_(None), User.is_active.is_(True))
        )
    ).scalars()
    nom = compte.account_display_name
    reseau = plateforme.label if plateforme else "réseau social"
    for destinataire in destinataires.all():
        await notification_service.creer(
            session,
            id_users_recipient=destinataire,
            notification_type=TYPE_ACCOUNT_ALERT,
            source_scope=SOURCE_PLATFORM,
            platform_code=plateforme.code if plateforme else None,
            title=f"{debut_du_titre} — {nom} ({reseau})"[:200],
            body=texte,
            requires_action=True,
            action_label="Voir le compte",
            action_url=f"/reseaux/{compte.id_social_accounts}",
            entity_type=ENTITE_COMPTE,
            entity_id=compte.id_social_accounts,
        )
