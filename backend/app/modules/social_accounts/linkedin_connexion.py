"""Raccordement d'une Page LinkedIn par OAuth, et renouvellement des jetons.

Le raccordement se fait en trois temps : l'adresse d'autorisation, puis les Pages que la
personne administre, puis le choix. Entre les deux derniers, les clés ne sont ni écrites en
base ni montrées au navigateur : elles voyagent dans un billet chiffré par le serveur.
"""

import asyncio
import contextlib
import json
import logging
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import decrypt_token, encrypt_token
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts import annonces, etats, service
from app.modules.social_accounts import linkedin_api as api
from app.modules.social_accounts.constants import STATUT_ACTIF, STATUT_DEBRANCHE
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountErrorCause,
    SocialAccountStatus,
    SocialAccountToken,
)
from app.modules.social_accounts.schemas import (
    LinkedinPageRead,
    LinkedinPagesRead,
    SocialAccountCreate,
    SocialAccountRead,
    SocialAccountReconnect,
)
from app.modules.users.models import User

logger = logging.getLogger(__name__)

PLATEFORME = "linkedin"
SORTE_DE_JETON = "oauth_member"
DUREE_ETAT = timedelta(minutes=10)
DUREE_BILLET = timedelta(minutes=15)
# On renouvelle avant l'échéance, pour absorber un serveur arrêté quelques jours.
MARGE_RENOUVELLEMENT = timedelta(days=7)
# Une clé toute neuve n'est pas renouvelée, même si sa durée est plus courte que la marge.
AGE_MINIMUM = timedelta(hours=12)


# --- raccordement ----------------------------------------------------------------


def _exiger_la_configuration() -> None:
    if not get_settings().linkedin_configure:
        raise ApiError(
            "linkedin_not_configured",
            "La connexion LinkedIn n'est pas configurée sur le serveur : renseignez "
            "LINKEDIN_CLIENT_ID et LINKEDIN_CLIENT_SECRET.",
            400,
        )


def _sceller(usage: str, par: User, duree: timedelta, contenu: dict[str, Any]) -> str:
    """Un billet chiffré et authentifié, lié à une personne et à une échéance."""
    return encrypt_token(
        json.dumps(
            {
                **contenu,
                "usage": usage,
                "id_users": par.id_users,
                "expire": (datetime.now(UTC) + duree).timestamp(),
            }
        )
    )


def _desceller(billet: str, usage: str, par: User) -> dict[str, Any]:
    refus = ApiError(
        "linkedin_authorization_expired",
        "Cette autorisation LinkedIn n'est plus valable. Recommencez la connexion.",
        400,
    )
    try:
        contenu = json.loads(decrypt_token(billet))
    except (ApiError, ValueError) as err:
        raise refus from err
    if (
        not isinstance(contenu, dict)
        or contenu.get("usage") != usage
        or contenu.get("id_users") != par.id_users
        or contenu.get("expire", 0) < datetime.now(UTC).timestamp()
    ):
        raise refus
    return contenu


def preparer_autorisation(par: User) -> str:
    """L'adresse LinkedIn à ouvrir. L'`state` signé protège contre un retour forgé."""
    _exiger_la_configuration()
    etat = _sceller("state", par, DUREE_ETAT, {"alea": secrets.token_urlsafe(8)})
    return api.url_autorisation(etat)


async def _plateforme(session: AsyncSession) -> SocialPlatform:
    return (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == PLATEFORME))
    ).scalar_one()


async def _comptes_par_page(session: AsyncSession) -> dict[str, SocialAccount]:
    """Numéro de Page → compte LinkedIn déjà raccordé (ou débranché)."""
    comptes = (
        await session.execute(
            select(SocialAccount)
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .where(SocialPlatform.code == PLATEFORME, SocialAccount.deleted_at.is_(None))
        )
    ).scalars()
    return {api.numero_organisation(c.account_external_id): c for c in comptes}


