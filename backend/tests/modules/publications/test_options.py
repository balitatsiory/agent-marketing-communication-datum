"""Options de rédaction : réseaux raccordés, webinaires, rôles (PUB-5 et PUB-6)."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import entete
from tests.modules.publications.test_cibles_p1 import un_compte

pytestmark = pytest.mark.asyncio

URL = "/api/v1/publications/options"


async def test_les_options_montrent_les_comptes_raccordes_et_les_webinaires(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    redacteur = await fabrique_utilisateur(droits=["create_publications", "manage_webinars"])
    entetes = entete(await connexion(redacteur.email))
    await un_compte(session, "PAGE1")
    webinaire = await client.post(
        "/api/v1/webinars",
        headers=entetes,
        json={
            "title": "Atelier données",
            "starts_at": (datetime.now(UTC) + timedelta(days=10)).isoformat(),
        },
    )
    assert webinaire.status_code == 201, webinaire.text

    reponse = await client.get(URL, headers=entetes)
    assert reponse.status_code == 200, reponse.text
    options = reponse.json()
    assert [p["code"] for p in options["platforms"]] == ["facebook"]
    assert options["platforms"][0]["accounts"][0]["name"] == "Page PAGE1"
    assert options["sending_enabled"] is False
    assert webinaire.json()["id_webinars"] in [w["id_webinars"] for w in options["webinars"]]
    assert {"promotion", "summary", "replay"} <= {r["code"] for r in options["webinar_roles"]}


async def test_les_options_demandent_de_rediger(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    lectrice = await fabrique_utilisateur(droits=["read_publications"])
    entetes = entete(await connexion(lectrice.email))
    assert (await client.get(URL, headers=entetes)).status_code == 403
