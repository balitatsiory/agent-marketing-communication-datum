"""Socle : formats, formats par réseau, limites de légende et types d'objet de génération."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.generation.models import GenerationObjectType, GenerationRequest
from app.modules.referentials.models import Format
from tests.conftest import entete
from tests.modules.publications.test_cycle_p2 import _compte

pytestmark = pytest.mark.asyncio

FORMATS = "/api/v1/referentials/formats"
PUBLICATIONS = "/api/v1/publications-v2"


def demain() -> str:
    return (datetime.now(UTC) + timedelta(days=1)).isoformat()


@pytest.fixture
async def redacteur(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> dict[str, str]:
    utilisateur = await fabrique_utilisateur(droits=["read_publications", "create_publications"])
    return entete(await connexion(utilisateur.email))


@pytest.fixture
async def comptes(session: AsyncSession) -> dict[str, int]:
    return {
        reseau: await _compte(session, reseau, f"FMT-{reseau}")
        for reseau in ("facebook", "linkedin", "tiktok")
    }


def cibles(comptes: dict[str, int], *reseaux: str) -> list[dict[str, Any]]:
    return [
        {"id_social_accounts": comptes[r], "description": "Texte", "scheduled_at": demain()}
        for r in reseaux
    ]


async def creer(
    client: AsyncClient,
    headers: dict[str, str],
    comptes: dict[str, int],
    *reseaux: str,
    format_code: str = "text",
) -> Any:
    corps = {
        "title": "Essai",
        "format_code": format_code,
        "targets": cibles(comptes, *(reseaux or ("facebook",))),
        "submit": False,
    }
    return await client.post(PUBLICATIONS, headers=headers, json=corps)


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------


async def test_formats_demande_d_etre_connecte(client: AsyncClient) -> None:
    assert (await client.get(FORMATS)).status_code == 401


async def test_formats_et_bornes_viennent_de_la_base(
    client: AsyncClient, redacteur: dict[str, str]
) -> None:
    reponse = await client.get(FORMATS, headers=redacteur)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()

    par_code = {f["code"]: f for f in corps["formats"]}
    assert set(par_code) == {"reel", "video", "image", "carousel", "story", "document", "text"}
    assert (par_code["carousel"]["min_media_count"], par_code["carousel"]["max_media_count"]) == (
        2,
        10,
    )
    assert par_code["carousel"]["accepted_media_kinds"] == ["image", "video"]
    assert par_code["text"]["accepted_media_kinds"] == []
    assert par_code["reel"]["image_aspect_ratio"] == "9:16"
    # Dans l'ordre d'affichage.
    assert [f["code"] for f in corps["formats"]][:2] == ["reel", "video"]


async def test_formats_par_reseau_et_limites_de_legende(
    client: AsyncClient, redacteur: dict[str, str]
) -> None:
    corps = (await client.get(FORMATS, headers=redacteur)).json()
    reseaux = {p["code"]: p for p in corps["platforms"]}

    assert set(reseaux["tiktok"]["format_codes"]) == {"video"}
    assert "text" in reseaux["facebook"]["format_codes"]
    assert "text" not in reseaux["instagram"]["format_codes"]
    assert "document" in reseaux["linkedin"]["format_codes"]
    assert reseaux["instagram"]["max_caption_length"] == 2200
    assert reseaux["facebook"]["max_caption_length"] == 63206


async def test_la_limite_de_legende_se_change_en_base(
    client: AsyncClient, redacteur: dict[str, str], session: AsyncSession
) -> None:
    await session.execute(update(Format).where(Format.code == "image").values(max_media_count=4))
    await session.flush()
    corps = (await client.get(FORMATS, headers=redacteur)).json()
    image = next(f for f in corps["formats"] if f["code"] == "image")
    assert image["max_media_count"] == 4


# ---------------------------------------------------------------------------
# Validation d'une publication
# ---------------------------------------------------------------------------


async def test_format_inconnu_refuse(
    client: AsyncClient, redacteur: dict[str, str], comptes: dict[str, int]
) -> None:
    reponse = await creer(client, redacteur, comptes, format_code="hologramme")
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "invalid_format"


async def test_format_desactive_refuse(
    client: AsyncClient,
    redacteur: dict[str, str],
    comptes: dict[str, int],
    session: AsyncSession,
) -> None:
    await session.execute(update(Format).where(Format.code == "text").values(is_enabled=False))
    await session.flush()
    reponse = await creer(client, redacteur, comptes)
    assert reponse.status_code == 422
    assert "n'est pas proposé" in reponse.json()["error"]["message"]


async def test_reseau_qui_n_accepte_pas_le_format_refuse(
    client: AsyncClient, redacteur: dict[str, str], comptes: dict[str, int]
) -> None:
    reponse = await creer(client, redacteur, comptes, "tiktok")
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "invalid_format"
    assert "tiktok" in reponse.json()["error"]["message"]


async def test_modifier_le_format_est_controle_contre_les_reseaux(
    client: AsyncClient, redacteur: dict[str, str], comptes: dict[str, int]
) -> None:
    cree = await creer(client, redacteur, comptes)
    assert cree.status_code == 201, cree.text
    identifiant = cree.json()["id_publications"]

    # Facebook accepte la story ; LinkedIn non.
    assert (
        await client.patch(
            f"{PUBLICATIONS}/{identifiant}", headers=redacteur, json={"format_code": "story"}
        )
    ).status_code == 200
    refus = await client.patch(
        f"{PUBLICATIONS}/{identifiant}",
        headers=redacteur,
        json={"targets": cibles(comptes, "facebook", "linkedin")},
    )
    assert refus.status_code == 422
    assert "linkedin" in refus.json()["error"]["message"]


# ---------------------------------------------------------------------------
# Génération
# ---------------------------------------------------------------------------


async def test_types_d_objet_de_generation(session: AsyncSession) -> None:
    types = (
        (
            await session.execute(
                select(GenerationObjectType).order_by(GenerationObjectType.sort_order)
            )
        )
        .scalars()
        .all()
    )
    assert [(t.code, t.default_proposal_count, t.is_enabled) for t in types] == [
        ("publication", 3, True),
        ("message", 1, True),
        ("newsletter", 1, False),
    ]
    assert [t.allows_media for t in types] == [True, False, True]


async def test_une_demande_de_generation_garde_son_type_d_objet(
    client: AsyncClient, redacteur: dict[str, str], session: AsyncSession
) -> None:
    reponse = await client.post(
        "/api/v1/generation/requests",
        headers=redacteur,
        json={"format_code": "carousel", "subject": "Lancement", "platform_codes": ["facebook"]},
    )
    assert reponse.status_code in (200, 201), reponse.text
    identifiant = reponse.json()["id_generation_requests"]
    demande = (
        await session.execute(
            select(GenerationRequest).where(GenerationRequest.id_generation_requests == identifiant)
        )
    ).scalar_one()
    type_objet = (
        await session.execute(
            select(GenerationObjectType).where(
                GenerationObjectType.id_generation_object_types
                == demande.id_generation_object_types
            )
        )
    ).scalar_one()
    assert type_objet.code == "publication"


async def test_une_demande_de_generation_refuse_un_format_inconnu(
    client: AsyncClient, redacteur: dict[str, str]
) -> None:
    reponse = await client.post(
        "/api/v1/generation/requests",
        headers=redacteur,
        json={"format_code": "hologramme", "subject": "x"},
    )
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "invalid_format"