async def lister_pages(session: AsyncSession, code: str, etat: str, par: User) -> LinkedinPagesRead:
    """Échange le code contre les clés et liste les Pages que la personne administre."""
    _exiger_la_configuration()
    _desceller(etat, "state", par)
    plateforme = await _plateforme(session)

    try:
        async with api.nouveau_client() as client:
            cles = await api.echanger_code(client, code)
            roles = await api.roles_sur_les_pages(client, plateforme, cles.access_token)
            numeros = sorted(n for n, r in roles.items() if api.ROLE_ADMINISTRATEUR in r)
            fiches: dict[str, dict[str, Any]] = {}
            for numero in numeros:
                try:
                    fiches[numero] = await api.fiche_page(
                        client, plateforme, numero, cles.access_token
                    )
                except api.LinkedinError:
                    fiches[numero] = {}  # le nom manque, la Page reste raccordable
    except api.LinkedinError as err:
        logger.warning("Connexion LinkedIn refusée : %s", err.brut)
        raise ApiError("linkedin_refused", err.message, 502) from err

    if not numeros:
        raise ApiError(
            "linkedin_no_page",
            "Ce compte LinkedIn n'est super administrateur d'aucune Page. Demandez ce rôle sur "
            "la Page, puis recommencez.",
            400,
        )

    deja = await _comptes_par_page(session)
    pages = [
        LinkedinPageRead(
            organization_id=numero,
            name=api.nom_de_page(fiches[numero], numero),
            vanity_name=fiches[numero].get("vanityName"),
            already_connected=numero in deja,
        )
        for numero in numeros
    ]
    billet = _sceller(
        "ticket",
        par,
        DUREE_BILLET,
        {
            "access_token": cles.access_token,
            "access_expires_at": _iso(cles.access_expires_at),
            "refresh_token": cles.refresh_token,
            "refresh_expires_at": _iso(cles.refresh_expires_at),
            "scopes": cles.scopes,
            "pages": {
                p.organization_id: {
                    "name": p.name,
                    "username": p.vanity_name,
                    "url": api.adresse_de_page(fiches[p.organization_id]),
                }
                for p in pages
            },
        },
    )
    return LinkedinPagesRead(ticket=billet, pages=pages)


def _iso(instant: datetime | None) -> str | None:
    return instant.isoformat() if instant else None


async def connecter_pages(
    session: AsyncSession, billet: str, numeros: list[str], par: User
) -> list[SocialAccountRead]:
    """Raccorde les Pages choisies ; une Page déjà connue reçoit les nouvelles clés."""
    contenu = _desceller(billet, "ticket", par)
    pages = contenu["pages"]
    inconnues = [n for n in numeros if n not in pages]
    if inconnues:
        raise ApiError(
            "linkedin_unknown_page", "Une Page choisie ne fait pas partie de l'autorisation.", 400
        )

    cles = {
        champ: contenu[champ]
        for champ in ("access_token", "access_expires_at", "refresh_token", "refresh_expires_at")
    }
    permissions = contenu["scopes"]
    resultats: list[SocialAccountRead] = []
    for numero in dict.fromkeys(numeros):
        existant = (await _comptes_par_page(session)).get(numero)
        if existant is None:
            page = pages[numero]
            compte = await service.creer_compte(
                session,
                SocialAccountCreate(
                    platform_code=PLATEFORME,
                    account_display_name=page["name"][:255],
                    account_username=(page["username"] or "")[:120] or None,
                    account_external_id=numero,
                    profile_url=page["url"],
                    token_kind=SORTE_DE_JETON,
                    **cles,
                ),
                par,
                permissions=permissions,
            )
        else:
            compte = await service.reconnecter_compte(
                session,
                existant.id_social_accounts,
                SocialAccountReconnect(token_kind=SORTE_DE_JETON, **cles),
                par,
                permissions=permissions,
            )
        resultats.append(compte)
    return resultats


# --- renouvellement --------------------------------------------------------------


