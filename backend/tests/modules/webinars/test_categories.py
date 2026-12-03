"""Création de catégories de webinaires."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest import entete

pytestmark = pytest.mark.asyncio

URL = "/api/v1/webinars/categories"


async def test_une_categorie_se_cree_et_un_doublon_est_refuse(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    gestionnaire = await fabrique_utilisateur(droits=["manage_webinars"])
    entetes = entete(await connexion(gestionnaire.email))

    premiere = await client.post(URL, headers=entetes, json={"label": "Essai de catégorie"})
    assert premiere.status_code == 201, premiere.text
    assert premiere.json() == {"code": "essai_de_categorie", "label": "Essai de catégorie"}

    # La casse et les espaces ne font pas une autre catégorie.
    doublon = await client.post(URL, headers=entetes, json={"label": "  ESSAI de   CATÉGORIE "})
    assert doublon.status_code == 409, doublon.text
    assert doublon.json()["error"]["code"] == "category_exists"
    assert "existe déjà" in doublon.json()["error"]["message"]


async def test_creer_une_categorie_demande_le_droit(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    lecteur = await fabrique_utilisateur()
    entetes = entete(await connexion(lecteur.email))
    reponse = await client.post(URL, headers=entetes, json={"label": "Interdite"})
    assert reponse.status_code == 403
