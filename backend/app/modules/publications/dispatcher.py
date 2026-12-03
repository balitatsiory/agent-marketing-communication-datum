"""Répartiteur : envoie les publications programmées dont l'heure est venue.

Une boucle (`boucle`) tourne dans le serveur quand `PUBLICATION_SENDING_ENABLED` est vrai ;
elle appelle `envoyer_les_dues` à intervalle fixe.

Un envoi ne doit jamais partir deux fois. Pour cela, chaque envoi suit trois temps, chacun
validé en base avant le suivant :

1. la publication est verrouillée (`FOR UPDATE SKIP LOCKED`), ses envois en attente passent à
   `sending` (« en cours ») avec l'heure, puis la transaction est validée. Tant qu'une ligne est
   `sending`, personne d'autre n'envoie la publication, ne la modifie ni ne la retire ;
2. chaque réseau est appelé, et son résultat est validé **tout de suite** (`published`,
   `failed` ou `unknown`), avant toute autre écriture ;
3. la publication passe à `published`, `partiallyPublished` ou `failed`, avec le journal et
   les notifications, dans une dernière transaction.

Si le serveur s'arrête, ou si l'écriture échoue, après qu'un réseau a accepté la publication, la
ligne reste `sending` : passé `DELAI_ENVOI_PERIME_MINUTES`, elle devient `unknown` (« à vérifier »)
et n'est jamais renvoyée toute seule. Un délai dépassé chez le réseau est traité de même.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.errors import ApiError
from app.core.security import decrypt_token
from app.core.storage import Stockage, get_stockage
from app.modules.media.models import Media
from app.modules.notifications import service as notification_service
from app.modules.notifications.constants import (
    SOURCE_INTERNAL,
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
from app.modules.publications.constants import (
    DELAI_ENVOI_PERIME_MINUTES,
    ENVOI_ECHEC,
    ENVOI_EN_ATTENTE,
    ENVOI_EN_COURS,
    ENVOI_INCERTAIN,
    ENVOI_PUBLIE,
    EVENT_FAILED,
    EVENT_PUBLISHED,
    STATUT_FAILED,
    STATUT_PARTIALLY_PUBLISHED,
    STATUT_PUBLISHED,
    STATUT_SCHEDULED,
)
from app.modules.publications.models import Publication, PublicationDelivery, PublicationEvent
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
)
from app.modules.webinars.models import WebinarPublicationLink

logger = logging.getLogger(__name__)

ConnecteurDe = Callable[[str], Connecteur | None]


async def _compte_du_reseau(session: AsyncSession, id_plateforme: int) -> SocialAccount | None:
    """Premier compte encore raccordé du réseau."""
    return (
        await session.execute(
            select(SocialAccount)
            .join(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccount.id_social_account_statuses_current,
            )
            .where(
                SocialAccount.id_social_platforms == id_plateforme,
                SocialAccount.deleted_at.is_(None),
                SocialAccountStatus.code != "disconnected",
            )
            .order_by(SocialAccount.id_social_accounts)
            .limit(1)
        )
    ).scalar_one_or_none()


async def _jeton_du_compte(session: AsyncSession, compte: SocialAccount) -> str | None:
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
    return decrypt_token(jeton.access_token_encrypted)


def _medias_a_envoyer(
    elements: list[dict[str, Any]] | None, medias: dict[int, Media], stockage: Stockage
) -> tuple[MediaAEnvoyer, ...]:
    resultat: list[MediaAEnvoyer] = []
    for element in elements or []:
        media = medias.get(int(element.get("id_media", 0)))
        if media is None:
            raise EnvoiError(f"Le média « {element.get('name', '?')} » n'existe plus.")
        genre = (
            "image"
            if media.file_type.startswith("image/")
            else ("video" if media.file_type.startswith("video/") else "document")
        )
        resultat.append(MediaAEnvoyer(url=stockage.url_publique(media.storage_key), kind=genre))
    return tuple(resultat)


def _texte_a_envoyer(publication: Publication, code_reseau: str) -> str:
    """Légende du réseau (sinon la commune), avec les hashtags que le texte ne contient pas."""
    legendes = publication.captions_by_platform or {}
    texte = legendes.get(code_reseau) or publication.caption
    manquants = []
    for hashtag in publication.hashtags or []:
        etiquette = hashtag if hashtag.startswith("#") else f"#{hashtag}"
        if etiquette.casefold() not in texte.casefold():
            manquants.append(etiquette)
    if not manquants:
        return texte
    return texte + "\n\n" + " ".join(manquants)


async def _envoyer_sur_un_reseau(
    session: AsyncSession,
    publication: Publication,
    envoi: PublicationDelivery,
    medias: dict[int, Media],
    stockage: Stockage,
    connecteur_de: ConnecteurDe,
) -> None:
    """Envoie sur un réseau une ligne déjà marquée `sending`, et valide le résultat aussitôt.

    Le résultat est écrit et validé avant toute autre écriture : une panne plus tard ne peut
    pas faire oublier qu'un réseau a accepté la publication.
    """
    try:
        plateforme = (
            await session.execute(
                select(SocialPlatform).where(SocialPlatform.code == envoi.platform_code)
            )
        ).scalar_one_or_none()
        connecteur = connecteur_de(envoi.platform_code)
        if plateforme is None or connecteur is None:
            raise EnvoiError(
                f"L'envoi automatique n'est pas pris en charge pour {envoi.platform_code} : "
                "publiez à la main."
            )
        compte = await _compte_du_reseau(session, plateforme.id_social_platforms)
        if compte is None:
            raise EnvoiError(f"Aucun compte {plateforme.label} n'est raccordé.")
        try:
            jeton = await _jeton_du_compte(session, compte)
        except ApiError as err:
            raise EnvoiError(
                f"Le secret du compte {compte.account_display_name} est illisible : "
                "reconnectez le compte."
            ) from err
        if jeton is None:
            raise EnvoiError(f"Le compte {compte.account_display_name} n'a plus de jeton actif.")
        envoi.id_social_accounts = compte.id_social_accounts
        demande = DemandeEnvoi(
            texte=_texte_a_envoyer(publication, envoi.platform_code),
            medias=_medias_a_envoyer(publication.media_items, medias, stockage),
        )
    except EnvoiError as err:
        # Rien n'est parti : un échec net.
        envoi.status_code = ENVOI_ECHEC
        envoi.error_message = err.message
        await session.commit()
        return
    except Exception:
        logger.exception("Préparation de l'envoi %s en erreur.", envoi.id_publication_deliveries)
        envoi.status_code = ENVOI_ECHEC
        envoi.error_message = "Erreur inattendue avant l'envoi : voir le journal du serveur."
        await session.commit()
        return

    try:
        resultat = await connecteur.publier(plateforme, compte, jeton, demande)
    except EnvoiIncertainError as err:
        envoi.status_code = ENVOI_INCERTAIN
        envoi.error_message = err.message
        await session.commit()
        return
    except EnvoiError as err:
        envoi.status_code = ENVOI_ECHEC
        envoi.error_message = err.message
        await session.commit()
        return
    except Exception:
        # La requête est peut-être partie : on ne sait pas, donc on ne relance pas.
        logger.exception("Envoi %s : erreur inattendue.", envoi.id_publication_deliveries)
        envoi.status_code = ENVOI_INCERTAIN
        envoi.error_message = (
            "Erreur inattendue pendant l'envoi : la publication a peut-être paru. "
            "Vérifiez la Page avant de relancer."
        )
        await session.commit()
        return
    envoi.status_code = ENVOI_PUBLIE
    envoi.error_message = None
    envoi.external_post_id = resultat.external_id
    envoi.permalink = resultat.permalink
    envoi.published_at = datetime.now(UTC)
    await session.commit()


async def _lier_au_webinaire(
    session: AsyncSession, publication: Publication, envois: list[PublicationDelivery]
) -> None:
    """Ajoute l'adresse de chaque publication parue à la fiche du webinaire lié."""
    if publication.id_webinars is None or publication.id_webinar_publication_types is None:
        return
    plateformes = {
        p.code: p.id_social_platforms
        for p in (await session.execute(select(SocialPlatform))).scalars().all()
    }
    for envoi in envois:
        if envoi.status_code != ENVOI_PUBLIE or not envoi.permalink:
            continue
        existe = (
            await session.execute(
                select(WebinarPublicationLink.id_webinar_publication_links).where(
                    WebinarPublicationLink.id_webinars == publication.id_webinars,
                    WebinarPublicationLink.url == envoi.permalink,
                )
            )
        ).scalar_one_or_none()
        if existe is None:
            session.add(
                WebinarPublicationLink(
                    id_webinars=publication.id_webinars,
                    id_webinar_publication_types=publication.id_webinar_publication_types,
                    id_social_platforms=plateformes.get(envoi.platform_code),
                    url=envoi.permalink,
                    label=publication.title[:200],
                    id_users_created_by=publication.id_users_author,
                )
            )


