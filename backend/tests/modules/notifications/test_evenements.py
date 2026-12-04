"""Événements, destinataires et suivi des notifications (module 04, lot NT2)."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications import constants, service, textes
from app.modules.notifications.models import (
    Notification,
    NotificationEvent,
    NotificationEventType,
)
from app.modules.users.models import Permission, UserPermission
from tests.conftest import entete
from tests.modules.publications.test_cycle_p2 import _compte

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/notifications"
Fabrique = Callable[..., Awaitable[Any]]


async def _destinataires(session: AsyncSession, **objet: int) -> set[int]:
    conditions = [getattr(NotificationEvent, nom) == valeur for nom, valeur in objet.items()]
    return set(
        (
            await session.execute(
                select(Notification.id_users)
                .join(
                    NotificationEvent,
                    NotificationEvent.id_notification_events == Notification.id_notification_events,
                )
                .where(*conditions)
            )
        ).scalars()
    )


async def _evenements(session: AsyncSession) -> int:
    return int(
        (await session.execute(select(func.count()).select_from(NotificationEvent))).scalar_one()
    )


async def _alerte(session: AsyncSession, acteur: int | None = None, nom: str = "Page") -> int:
    """Une information technique : elle arrive à tout le monde."""
    return await service.emettre(
        session,
        constants.COMPTE_A_RECONNECTER,
        valeurs={"account_name": nom, "advice": "Reconnectez-le."},
        acteur=acteur,
    )


async def test_un_type_pas_encore_branche_n_emet_rien(session: AsyncSession) -> None:
    avant = await _evenements(session)
    assert await service.emettre(session, "QUOTA_IA_ATTEINT", valeurs={}) == 0
    assert await _evenements(session) == avant


async def test_un_texte_a_trous_ou_un_type_inconnu_est_refuse(session: AsyncSession) -> None:
    with pytest.raises(textes.ValeursManquantesError):
        await service.emettre(session, constants.COMPTE_A_RECONNECTER, valeurs={"advice": "x"})
    with pytest.raises(ValueError, match="inconnu"):
        await service.emettre(session, "NIMPORTE_QUOI", valeurs={})


async def test_tout_le_monde_inclut_l_acteur_mais_pas_les_comptes_fermes(
    session: AsyncSession, fabrique_utilisateur: Fabrique
) -> None:
    acteur = await fabrique_utilisateur()
    suspendu = await fabrique_utilisateur(is_active=False)
    archive = await fabrique_utilisateur(archive=True)

    await _alerte(session, acteur=acteur.id_users)

    recu = set((await session.execute(select(Notification.id_users))).scalars())
    assert acteur.id_users in recu
    assert not recu & {suspendu.id_users, archive.id_users}


async def test_la_demande_va_aux_relecteurs_et_a_l_auteur_s_il_est_seul(
    session: AsyncSession, fabrique_utilisateur: Fabrique
) -> None:
    auteur = await fabrique_utilisateur(droits=["review_publications", "validate_own_publications"])
    autre = await fabrique_utilisateur(droits=["review_publications"])

    async def demander() -> set[int]:
        avant = set((await session.execute(select(Notification.id_notifications))).scalars())
        await service.emettre(
            session,
            constants.PUBLICATION_A_VALIDER,
            valeurs={"title": "Essai"},
            acteur=auteur.id_users,
            auteur=auteur.id_users,
        )
        return set(
            (
                await session.execute(
                    select(Notification.id_users).where(
                        Notification.id_notifications.not_in(avant or {0})
                    )
                )
            ).scalars()
        )

    premiers = await demander()
    assert autre.id_users in premiers and auteur.id_users not in premiers

    # Le droit du collègue est retiré (la ligne reste) : l'auteur relit lui-même.
    droits = (
        await session.execute(
            select(UserPermission)
            .join(Permission, Permission.id_permissions == UserPermission.id_permissions)
            .where(
                Permission.code == "review_publications", UserPermission.id_users != auteur.id_users
            )
        )
    ).scalars()
    for droit in droits.all():
        droit.deleted_at = datetime.now(UTC)
    await session.flush()
    assert await demander() == {auteur.id_users}


async def test_solder_marque_lu_chez_chacun_et_demande_un_objet(
    session: AsyncSession, fabrique_utilisateur: Fabrique
) -> None:
    marie = await fabrique_utilisateur()
    paul = await fabrique_utilisateur()
    await service.emettre(
        session,
        constants.COMPTE_A_RECONNECTER,
        valeurs={"account_name": "Page", "advice": "Reconnectez-le."},
        id_social_accounts=await _compte(session, "facebook", "SOLDE-FB"),
    )
    compte = (
        await session.execute(select(func.max(NotificationEvent.id_social_accounts)))
    ).scalar_one()
    assert {marie.id_users, paul.id_users} <= await _destinataires(
        session, id_social_accounts=compte
    )
    with pytest.raises(ValueError, match="objet"):
        await service.solder(session, [constants.COMPTE_A_RECONNECTER])

    await service.solder(session, [constants.COMPTE_A_RECONNECTER], id_social_accounts=compte)

    for personne in (marie, paul):
        assert (await service.statistiques(session, personne.id_users)).unread == 0


async def test_vue_lue_archivee_chacun_pour_soi(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Fabrique,
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    marie = await fabrique_utilisateur()
    paul = await fabrique_utilisateur()
    h_marie = entete(await connexion(marie.email))
    h_paul = entete(await connexion(paul.email))
    await _alerte(session, nom="Page Datum")

    premiere = (await client.get(BASE, headers=h_marie)).json()["items"][0]
    assert premiere["is_seen"] is False and premiere["is_read"] is False
    assert premiere["title"] == "Compte à reconnecter"
    assert premiere["body"] == "Le compte Page Datum doit être reconnecté. Reconnectez-le."
    assert premiere["priority"] == "critical" and premiere["requires_action"] is True
    # Affichée une fois, elle est vue, pas lue.
    seconde = (await client.get(BASE, headers=h_marie)).json()["items"][0]
    assert seconde["is_seen"] is True and seconde["is_read"] is False

    url = f"{BASE}/{premiere['id_notifications']}"
    assert (await client.post(f"{url}/read", headers=h_paul)).status_code == 404
    assert (await client.post(f"{url}/archive", headers=h_paul)).status_code == 404
    assert (await client.delete(url, headers=h_marie)).status_code in (404, 405)

    rangee = await client.post(f"{url}/archive", headers=h_marie)
    assert rangee.status_code == 200 and rangee.json()["is_archived"] is True
    assert (await client.get(BASE, headers=h_marie)).json()["total"] == 0
    stats = (await client.get(f"{BASE}/stats", headers=h_marie)).json()
    assert (stats["total"], stats["unread"], stats["archived"]) == (0, 0, 1)
    archives = (await client.get(BASE, headers=h_marie, params={"archived": True})).json()
    assert [n["id_notifications"] for n in archives["items"]] == [premiere["id_notifications"]]
    # Chez Paul, rien n'a bougé.
    assert (await client.get(BASE, headers=h_paul)).json()["total"] == 1

    await client.post(f"{url}/unarchive", headers=h_marie)
    assert (await client.get(BASE, headers=h_marie)).json()["total"] == 1
    lue = await client.post(f"{url}/read", headers=h_marie)
    assert lue.json()["is_read"] is True
    assert (await client.post(f"{url}/unread", headers=h_marie)).json()["is_read"] is False


async def test_critiques_non_lues_en_tete_recherche_et_filtres(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Fabrique,
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    marie = await fabrique_utilisateur(droits=["review_publications"])
    h = entete(await connexion(marie.email))
    await _alerte(session, nom="Page Datum")
    await service.emettre(
        session,
        constants.PUBLICATION_A_VALIDER,
        valeurs={"title": "Masterclass", "details": "Envoyée par Zoé."},
    )

    items = (await client.get(BASE, headers=h)).json()["items"]
    assert [n["notification_type"] for n in items] == [
        "COMPTE_A_RECONNECTER",
        "PUBLICATION_A_VALIDER",
    ]
    assert items[1]["body"] == "« Masterclass » attend votre validation. Envoyée par Zoé."
    assert items[1]["action_url"] is None  # aucune publication désignée : pas de bouton

    trouve = (await client.get(BASE, headers=h, params={"q": "envoyée par zoé"})).json()
    assert [n["notification_type"] for n in trouve["items"]] == ["PUBLICATION_A_VALIDER"]
    filtre = (await client.get(BASE, headers=h, params={"type": "COMPTE_A_RECONNECTER"})).json()
    assert filtre["total"] == 1
    stats = (await client.get(f"{BASE}/stats", headers=h)).json()
    codes = {t["code"] for t in stats["types"]}
    assert {"PUBLICATION_A_VALIDER", "COMPTE_A_RECONNECTER"} <= codes
    assert "QUOTA_IA_ATTEINT" not in codes

    await client.post(f"{BASE}/{items[0]['id_notifications']}/read", headers=h)
    assert (await client.post(f"{BASE}/read-all", headers=h)).json()["updated"] == 1


async def test_une_ancienne_ligne_garde_son_titre_son_texte_et_son_origine(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Fabrique,
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    marie = await fabrique_utilisateur()
    h = entete(await connexion(marie.email))
    type_ancien = (
        await session.execute(
            select(NotificationEventType).where(
                NotificationEventType.code == "NOTIFICATION_ANCIENNE"
            )
        )
    ).scalar_one()
    evenement = NotificationEvent(
        id_notification_event_types=type_ancien.id_notification_event_types,
        payload_json={
            "title": "Compte à reconnecter — Page",
            "body": "Reconnectez la page.",
            "action_url": "/reseaux/1",
            "source_scope": "platform",
            "platform_code": "facebook",
            "requires_action": True,
        },
    )
    session.add(evenement)
    await session.flush()
    session.add(
        Notification(
            id_notification_events=evenement.id_notification_events, id_users=marie.id_users
        )
    )
    await session.flush()

    [ancienne] = (await client.get(BASE, headers=h)).json()["items"]
    assert ancienne["title"] == "Compte à reconnecter — Page"
    assert ancienne["body"] == "Reconnectez la page."
    assert ancienne["source_scope"] == "platform"
    stats = (await client.get(f"{BASE}/stats", headers=h)).json()
    assert (stats["platform_count"], stats["internal_count"], stats["action_required"]) == (1, 0, 1)
    assert [n["id_notifications"] for n in stats["pending_actions"]] == [
        ancienne["id_notifications"]
    ]

    # Archivée, elle reste filtrable : son type est toujours proposé.
    await client.post(f"{BASE}/{ancienne['id_notifications']}/archive", headers=h)
    apres = (await client.get(f"{BASE}/stats", headers=h)).json()
    assert (apres["total"], apres["archived"], apres["pending_actions"]) == (0, 1, [])
    assert "NOTIFICATION_ANCIENNE" in {x["code"] for x in apres["types"]}
    assert (await client.post(f"{BASE}/read-all", headers=h)).json()["updated"] == 0
