"""Envoi des publications du cycle vers les réseaux : planificateur et connecteurs (lot P4).

Une boucle (`boucle`) tourne dans le serveur quand `PUBLICATION_SENDING_ENABLED` est vrai :

1. **Préparer** : la publication est verrouillée (`FOR UPDATE SKIP LOCKED`), les envois
   interrompus sont repris, chaque compte dû passe à `publishing` (« en cours »), le journal reçoit
   `sent`, puis la transaction est validée. Tant qu'un compte est `publishing`, personne d'autre
   n'envoie, ne modifie ni n'annule la publication.
2. **Envoyer** : le réseau est appelé compte par compte.
3. **Enregistrer** : le résultat de chaque compte (`published` ou `failed`) est validé **tout de
   suite**, avec le journal, avant tout autre compte. Quand tous les comptes sont terminés, la
   publication passe à `published`, `partially_published` ou `failed` et son auteur est prévenu.

Un envoi ne part jamais deux fois tout seul. Si le serveur s'arrête, ou si le réseau ne répond pas
après avoir reçu la requête, le compte reste « en cours » ; passé `DELAI_ENVOI_PERIME_MINUTES`, il
devient `failed` avec `uncertain` vrai (« à vérifier ») et n'est relancé que par une personne.

Le journal ne porte aucune personne pour ces lignes : c'est le planificateur et le réseau.
"""

import asyncio
import contextlib
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import ApiError, NotFoundError
from app.core.security import decrypt_token
from app.core.storage import Stockage, get_stockage
from app.modules.media.models import Media
from app.modules.notifications import service as notification_service
from app.modules.notifications.constants import (
    SOURCE_PLATFORM,
    TYPE_PUBLICATION_FAILED,
    TYPE_PUBLICATION_PUBLISHED,
)
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.connectors import (
    Connecteur,
    DemandeEnvoi,
    EnvoiError,
    EnvoiIncertainError,
    MediaAEnvoyer,
    connecteur_pour,
)
from app.modules.publications.constants import DELAI_ENVOI_PERIME_MINUTES
from app.modules.publications.cycle_constants import (
    CIB_PUBLISHING,
    CIB_SCHEDULED,
    ENTITE_NOTIFICATION,
    EV_CIB_FAILED,
    EV_CIB_PUBLISHED,
    EV_CIB_SENT,
    EV_PUB_SENT,
    PUB_FAILED,
    PUB_PARTIALLY_PUBLISHED,
    PUB_PUBLISHED,
    PUB_PUBLISHING,
    PUB_SCHEDULED,
)
from app.modules.publications.cycle_service import (
    _Contexte,
    _ecrire_cible,
    _ecrire_publication,
    _Referentiels,
    recalculer_statut,
)
from app.modules.publications.models_cibles import (
    DeliveryStatus,
    PublicationMedia,
    PublicationRecord,
    PublicationStatus,
    PublicationTarget,
    PublicationTargetHistory,
)
from app.modules.referentials.models import Format
from app.modules.social_accounts import etats
from app.modules.social_accounts.constants import STATUT_DEBRANCHE
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
    SocialPost,
)
from app.modules.users.models import User

logger = logging.getLogger(__name__)

ConnecteurDe = Callable[[str], Connecteur | None]
_HASHTAGS = re.compile(r"#\w+", re.UNICODE)


# ---------------------------------------------------------------------------
# Premier et dernier temps : l'état en base
# ---------------------------------------------------------------------------


