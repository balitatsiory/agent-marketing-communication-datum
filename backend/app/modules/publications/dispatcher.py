"""Répartiteur : envoie les publications programmées dont l'heure est venue.

Une boucle (`boucle`) tourne dans le serveur quand `PUBLICATION_SENDING_ENABLED` est vrai ;
elle appelle `envoyer_les_dues` à intervalle fixe. Chaque publication est traitée dans sa
propre transaction, verrouillée (`FOR UPDATE SKIP LOCKED`) : deux serveurs, ou une
annulation en même temps que l'envoi, ne peuvent pas l'envoyer deux fois.

Le résultat est écrit par réseau (`publication_workflow_deliveries`), puis la publication
passe à `published` (tous les réseaux), `partiallyPublished` (certains) ou `failed` (aucun).
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
    MediaAEnvoyer,
    connecteur_pour,
)
from app.modules.publications.constants import (
    ENVOI_ECHEC,
    ENVOI_EN_ATTENTE,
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


async def _envoyer_sur_un_reseau(
    session: AsyncSession,
    publication: Publication,
    envoi: PublicationDelivery,
    medias: dict[int, Media],
    stockage: Stockage,
    connecteur_de: ConnecteurDe,
) -> None:
    """Tente l'envoi sur un réseau et écrit le résultat dans la ligne `envoi`."""
    maintenant = datetime.now(UTC)
    envoi.attempts += 1
    envoi.last_attempt_at = maintenant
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
        jeton = await _jeton_du_compte(session, compte)
        if jeton is None:
            raise EnvoiError(f"Le compte {compte.account_display_name} n'a plus de jeton actif.")

        envoi.id_social_accounts = compte.id_social_accounts
        legendes = publication.captions_by_platform or {}
        texte = legendes.get(envoi.platform_code) or publication.caption
        medias_a_envoyer = _medias_a_envoyer(publication.media_items, medias, stockage)
        resultat = await connecteur.publier(
            plateforme,
            compte,
            jeton,
            DemandeEnvoi(texte=texte, medias=medias_a_envoyer),
        )
    except EnvoiError as err:
        envoi.status_code = ENVOI_ECHEC
        envoi.error_message = err.message
        return
    envoi.status_code = ENVOI_PUBLIE
    envoi.error_message = None
    envoi.external_post_id = resultat.external_id
    envoi.permalink = resultat.permalink
    envoi.published_at = datetime.now(UTC)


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
    a_envoyer = [e for e in envois if e.status_code == ENVOI_EN_ATTENTE]
    ids_medias = [
        int(e["id_media"]) for e in (publication.media_items or []) if e.get("id_media") is not None
    ]
    medias = (
        {
            m.id_media: m
            for m in (await session.execute(select(Media).where(Media.id_media.in_(ids_medias))))
            .scalars()
            .all()
        }
        if ids_medias
        else {}
    )
    stockage = stockage or get_stockage()
    for envoi in a_envoyer:
        await _envoyer_sur_un_reseau(session, publication, envoi, medias, stockage, connecteur_de)

    parus = [e for e in envois if e.status_code == ENVOI_PUBLIE]
    en_echec = [e for e in envois if e.status_code == ENVOI_ECHEC]
    if parus and not en_echec:
        publication.status_code = STATUT_PUBLISHED
    elif parus:
        publication.status_code = STATUT_PARTIALLY_PUBLISHED
    else:
        publication.status_code = STATUT_FAILED
    if parus:
        publication.published_at = max(e.published_at for e in parus if e.published_at)

    if en_echec:
        detail = " ; ".join(f"{e.platform_code} : {e.error_message}" for e in en_echec)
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
        premier = parus[0].platform_code
        await notification_service.creer(
            session,
            id_users_recipient=publication.id_users_author,
            id_users_actor=None,
            notification_type=TYPE_PUBLICATION_PUBLISHED,
            source_scope=SOURCE_PLATFORM,
            platform_code=premier,
            title=f"Publication publiée — « {publication.title} »",
            body=f"Elle est parue sur {reseaux}."
            + (" Certains réseaux ont échoué." if en_echec else ""),
            requires_action=bool(en_echec),
            action_label="Voir la publication",
            action_url=f"/publications/{publication.id_publications}",
            entity_type="publication",
            entity_id=publication.id_publications,
        )
    else:
        await notification_service.creer(
            session,
            id_users_recipient=publication.id_users_author,
            id_users_actor=None,
            notification_type=TYPE_PUBLICATION_FAILED,
            source_scope=SOURCE_INTERNAL,
            platform_code=None,
            title=f"Envoi en échec — « {publication.title} »",
            body="Aucun réseau n'a reçu la publication. Ouvrez-la pour voir les raisons.",
            requires_action=True,
            action_label="Voir la publication",
            action_url=f"/publications/{publication.id_publications}",
            entity_type="publication",
            entity_id=publication.id_publications,
        )
    await _lier_au_webinaire(session, publication, envois)
    await session.commit()
    return True


async def envoyer_les_dues(
    fabrique_sessions: async_sessionmaker[AsyncSession],
    *,
    connecteur_de: ConnecteurDe = connecteur_pour,
    stockage: Stockage | None = None,
    maintenant: datetime | None = None,
) -> int:
    """Envoie toutes les publications échues. Renvoie le nombre de publications traitées."""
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


async def boucle(fabrique_sessions: async_sessionmaker[AsyncSession], intervalle: float) -> None:
    """Appelle `envoyer_les_dues` jusqu'à l'arrêt du serveur."""
    logger.info("Envoi automatique des publications activé (toutes les %s s).", intervalle)
    while True:
        try:
            await envoyer_les_dues(fabrique_sessions)
        except Exception:
            logger.exception("Passage du répartiteur de publications en erreur.")
        await asyncio.sleep(intervalle)