@dataclass(frozen=True)
class _CleEchue:
    id_social_accounts: int
    id_social_account_tokens: int
    echue: bool


def _renouvelable(jeton: SocialAccountToken, maintenant: datetime) -> bool:
    return bool(jeton.refresh_token_encrypted) and (
        jeton.refresh_expires_at is None or jeton.refresh_expires_at > maintenant
    )


async def _cles_a_suivre(
    session: AsyncSession, maintenant: datetime
) -> list[tuple[SocialAccountToken, SocialAccount, str, str | None]]:
    """Clés LinkedIn proches de l'échéance : (clé, compte, état, cause de la panne en cours)."""
    lignes = (
        await session.execute(
            select(
                SocialAccountToken,
                SocialAccount,
                SocialAccountStatus.code,
                SocialAccountErrorCause.code,
            )
            .join(
                SocialAccount,
                SocialAccount.id_social_accounts == SocialAccountToken.id_social_accounts,
            )
            .join(
                SocialPlatform,
                SocialPlatform.id_social_platforms == SocialAccount.id_social_platforms,
            )
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .outerjoin(
                SocialAccountErrorCause,
                SocialAccountErrorCause.id_social_account_error_causes
                == SocialAccount.id_social_account_error_causes_current,
            )
            .where(
                SocialPlatform.code == PLATEFORME,
                SocialAccount.deleted_at.is_(None),
                SocialAccountStatus.code != STATUT_DEBRANCHE,
                SocialAccountToken.superseded_at.is_(None),
                SocialAccountToken.revoked_at.is_(None),
                SocialAccountToken.access_expires_at <= maintenant + MARGE_RENOUVELLEMENT,
            )
            .order_by(SocialAccount.id_social_accounts)
        )
    ).all()
    return [(ligne[0], ligne[1], ligne[2], ligne[3]) for ligne in lignes]


async def _signaler_expiration(
    session: AsyncSession, id_compte: int, id_jeton: int, message: str
) -> None:
    """Le compte passe « à reconnecter » et l'équipe est prévenue, une seule fois."""
    compte = await session.get(SocialAccount, id_compte, with_for_update=True)
    jeton = await session.get(SocialAccountToken, id_jeton, populate_existing=True)
    if compte is None or jeton is None or jeton.superseded_at or jeton.revoked_at:
        return
    actif = await etats.statut_par_code(session, STATUT_ACTIF)
    if compte.id_social_account_statuses_current != actif.id_social_account_statuses:
        return
    cause = await etats.cause_par_code(session, "token_expired")
    await etats.appliquer_cause(session, compte, cause, message, None)


async def _remplacer(
    session: AsyncSession, cle: _CleEchue, cles: api.Delivrance, maintenant: datetime
) -> bool:
    """Inscrit la nouvelle délivrance, sauf si le compte a changé pendant l'appel."""
    compte = await session.get(
        SocialAccount, cle.id_social_accounts, with_for_update=True, populate_existing=True
    )
    ancien = await session.get(
        SocialAccountToken, cle.id_social_account_tokens, populate_existing=True
    )
    if (
        compte is None
        or compte.deleted_at is not None
        or ancien is None
        or ancien.superseded_at is not None
        or ancien.revoked_at is not None
    ):
        return False
    ancien.superseded_at = maintenant
    await session.flush()
    # Sans nouveau jeton de renouvellement dans la réponse, l'ancien et son échéance restent.
    session.add(
        SocialAccountToken(
            id_social_accounts=compte.id_social_accounts,
            access_token_encrypted=encrypt_token(cles.access_token),
            refresh_token_encrypted=(
                encrypt_token(cles.refresh_token)
                if cles.refresh_token
                else ancien.refresh_token_encrypted
            ),
            access_expires_at=cles.access_expires_at,
            refresh_expires_at=cles.refresh_expires_at or ancien.refresh_expires_at,
            token_kind=ancien.token_kind,
            granted_api_permissions_json=(
                {"scopes": cles.scopes} if cles.scopes else ancien.granted_api_permissions_json
            ),
            obtained_at=maintenant,
            id_users_created_by=None,
        )
    )
    await session.flush()
    return True


