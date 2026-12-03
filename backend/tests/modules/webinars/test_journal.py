"""Webinaires, lot W1 et corrections WEB-1 et WEB-2 : annulation et journal."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.media.models import Media
from app.modules.webinars.models import WebinarHistory
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/webinars"


@pytest.fixture
async def gestion(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> dict[str, str]:
    personne = await fabrique_utilisateur(droits=["manage_webinars"])
    return entete(await connexion(personne.email))


async def _creer(client: AsyncClient, entetes: dict[str, str], **champs: Any) -> dict[str, Any]:
    corps = {
        "title": "Atelier données",
        "starts_at": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
        "link_mode": "manual",
        **champs,
    }
    reponse = await client.post(BASE, headers=entetes, json=corps)
    assert reponse.status_code == 201, reponse.text
    return dict(reponse.json())


async def test_la_creation_ouvre_le_journal(client: AsyncClient, gestion: dict[str, str]) -> None:
    fiche = await _creer(client, gestion)
    assert [h["status_code"] for h in fiche["history"]] == ["draft"]
    assert fiche["history"][0]["new_starts_at"] is not None
    assert fiche["history"][0]["author_name"]


async def test_un_report_s_ecrit_avec_son_motif(
    client: AsyncClient, gestion: dict[str, str]
) -> None:
    fiche = await _creer(client, gestion)
    url = f"{BASE}/{fiche['id_webinars']}"
    nouvelle = (datetime.now(UTC) + timedelta(days=20)).replace(microsecond=0)
    reponse = await client.patch(
        url,
        headers=gestion,
        json={"starts_at": nouvelle.isoformat(), "change_comment": "Salle indisponible"},
    )
    assert reponse.status_code == 200, reponse.text
    journal = reponse.json()["history"]
    assert len(journal) == 2
    assert journal[-1]["status_code"] == "draft"
    assert journal[-1]["comment"] == "Salle indisponible"
    assert datetime.fromisoformat(journal[-1]["new_starts_at"]) == nouvelle
    # Changer le titre n'écrit rien.
    reponse = await client.patch(url, headers=gestion, json={"title": "Autre titre"})
    assert len(reponse.json()["history"]) == 2


async def test_annuler_pose_le_statut_et_le_journal(
    client: AsyncClient, gestion: dict[str, str]
) -> None:
    fiche = await _creer(client, gestion)
    url = f"{BASE}/{fiche['id_webinars']}/cancel"
    reponse = await client.post(url, headers=gestion, json={"comment": "Intervenant absent"})
    assert reponse.status_code == 200, reponse.text
    annulee = reponse.json()
    assert annulee["status_code"] == "cancelled"
    assert annulee["history"][-1]["status_code"] == "cancelled"
    assert annulee["history"][-1]["comment"] == "Intervenant absent"
    assert annulee["history"][-1]["new_starts_at"] is None
    # Définitif.
    assert (await client.post(url, headers=gestion, json={})).status_code == 409


async def test_annuler_demande_le_droit(
    client: AsyncClient,
    gestion: dict[str, str],
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    fiche = await _creer(client, gestion)
    autre = await fabrique_utilisateur()
    entetes = entete(await connexion(autre.email))
    reponse = await client.post(f"{BASE}/{fiche['id_webinars']}/cancel", headers=entetes, json={})
    assert reponse.status_code == 403


async def test_le_journal_ne_se_reecrit_pas(
    client: AsyncClient, gestion: dict[str, str], session: AsyncSession
) -> None:
    await _creer(client, gestion)
    ligne = (await session.execute(select(WebinarHistory))).scalars().first()
    assert ligne is not None
    identifiant = ligne.id_history_webinars
    with pytest.raises(DBAPIError, match="ajout seul"):
        async with session.begin_nested():
            await session.execute(
                text(
                    "UPDATE history_webinars SET commentaires_users = 'x' "
                    "WHERE id_history_webinars = :i"
                ),
                {"i": identifiant},
            )


# --- W2 : supports et enregistrement ---------------------------------------


async def test_un_support_fichier_ou_lien_s_ajoute_puis_se_retire(
    client: AsyncClient, session: AsyncSession, gestion: dict[str, str]
) -> None:
    fiche = await _creer(client, gestion)
    adresse = f"{BASE}/{fiche['id_webinars']}/resources"
    fichier = Media(
        storage_key="essai/support.pdf",
        file_type="application/pdf",
        source="upload",
        display_name="support.pdf",
        size_bytes=2048,
    )
    session.add(fichier)
    await session.flush()

    lien = await client.post(
        adresse,
        headers=gestion,
        json={"type_code": "link", "external_resource_url": "https://docs.example.com/diapos"},
    )
    assert lien.status_code == 201, lien.text
    deux = await client.post(
        adresse,
        headers=gestion,
        json={"type_code": "file", "id_media": fichier.id_media, "label": "Le support"},
    )
    assert deux.status_code == 201, deux.text
    assert [s["type_code"] for s in deux.json()] == ["link", "file"]
    assert [s["sort_order"] for s in deux.json()] == [1, 2]
    assert deux.json()[1]["file_name"] == "support.pdf"
    assert deux.json()[1]["url"].endswith("essai/support.pdf")

    encore = await client.post(
        adresse, headers=gestion, json={"type_code": "file", "id_media": fichier.id_media}
    )
    assert encore.status_code == 409
    for mauvais in (
        {"type_code": "file", "external_resource_url": "https://exemple.fr/x"},
        {"type_code": "link", "id_media": fichier.id_media},
        {"type_code": "link"},
        {"type_code": "file", "id_media": 999999},
        {"type_code": "inconnu", "external_resource_url": "https://exemple.fr/y"},
    ):
        refus = await client.post(adresse, headers=gestion, json=mauvais)
        assert refus.status_code == 422, (mauvais, refus.text)

    retrait = await client.delete(
        f"{adresse}/{deux.json()[0]['id_webinar_resources']}", headers=gestion
    )
    assert retrait.status_code == 204
    relue = (await client.get(f"{BASE}/{fiche['id_webinars']}", headers=gestion)).json()
    assert [s["label"] for s in relue["resources"]] == ["Le support"]


async def test_la_rediffusion_vit_dans_l_enregistrement(
    client: AsyncClient, gestion: dict[str, str]
) -> None:
    fiche = await _creer(client, gestion)
    assert fiche["replay_url"] is None and fiche["recording"] is None
    adresse = f"{BASE}/{fiche['id_webinars']}"

    for url in ("https://video.example.com/a", "https://video.example.com/b"):
        posee = await client.patch(adresse, headers=gestion, json={"replay_url": url})
        assert posee.status_code == 200, posee.text
        assert posee.json()["replay_url"] == url
        assert posee.json()["recording"]["replay_url"] == url
        assert posee.json()["recording"]["fetched_at"]

    videe = await client.patch(adresse, headers=gestion, json={"replay_url": None})
    assert videe.status_code == 200, videe.text
    assert videe.json()["replay_url"] is None and videe.json()["recording"] is None