async def _conclure(session: AsyncSession, id_publications: int) -> None:
    """Dernier temps : statut de la publication, journal, notifications, lien du webinaire."""
    from app.modules.publications import service

    publication = (
        await session.execute(
            select(Publication)
            .where(Publication.id_publications == id_publications)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if publication.status_code != STATUT_SCHEDULED:
        # Modifiée ou retirée pendant l'envoi : les résultats par réseau sont gardés tels quels.
        await session.commit()
        return

    envois = await service.synchroniser_envois(session, publication)
    parus = [e for e in envois if e.status_code == ENVOI_PUBLIE]
    en_echec = [e for e in envois if e.status_code == ENVOI_ECHEC]
    incertains = [e for e in envois if e.status_code == ENVOI_INCERTAIN]
    a_verifier = en_echec + incertains
    if parus and not a_verifier:
        publication.status_code = STATUT_PUBLISHED
    elif parus:
        publication.status_code = STATUT_PARTIALLY_PUBLISHED
    else:
        publication.status_code = STATUT_FAILED
    if parus:
        publication.published_at = max(e.published_at for e in parus if e.published_at)

    if a_verifier:
        detail = " ; ".join(
            f"{e.platform_code} : {e.error_message}"
            + (" (à vérifier)" if e.status_code == ENVOI_INCERTAIN else "")
            for e in a_verifier
        )
        session.add(
            PublicationEvent(
                id_publications=publication.id_publications,
                kind=EVENT_FAILED,
                label="Envoi en échec" if not parus else "Envoi partiellement en échec",
                comment=detail[:2000],
                id_users_author=None,
            )
        )
    if parus:
        reseaux = ", ".join(e.platform_code for e in parus)
        session.add(
            PublicationEvent(
                id_publications=publication.id_publications,
                kind=EVENT_PUBLISHED,
                label=f"Publiée sur {reseaux}",
                id_users_author=None,
            )
        )
        await notification_service.creer(
            session,
            id_users_recipient=publication.id_users_author,
            id_users_actor=None,
            notification_type=TYPE_PUBLICATION_PUBLISHED,
            source_scope=SOURCE_PLATFORM,
            platform_code=parus[0].platform_code,
            title=f"Publication publiée — « {publication.title} »",
            body=f"Elle est parue sur {reseaux}."
            + (" Certains réseaux ont échoué ou sont à vérifier." if a_verifier else ""),
            requires_action=bool(a_verifier),
            action_label="Voir la publication",
            action_url=f"/publications/{publication.id_publications}",
            entity_type="publication",
            entity_id=publication.id_publications,
        )
    else:
        verifier = (
            " Le résultat est inconnu sur au moins un réseau : vérifiez la Page avant de relancer."
            if incertains
            else ""
        )
        await notification_service.creer(
            session,
            id_users_recipient=publication.id_users_author,
            id_users_actor=None,
            notification_type=TYPE_PUBLICATION_FAILED,
            source_scope=SOURCE_INTERNAL,
            platform_code=None,
            title=f"Envoi en échec — « {publication.title} »",
            body="Aucun réseau n'a confirmé la publication. Ouvrez-la pour voir les raisons."
            + verifier,
            requires_action=True,
            action_label="Voir la publication",
            action_url=f"/publications/{publication.id_publications}",
            entity_type="publication",
            entity_id=publication.id_publications,
        )
    await _lier_au_webinaire(session, publication, envois)
    await session.commit()


async def envoyer_une(
    session: AsyncSession,
    id_publications: int,
    *,
    connecteur_de: ConnecteurDe = connecteur_pour,
    stockage: Stockage | None = None,
    maintenant: datetime | None = None,
) -> bool:
    """Envoie une publication programmée et échue. Faux si elle n'est plus à envoyer."""
    # Import tardif : le service importe ce module pour synchroniser les envois.
    from app.modules.publications import service

    maintenant = maintenant or datetime.now(UTC)
    # Premier temps : verrouiller, reprendre les envois interrompus, marquer « en cours ».
    publication = (
        await session.execute(
            select(Publication)
            .where(
                Publication.id_publications == id_publications,
                Publication.status_code == STATUT_SCHEDULED,
                Publication.scheduled_at <= maintenant,
                Publication.deleted_at.is_(None),
            )
            .with_for_update(skip_locked=True)
        )
    ).scalar_one_or_none()
    if publication is None:
        return False

    envois = await service.synchroniser_envois(session, publication)
    # Horloge réelle : `maintenant` peut être simulé, l'heure d'un envoi en cours, jamais.
    reelle = datetime.now(UTC)
    limite = reelle - timedelta(minutes=DELAI_ENVOI_PERIME_MINUTES)
    for envoi in envois:
        if envoi.status_code == ENVOI_EN_COURS and (
            envoi.last_attempt_at is None or envoi.last_attempt_at <= limite
        ):
            envoi.status_code = ENVOI_INCERTAIN
            envoi.error_message = (
                "Le serveur s'est arrêté pendant l'envoi : la publication a peut-être paru. "
                "Vérifiez la Page avant de relancer."
            )
    if any(e.status_code == ENVOI_EN_COURS for e in envois):
        # Un autre passage est en train d'envoyer cette publication.
        await session.commit()
        return False

    a_envoyer = [e for e in envois if e.status_code == ENVOI_EN_ATTENTE]
    for envoi in a_envoyer:
        envoi.status_code = ENVOI_EN_COURS
        envoi.attempts += 1
        envoi.last_attempt_at = reelle
        envoi.error_message = None
    # Valider libère le verrou, mais les lignes « en cours » protègent la publication.
    await session.commit()

    if a_envoyer:
        ids_medias = [
            int(e["id_media"])
            for e in (publication.media_items or [])
            if e.get("id_media") is not None
        ]
        medias = (
            {
                m.id_media: m
                for m in (
                    await session.execute(select(Media).where(Media.id_media.in_(ids_medias)))
                )
                .scalars()
                .all()
            }
            if ids_medias
            else {}
        )
        stockage = stockage or get_stockage()
        for envoi in a_envoyer:
            await _envoyer_sur_un_reseau(
                session, publication, envoi, medias, stockage, connecteur_de
            )

    await _conclure(session, id_publications)
    return True


async def envoyer_les_dues(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    *,
    connecteur_de: ConnecteurDe = connecteur_pour,
    stockage: Stockage | None = None,
    maintenant: datetime | None = None,
    arret: asyncio.Event | None = None,
) -> int:
    """Envoie toutes les publications échues. Renvoie le nombre de publications traitées.

    `arret` : dès qu'il est posé, aucune nouvelle publication n'est commencée (celle en cours
    se termine).
    """
    maintenant = maintenant or datetime.now(UTC)
    async with fabrique_sessions() as session:
        ids = list(
            (
                await session.execute(
                    select(Publication.id_publications).where(
                        Publication.status_code == STATUT_SCHEDULED,
                        Publication.scheduled_at <= maintenant,
                        Publication.deleted_at.is_(None),
                    )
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
                logger.exception("Envoi de la publication %s interrompu.", id_publications)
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
        try:
            # Le nouveau cycle (lot P4) : les comptes visés dont l'heure est venue.
            from app.modules.publications import cycle_envoi

            await cycle_envoi.envoyer_les_dues(fabrique_sessions, arret=arret)
        except Exception:
            logger.exception("Passage du répartiteur du cycle de publications en erreur.")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(arret.wait(), timeout=intervalle)