async def _contexte(
    session: AsyncSession, id_publications: int, *, sans_attendre: bool = False
) -> _Contexte | None:
    """La publication verrouillée et ses cibles, au nom de son auteur (jamais écrit au journal)."""
    requete = (
        select(PublicationRecord)
        .where(PublicationRecord.id_publications == id_publications)
        .with_for_update(skip_locked=sans_attendre)
        .execution_options(populate_existing=True)
    )
    pub = (await session.execute(requete)).scalar_one_or_none()
    if pub is None:
        if sans_attendre:
            return None  # verrouillée par un autre passage, ou absente
        raise NotFoundError("Publication introuvable.")
    cibles = list(
        (
            await session.execute(
                select(PublicationTarget)
                .where(PublicationTarget.id_publications == id_publications)
                .order_by(PublicationTarget.id_publication_targets)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )
    auteur = await session.get(User, pub.id_users_created_by)
    if auteur is None:
        raise NotFoundError("L'auteur de la publication n'existe plus.")
    return _Contexte(
        session=session,
        refs=await _Referentiels.charger(session),
        pub=pub,
        cibles=cibles,
        utilisateur=auteur,
        droits=frozenset(),
    )


async def _dernier_depart(
    session: AsyncSession, ctx: _Contexte, cible: PublicationTarget
) -> datetime | None:
    return (
        await session.execute(
            select(func.max(PublicationTargetHistory.created_at)).where(
                PublicationTargetHistory.id_publication_targets == cible.id_publication_targets,
                PublicationTargetHistory.id_delivery_event_types
                == ctx.refs.evenement_cib[EV_CIB_SENT],
            )
        )
    ).scalar_one_or_none()


async def preparer_envoi(
    session: AsyncSession, id_publications: int, *, maintenant: datetime | None = None
) -> list[int]:
    """Premier temps. Renvoie les comptes à envoyer (vide : rien à faire pour l'instant)."""
    maintenant = maintenant or datetime.now(UTC)
    ctx = await _contexte(session, id_publications, sans_attendre=True)
    if ctx is None or ctx.statut not in (PUB_SCHEDULED, PUB_PUBLISHING):
        await session.commit()  # libère le verrou : il n'y a rien à écrire
        return []

    # Horloge réelle : `maintenant` peut être simulé, l'heure d'un envoi en cours, jamais.
    avant = ctx.statut
    limite = datetime.now(UTC) - timedelta(minutes=DELAI_ENVOI_PERIME_MINUTES)
    for cible in ctx.cibles:
        if ctx.statut_cible(cible) != CIB_PUBLISHING:
            continue
        depart = await _dernier_depart(session, ctx, cible)
        if depart is None or depart <= limite:
            _ecrire_cible(
                ctx,
                cible,
                EV_CIB_FAILED,
                "failed",
                personne=False,
                erreur={
                    "message": (
                        "Le serveur s'est arrêté pendant l'envoi : la publication a peut-être "
                        "paru. Vérifiez la Page avant de relancer."
                    ),
                    "uncertain": True,
                },
            )
    if any(ctx.statut_cible(c) == CIB_PUBLISHING for c in ctx.cibles):
        # Un autre passage est en train d'envoyer cette publication.
        await _recalculer_et_prevenir(ctx, avant)
        await session.commit()
        return []

    dues = [
        c
        for c in ctx.cibles
        if ctx.statut_cible(c) == CIB_SCHEDULED
        and c.current_scheduled_at_denormalized is not None
        and c.current_scheduled_at_denormalized <= maintenant
    ]
    if not dues:
        await _recalculer_et_prevenir(ctx, avant)
        await session.commit()
        return []
    for cible in dues:
        _ecrire_cible(ctx, cible, EV_CIB_SENT, CIB_PUBLISHING, personne=False)
    if ctx.statut == PUB_SCHEDULED:
        _ecrire_publication(ctx, EV_PUB_SENT, PUB_PUBLISHING, personne=False)
    ids = [c.id_publication_targets for c in dues]
    await session.commit()
    return ids


async def _creer_post(
    session: AsyncSession,
    ctx: _Contexte,
    cible: PublicationTarget,
    identifiant: str,
    permalink: str | None,
    media_url: str | None,
) -> SocialPost:
    """Le post paru. S'il existe déjà (importé avant), il est réutilisé : un seul par post."""
    existant = (
        await session.execute(
            select(SocialPost).where(
                SocialPost.id_social_accounts == cible.id_social_accounts,
                SocialPost.post_external_id == identifiant,
            )
        )
    ).scalar_one_or_none()
    if existant is not None:
        return existant
    format_ = await session.get(Format, ctx.pub.id_formats)
    legende = cible.description_publication_targets or ""
    post = SocialPost(
        id_social_accounts=cible.id_social_accounts,
        post_external_id=identifiant,
        permalink=permalink,
        published_at=datetime.now(UTC),
        title=ctx.pub.title[:255],
        caption=legende,
        format_code=format_.code if format_ else "text",
        media_url=media_url,
        hashtags=list(dict.fromkeys(_HASHTAGS.findall(legende))),
    )
    session.add(post)
    await session.flush()
    return post


async def enregistrer_envoi(
    session: AsyncSession,
    id_publication_targets: int,
    *,
    external_id: str | None = None,
    permalink: str | None = None,
    media_url: str | None = None,
    erreur: str | None = None,
    incertain: bool = False,
) -> None:
    """Dernier temps pour un compte : résultat, journal, et la publication quand tout est fini."""
    cible = await session.get(PublicationTarget, id_publication_targets)
    if cible is None:
        raise NotFoundError("Cette cible n'existe pas.")
    ctx = await _contexte(session, cible.id_publications)
    if ctx is None:
        raise NotFoundError("Publication introuvable.")
    cible = next(c for c in ctx.cibles if c.id_publication_targets == id_publication_targets)
    if ctx.statut_cible(cible) != CIB_PUBLISHING:
        await session.commit()
        return
    avant = ctx.statut

    if erreur is None and external_id:
        post = await _creer_post(session, ctx, cible, external_id, permalink, media_url)
        cible.id_social_posts = post.id_social_posts
        _ecrire_cible(ctx, cible, EV_CIB_PUBLISHED, "published", personne=False)
    else:
        message = erreur or "Le réseau n'a pas confirmé la publication."
        _ecrire_cible(
            ctx,
            cible,
            EV_CIB_FAILED,
            "failed",
            personne=False,
            erreur={"message": message, "uncertain": incertain},
        )
    await _recalculer_et_prevenir(ctx, avant)
    await session.commit()


async def _recalculer_et_prevenir(ctx: _Contexte, avant: str) -> None:
    """Remet le statut d'accord avec les comptes ; prévient l'auteur d'une publication terminée."""
    recalculer_statut(ctx)
    if ctx.statut != avant and ctx.statut in (PUB_PUBLISHED, PUB_PARTIALLY_PUBLISHED, PUB_FAILED):
        await _prevenir_l_auteur(ctx)


async def _prevenir_l_auteur(ctx: _Contexte) -> None:
    termine = ctx.statut == PUB_PUBLISHED
    echecs = [c for c in ctx.cibles if ctx.statut_cible(c) == "failed"]
    a_verifier = await _comptes_a_verifier(ctx, echecs)
    if termine:
        titre = f"Publication publiée — « {ctx.pub.title} »"
        texte = "Elle est parue sur tous les comptes visés."
    elif ctx.statut == PUB_PARTIALLY_PUBLISHED:
        titre = f"Publication partiellement publiée — « {ctx.pub.title} »"
        texte = f"{len(echecs)} compte(s) en échec ou à vérifier : ouvrez-la pour relancer."
    else:
        titre = f"Envoi en échec — « {ctx.pub.title} »"
        texte = "Aucun compte n'a confirmé la publication. Ouvrez-la pour voir les raisons."
    if a_verifier:
        texte += (
            " Résultat inconnu sur au moins un compte : vérifiez la Page avant de relancer, "
            "la publication a peut-être paru."
        )
    await notification_service.creer(
        ctx.session,
        id_users_recipient=ctx.pub.id_users_created_by,
        id_users_actor=None,
        notification_type=TYPE_PUBLICATION_PUBLISHED if termine else TYPE_PUBLICATION_FAILED,
        source_scope=SOURCE_PLATFORM,
        platform_code=None,
        title=titre,
        body=texte,
        requires_action=not termine,
        action_label="Voir la publication",
        action_url=f"/publications/cycle/{ctx.pub.id_publications}",
        entity_type=ENTITE_NOTIFICATION,
        entity_id=ctx.pub.id_publications,
    )


async def _comptes_a_verifier(ctx: _Contexte, echecs: list[PublicationTarget]) -> bool:
    """Vrai si un compte en échec a un résultat inconnu (dernier événement `failed` incertain)."""
    for cible in echecs:
        erreur: Any = (
            await ctx.session.execute(
                select(PublicationTargetHistory.error_message_json)
                .where(
                    PublicationTargetHistory.id_publication_targets == cible.id_publication_targets,
                    PublicationTargetHistory.id_delivery_event_types
                    == ctx.refs.evenement_cib[EV_CIB_FAILED],
                )
                .order_by(PublicationTargetHistory.id_history_publication_targets.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if isinstance(erreur, dict) and erreur.get("uncertain") is True:
            return True
    return False


# ---------------------------------------------------------------------------
# Deuxième temps : le réseau
# ---------------------------------------------------------------------------


async def _jeton_du_compte(session: AsyncSession, compte: SocialAccount) -> tuple[int, str] | None:
    """La clé en service du compte : son identifiant et le jeton en clair."""
    id_detenteur = (
        compte.id_social_accounts_parent
        if compte.credential_mode == "inherited" and compte.id_social_accounts_parent
        else compte.id_social_accounts
    )
    jeton = (
        await session.execute(
            select(SocialAccountToken).where(
                SocialAccountToken.id_social_accounts == id_detenteur,
                SocialAccountToken.superseded_at.is_(None),
                SocialAccountToken.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if jeton is None or not jeton.access_token_encrypted:
        return None
    return jeton.id_social_account_tokens, decrypt_token(jeton.access_token_encrypted)


async def _medias(
    session: AsyncSession, id_publications: int, stockage: Stockage
) -> tuple[MediaAEnvoyer, ...]:
    lignes = (
        await session.execute(
            select(Media)
            .join(PublicationMedia, PublicationMedia.id_media == Media.id_media)
            .where(PublicationMedia.id_publications == id_publications)
            .order_by(PublicationMedia.carousel_position)
        )
    ).scalars()
    resultat: list[MediaAEnvoyer] = []
    for media in lignes:
        genre = (
            "image"
            if media.file_type.startswith("image/")
            else ("video" if media.file_type.startswith("video/") else "document")
        )
        resultat.append(MediaAEnvoyer(url=stockage.url_publique(media.storage_key), kind=genre))
    return tuple(resultat)


async def _envoyer_un_compte(
    session: AsyncSession,
    id_publication_targets: int,
    stockage: Stockage,
    connecteur_de: ConnecteurDe,
) -> None:
    """Appelle le réseau pour un compte déjà marqué `publishing` et valide le résultat aussitôt."""
    cible = await session.get(PublicationTarget, id_publication_targets)
    if cible is None:
        return
    try:
        compte = await session.get(SocialAccount, cible.id_social_accounts)
        if compte is None or compte.deleted_at is not None:
            raise EnvoiError("Le compte visé n'est plus raccordé.")
        statut_compte = await session.get(
            SocialAccountStatus, compte.id_social_account_statuses_current
        )
        if statut_compte is not None and statut_compte.code == STATUT_DEBRANCHE:
            raise EnvoiError(
                f"Le compte {compte.account_display_name} est débranché : reconnectez-le avant "
                "de relancer."
            )
        plateforme = await session.get(SocialPlatform, compte.id_social_platforms)
        connecteur: Connecteur | None = (
            connecteur_de(plateforme.code) if plateforme is not None else None
        )
        if plateforme is None or connecteur is None:
            raise EnvoiError(
                "L'envoi automatique n'est pas pris en charge pour "
                f"{plateforme.label if plateforme else 'ce réseau'} : publiez à la main."
            )
        try:
            cle = await _jeton_du_compte(session, compte)
        except ApiError as err:
            raise EnvoiError(
                f"Le secret du compte {compte.account_display_name} est illisible : "
                "reconnectez le compte."
            ) from err
        if cle is None:
            raise EnvoiError(f"Le compte {compte.account_display_name} n'a plus de jeton actif.")
        id_jeton, jeton = cle
        medias = await _medias(session, cible.id_publications, stockage)
        demande = DemandeEnvoi(texte=cible.description_publication_targets or "", medias=medias)
    except EnvoiError as err:
        await enregistrer_envoi(session, id_publication_targets, erreur=err.message)
        return
    except Exception:
        logger.exception(
            "Préparation de l'envoi du compte visé %s en erreur.", id_publication_targets
        )
        await enregistrer_envoi(
            session,
            id_publication_targets,
            erreur="Erreur inattendue avant l'envoi : voir le journal du serveur.",
        )
        return

    try:
        resultat = await connecteur.publier(plateforme, compte, jeton, demande)
    except EnvoiIncertainError as err:
        await enregistrer_envoi(session, id_publication_targets, erreur=err.message, incertain=True)
        return
    except EnvoiError as err:
        id_compte = compte.id_social_accounts
        await enregistrer_envoi(session, id_publication_targets, erreur=err.message)
        await _signaler_le_compte(session, id_compte, id_jeton, err)
        return
    except Exception:
        # La requête est peut-être partie : on ne sait pas, donc on ne relance pas.
        logger.exception("Envoi du compte visé %s : erreur inattendue.", id_publication_targets)
        await enregistrer_envoi(
            session,
            id_publication_targets,
            erreur=(
                "Erreur inattendue pendant l'envoi : la publication a peut-être paru. "
                "Vérifiez la Page avant de relancer."
            ),
            incertain=True,
        )
        return
    await enregistrer_envoi(
        session,
        id_publication_targets,
        external_id=resultat.external_id,
        permalink=resultat.permalink,
        media_url=medias[0].url if medias else None,
    )


async def _signaler_le_compte(
    session: AsyncSession, id_compte: int, id_jeton: int, err: EnvoiError
) -> None:
    """Un refus qui met en cause les clés du compte se voit sur sa fiche, et l'équipe le sait.

    Le résultat de l'envoi est déjà enregistré : un échec ici ne le défait pas. Un refus du
    contenu lui-même (cause « unknown ») ne met pas le compte en cause, pas plus qu'un refus
    reçu avec une clé remplacée ou révoquée depuis.
    """
    if err.cause_code is None:
        return
    try:
        cause = await etats.cause_par_code(session, err.cause_code)
        compte = await session.get(
            SocialAccount, id_compte, with_for_update=True, populate_existing=True
        )
        cle = await session.get(SocialAccountToken, id_jeton, populate_existing=True)
        if (
            compte is not None
            and compte.deleted_at is None
            and cle is not None
            and cle.superseded_at is None
            and cle.revoked_at is None
            and cause is not None
            and cause.id_social_account_statuses_target
        ):
            await etats.appliquer_cause(session, compte, cause, err.message, None)
        await session.commit()
    except Exception:
        await session.rollback()
        logger.exception("État du compte %s non mis à jour après un envoi refusé.", id_compte)


async def envoyer_une(
    session: AsyncSession,
    id_publications: int,
    *,
    connecteur_de: ConnecteurDe = connecteur_pour,
    stockage: Stockage | None = None,
    maintenant: datetime | None = None,
) -> bool:
    """Envoie les comptes dus d'une publication. Faux : rien à envoyer pour l'instant."""
    ids = await preparer_envoi(session, id_publications, maintenant=maintenant)
    if not ids:
        return False
    stockage = stockage or get_stockage()
    for id_cible in ids:
        await _envoyer_un_compte(session, id_cible, stockage, connecteur_de)
    return True


async def envoyer_les_dues(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    *,
    connecteur_de: ConnecteurDe = connecteur_pour,
    stockage: Stockage | None = None,
    maintenant: datetime | None = None,
    arret: asyncio.Event | None = None,
) -> int:
    """Envoie toutes les publications du cycle dont un compte est dû. Renvoie le nombre traité."""
    maintenant = maintenant or datetime.now(UTC)
    async with fabrique_sessions() as session:
        ids = list(
            (
                await session.execute(
                    select(PublicationTarget.id_publications)
                    .join(
                        DeliveryStatus,
                        DeliveryStatus.id_delivery_statuses
                        == PublicationTarget.id_delivery_statuses,
                    )
                    .join(
                        PublicationRecord,
                        PublicationRecord.id_publications == PublicationTarget.id_publications,
                    )
                    .join(
                        PublicationStatus,
                        PublicationStatus.id_publication_statuses
                        == PublicationRecord.id_publication_statuses,
                    )
                    .where(
                        PublicationStatus.code.in_((PUB_SCHEDULED, PUB_PUBLISHING)),
                        (
                            (DeliveryStatus.code == CIB_SCHEDULED)
                            & (PublicationTarget.current_scheduled_at_denormalized <= maintenant)
                        )
                        | (DeliveryStatus.code == CIB_PUBLISHING),
                    )
                    .distinct()
                    .order_by(PublicationTarget.id_publications)
                )
            )
            .scalars()
            .all()
        )
    traitees = 0
    for id_publications in ids:
        if arret is not None and arret.is_set():
            break
        # Une session par publication : l'échec de l'une ne bloque pas les autres.
        async with fabrique_sessions() as session:
            try:
                if await envoyer_une(
                    session,
                    id_publications,
                    connecteur_de=connecteur_de,
                    stockage=stockage,
                    maintenant=maintenant,
                ):
                    traitees += 1
            except Exception:
                await session.rollback()
                logger.exception("Envoi de la publication du cycle %s interrompu.", id_publications)
    return traitees


async def boucle(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    intervalle: float,
    arret: asyncio.Event | None = None,
) -> None:
    """Appelle `envoyer_les_dues` jusqu'à ce que `arret` soit posé (arrêt du serveur)."""
    arret = arret or asyncio.Event()
    logger.info("Envoi automatique des publications activé (toutes les %s s).", intervalle)
    while not arret.is_set():
        try:
            await envoyer_les_dues(fabrique_sessions, arret=arret)
        except Exception:
            logger.exception("Passage du répartiteur de publications en erreur.")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(arret.wait(), timeout=intervalle)