async def renouveler_jetons(session: AsyncSession, maintenant: datetime | None = None) -> int:
    """Renouvelle les clés proches de l'échéance. Renvoie le nombre de clés remplacées.

    Les Pages raccordées par une même autorisation partagent leur jeton de renouvellement :
    un seul appel les sert toutes. Sans jeton de renouvellement (LinkedIn le réserve à
    certains partenaires), le compte passe « à reconnecter » à l'échéance.
    """
    maintenant = maintenant or datetime.now(UTC)
    # Sans les identifiants de l'application, rien ne se renouvelle : on signale seulement.
    configure = get_settings().linkedin_configure
    groupes: dict[str, list[_CleEchue]] = {}
    a_signaler: list[_CleEchue] = []

    for jeton, compte, statut, cause in await _cles_a_suivre(session, maintenant):
        echue = jeton.access_expires_at is not None and jeton.access_expires_at <= maintenant
        cle = _CleEchue(compte.id_social_accounts, jeton.id_social_account_tokens, echue)
        if not configure or not _renouvelable(jeton, maintenant):
            if echue:
                a_signaler.append(cle)
            continue
        # Une panne qui n'est pas une échéance (autorisation retirée) attend une personne.
        if statut != STATUT_ACTIF and cause not in (None, "token_expired", "permission_missing"):
            continue
        if not echue and jeton.obtained_at > maintenant - AGE_MINIMUM:
            continue
        clair = decrypt_token(str(jeton.refresh_token_encrypted))
        groupes.setdefault(clair, []).append(cle)

    for cle in a_signaler:
        await _signaler_expiration(
            session,
            cle.id_social_accounts,
            cle.id_social_account_tokens,
            "Le jeton LinkedIn a expiré et ne peut pas être renouvelé automatiquement.",
        )
    await session.commit()

    remplacees = 0
    for refresh_token, cles_du_groupe in groupes.items():
        try:
            async with api.nouveau_client() as client:
                nouvelles = await api.renouveler(client, refresh_token)
        except api.LinkedinError as err:
            logger.warning("Renouvellement LinkedIn non fait : %s", err.brut)
            if err.cause_code == "token_expired":
                for cle in (c for c in cles_du_groupe if c.echue):
                    await _signaler_expiration(
                        session, cle.id_social_accounts, cle.id_social_account_tokens, err.brut
                    )
                await session.commit()
            continue

        for cle in cles_du_groupe:
            if not await _remplacer(session, cle, nouvelles, maintenant):
                continue
            remplacees += 1
            compte = await session.get_one(SocialAccount, cle.id_social_accounts)
            actif = await etats.statut_par_code(session, STATUT_ACTIF)
            cause_en_cours = (
                await session.get(
                    SocialAccountErrorCause, compte.id_social_account_error_causes_current
                )
                if compte.id_social_account_error_causes_current
                else None
            )
            if (
                compte.id_social_account_statuses_current != actif.id_social_account_statuses
                and cause_en_cours is not None
                and cause_en_cours.code == "token_expired"
            ):
                await etats.remettre_en_service(session, compte, None)
                await annonces.cles_rendues(session, compte.id_social_accounts)
        await session.commit()
    return remplacees


async def boucle(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    intervalle: float,
    arret: asyncio.Event | None = None,
) -> None:
    """Appelle `renouveler_jetons` jusqu'à ce que `arret` soit posé (arrêt du serveur)."""
    arret = arret or asyncio.Event()
    logger.info("Surveillance des jetons LinkedIn activée.")
    while not arret.is_set():
        try:
            async with fabrique_sessions() as session:
                await renouveler_jetons(session)
        except Exception:
            logger.exception("Renouvellement des jetons LinkedIn en erreur.")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(arret.wait(), timeout=intervalle)
