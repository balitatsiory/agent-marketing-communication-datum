"""Publications, lot P2 : le cycle de vie sur les tables cibles (scénarios A à D et règles)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.modules.media.models import Media
from app.modules.platforms.models import SocialPlatform
from app.modules.publications import cycle_service
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
)
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/publications-v2"


def demain() -> datetime:
    return datetime.now(UTC) + timedelta(days=1)


def iso(quand: datetime) -> str:
    return quand.isoformat()


@dataclass
class Equipe:
    """Marie rédige ; Paul relit et programme ; Léa lit seulement ; Zoé n'a aucun droit."""

    marie: Any
    paul: Any
    lea: Any
    zoe: Any
    h_marie: dict[str, str]
    h_paul: dict[str, str]
    h_lea: dict[str, str]
    h_zoe: dict[str, str]
    comptes: dict[str, int]
    media: int


async def _compte(session: AsyncSession, reseau: str, identifiant: str) -> int:
    plateforme = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == reseau))
    ).scalar_one()
    statut = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()
    compte = SocialAccount(
        id_social_platforms=plateforme.id_social_platforms,
        id_social_account_statuses_current=statut.id_social_account_statuses,
        account_external_id=identifiant,
        account_display_name=f"{reseau} {identifiant}",
        credential_mode="own",
    )
    session.add(compte)
    await session.flush()
    session.add(
        SocialAccountToken(
            id_social_accounts=compte.id_social_accounts,
            access_token_encrypted=encrypt_token("jeton"),
        )
    )
    await session.flush()
    return int(compte.id_social_accounts)


@pytest.fixture
async def equipe(
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Equipe:
    marie = await fabrique_utilisateur(droits=["read_publications", "create_publications"])
    paul = await fabrique_utilisateur(droits=["read_publications", "review_publications"])
    lea = await fabrique_utilisateur(droits=["read_publications"])
    zoe = await fabrique_utilisateur()
    logo = Media(
        storage_key="essai/logo.png",
        file_type="image/png",
        source="upload",
        display_name="logo.png",
        size_bytes=2048,
        width=10,
        height=10,
    )
    session.add(logo)
    await session.flush()
    return Equipe(
        marie,
        paul,
        lea,
        zoe,
        entete(await connexion(marie.email)),
        entete(await connexion(paul.email)),
        entete(await connexion(lea.email)),
        entete(await connexion(zoe.email)),
        {
            "facebook": await _compte(session, "facebook", "FB1"),
            "instagram": await _compte(session, "instagram", "IG1"),
            "linkedin": await _compte(session, "linkedin", "LI1"),
        },
        int(logo.id_media),
    )


def cibles(equipe: Equipe, *reseaux: str, quand: datetime | None = None) -> list[dict[str, Any]]:
    return [
        {
            "id_social_accounts": equipe.comptes[reseau],
            "description": f"Légende {reseau} #IA",
            "scheduled_at": iso(quand or demain()),
        }
        for reseau in reseaux
    ]


async def creer(
    client: AsyncClient,
    equipe: Equipe,
    *,
    submit: bool = True,
    reseaux: tuple[str, ...] = ("facebook", "instagram", "linkedin"),
    **champs: Any,
) -> dict[str, Any]:
    corps: dict[str, Any] = {
        "title": "Masterclass IA",
        "format_code": "image",
        "media_ids": [equipe.media],
        "targets": cibles(equipe, *reseaux),
        "submit": submit,
    }
    corps.update(champs)
    reponse = await client.post(BASE, headers=equipe.h_marie, json=corps)
    assert reponse.status_code == 201, reponse.text
    return dict(reponse.json())


async def lire(client: AsyncClient, equipe: Equipe, identifiant: int) -> dict[str, Any]:
    reponse = await client.get(f"{BASE}/{identifiant}", headers=equipe.h_paul)
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


async def approuver(
    client: AsyncClient, equipe: Equipe, identifiant: int, **champs: Any
) -> dict[str, Any]:
    version = (await lire(client, equipe, identifiant))["version"]
    reponse = await client.post(
        f"{BASE}/{identifiant}/approve",
        headers=equipe.h_paul,
        json={"version": version, **champs},
    )
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


def evenements(pub: dict[str, Any]) -> list[str]:
    return [e["event_code"] for e in pub["events"]]


def evenements_cible(pub: dict[str, Any], reseau: str) -> list[str]:
    cible = next(c for c in pub["targets"] if c["platform_code"] == reseau)
    return [e["event_code"] for e in cible["events"]]


def cible(pub: dict[str, Any], reseau: str) -> dict[str, Any]:
    return next(c for c in pub["targets"] if c["platform_code"] == reseau)


# ---------------------------------------------------------------------------
# Scénario A : parcours sans accroc
# ---------------------------------------------------------------------------


async def test_scenario_a_parcours_sans_accroc(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await creer(client, equipe)
    # 14 oct : création et soumission par Marie.
    assert pub["status_code"] == "pending_review"
    assert evenements(pub) == ["created_submitted"]
    assert pub["author"]["name"] == equipe.marie.nom_affiche
    assert pub["events"][0]["author"]["id_users"] == equipe.marie.id_users
    for reseau in ("facebook", "instagram", "linkedin"):
        assert evenements_cible(pub, reseau) == ["created"]
        evt = cible(pub, reseau)["events"][0]
        assert evt["status_code"] == "awaiting_scheduling"
        assert evt["new_scheduled_at"] is not None
        assert evt["author"]["id_users"] == equipe.marie.id_users

    # Paul approuve : approuvée puis aussitôt programmée, cibles programmées, au nom de Paul.
    pub = await approuver(client, equipe, pub["id_publications"])
    assert pub["status_code"] == "scheduled"
    assert evenements(pub) == ["created_submitted", "approved", "scheduled"]
    assert {e["author"]["id_users"] for e in pub["events"][1:]} == {equipe.paul.id_users}
    for reseau in ("facebook", "instagram", "linkedin"):
        assert evenements_cible(pub, reseau) == ["created", "scheduled"]
        assert cible(pub, reseau)["status_code"] == "scheduled"

    # 20 oct : le planificateur (lot P4) envoie, puis les réseaux répondent : jamais de personne.
    ctx = await cycle_service._charger(
        session, pub["id_publications"], equipe.paul, verrouiller=True
    )
    for c in ctx.cibles:
        cycle_service._ecrire_cible(ctx, c, "sent", "publishing", personne=False)
    cycle_service._ecrire_publication(ctx, "sent", "publishing", personne=False)
    for c in ctx.cibles:
        cycle_service._ecrire_cible(ctx, c, "published", "published", personne=False)
    cycle_service.recalculer_statut(ctx)
    await session.flush()

    fin = await lire(client, equipe, pub["id_publications"])
    assert fin["status_code"] == "published"
    assert evenements(fin)[-2:] == ["sent", "published"]
    sans_personne = [e for e in fin["events"] if e["event_code"] in ("sent", "published")]
    assert sans_personne and all(e["author"] is None for e in sans_personne)
    assert all(e["author"] is not None for e in fin["events"][:3])


# ---------------------------------------------------------------------------
# Scénario B : correction
# ---------------------------------------------------------------------------


async def test_scenario_b_correction(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe, reseaux=("facebook", "linkedin"))
    pid = pub["id_publications"]
    refus = await client.post(
        f"{BASE}/{pid}/request-changes",
        headers=equipe.h_paul,
        json={"comment": "Ajoute l'heure GMT."},
    )
    assert refus.status_code == 200, refus.text
    assert refus.json()["status_code"] == "needs_correction"
    assert refus.json()["events"][-1]["comment"] == "Ajoute l'heure GMT."

    avant = await lire(client, equipe, pid)
    linkedin = cible(avant, "linkedin")["id_publication_targets"]
    # Marie corrige : rien n'est écrit au journal tant qu'elle n'a pas renvoyé.
    nouvelle_date = demain() + timedelta(days=2)
    corrige = await client.patch(
        f"{BASE}/{pid}/targets/{linkedin}",
        headers=equipe.h_marie,
        json={
            "description": "Légende LinkedIn corrigée, 09:00 GMT",
            "scheduled_at": iso(nouvelle_date),
        },
    )
    assert corrige.status_code == 200, corrige.text
    pendant = corrige.json()
    assert evenements(pendant) == evenements(avant)
    assert evenements_cible(pendant, "linkedin") == ["created"]
    assert cible(pendant, "linkedin")["description"].startswith("Légende LinkedIn corrigée")

    # Nouvelle soumission : en un seul instant, `submitted` puis une ligne par chose modifiée.
    renvoi = await client.post(f"{BASE}/{pid}/submit", headers=equipe.h_marie)
    assert renvoi.status_code == 200, renvoi.text
    apres = renvoi.json()
    assert apres["status_code"] == "pending_review"
    assert evenements(apres)[-1] == "submitted"
    assert evenements_cible(apres, "linkedin") == ["created", "description_edited", "rescheduled"]
    assert evenements_cible(apres, "facebook") == ["created"]


# ---------------------------------------------------------------------------
# Scénario C : modification après approbation
# ---------------------------------------------------------------------------


async def test_scenario_c_modification_apres_approbation_par_une_redactrice(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    pid = pub["id_publications"]
    facebook = cible(pub, "facebook")["id_publication_targets"]

    # Marie n'a pas `review` : la publication repart en relecture, les cibles sortent de la file.
    reponse = await client.patch(
        f"{BASE}/{pid}/targets/{facebook}",
        headers=equipe.h_marie,
        json={"description": "Nouvelle légende Facebook"},
    )
    assert reponse.status_code == 200, reponse.text
    modifie = reponse.json()
    assert modifie["status_code"] == "pending_review"
    assert evenements(modifie)[-1] == "content_modified"
    assert evenements_cible(modifie, "facebook") == [
        "created",
        "scheduled",
        "description_edited",
        "unscheduled",
    ]
    assert evenements_cible(modifie, "instagram") == ["created", "scheduled", "unscheduled"]
    assert {c["status_code"] for c in modifie["targets"]} == {"awaiting_scheduling"}
    # La ligne `description_edited` est écrite avec le statut de la cible inchangé.
    edition = next(
        e for e in cible(modifie, "facebook")["events"] if e["event_code"] == "description_edited"
    )
    assert edition["status_code"] == "scheduled"
    assert edition["new_description"] == "Nouvelle légende Facebook"

    # Paul approuve de nouveau.
    reapprouve = await approuver(client, equipe, pid)
    assert reapprouve["status_code"] == "scheduled"
    assert evenements(reapprouve)[-2:] == ["approved", "scheduled"]


async def test_scenario_c_quand_paul_modifie_lui_meme_seule_la_description_est_ecrite(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    facebook = cible(pub, "facebook")["id_publication_targets"]
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}/targets/{facebook}",
        headers=equipe.h_paul,
        json={"description": "Corrigée par Paul"},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["status_code"] == "scheduled"
    assert evenements_cible(corps, "facebook")[-1] == "description_edited"
    assert cible(corps, "facebook")["status_code"] == "scheduled"
    assert evenements(corps) == ["created_submitted", "approved", "scheduled"]


# ---------------------------------------------------------------------------
# Scénario D : échec et relance
# ---------------------------------------------------------------------------


async def test_scenario_d_echec_et_relance(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    pid = pub["id_publications"]

    ctx = await cycle_service._charger(session, pid, equipe.paul, verrouiller=True)
    for c in ctx.cibles:
        cycle_service._ecrire_cible(ctx, c, "sent", "publishing", personne=False)
    cycle_service._ecrire_publication(ctx, "sent", "publishing", personne=False)
    for c in ctx.cibles:
        if c.id_social_accounts == equipe.comptes["linkedin"]:
            cycle_service._ecrire_cible(
                ctx,
                c,
                "failed",
                "failed",
                personne=False,
                erreur={"code": 190, "message": "Jeton expiré"},
            )
        else:
            cycle_service._ecrire_cible(ctx, c, "published", "published", personne=False)
    cycle_service.recalculer_statut(ctx)
    await session.flush()

    echec = await lire(client, equipe, pid)
    assert echec["status_code"] == "partially_published"
    assert cible(echec, "linkedin")["events"][-1]["error"] == {
        "code": 190,
        "message": "Jeton expiré",
    }
    assert "retry" in echec["allowed_actions"]

    # Paul corrige la légende (statut `failed` inchangé), puis relance.
    linkedin = cible(echec, "linkedin")["id_publication_targets"]
    correction = await client.patch(
        f"{BASE}/{pid}/targets/{linkedin}",
        headers=equipe.h_paul,
        json={"description": "Légende LinkedIn corrigée"},
    )
    assert correction.status_code == 200, correction.text
    assert cible(correction.json(), "linkedin")["status_code"] == "failed"
    assert evenements_cible(correction.json(), "linkedin")[-1] == "description_edited"

    relance = await client.post(f"{BASE}/{pid}/targets/{linkedin}/retry", headers=equipe.h_paul)
    assert relance.status_code == 200, relance.text
    relance_corps = relance.json()
    assert relance_corps["status_code"] == "publishing"
    assert evenements_cible(relance_corps, "linkedin")[-1] == "retried"
    assert cible(relance_corps, "linkedin")["status_code"] == "scheduled"
    assert evenements(relance_corps)[-1] == "retried"

    # Dès que la cible est publiée, la publication passe à `published`.
    ctx = await cycle_service._charger(session, pid, equipe.paul, verrouiller=True)
    cible_linkedin = next(c for c in ctx.cibles if c.id_publication_targets == linkedin)
    cycle_service._ecrire_cible(ctx, cible_linkedin, "published", "published", personne=False)
    cycle_service.recalculer_statut(ctx)
    await session.flush()
    assert (await lire(client, equipe, pid))["status_code"] == "published"


# ---------------------------------------------------------------------------
# Résumé du statut d'après les cibles
# ---------------------------------------------------------------------------


async def test_le_statut_d_une_publication_resume_ses_cibles() -> None:
    resume = cycle_service.resume_statut
    assert resume(["scheduled", "scheduled"]) == "scheduled"
    assert resume(["publishing", "scheduled"]) == "publishing"
    assert resume(["published", "scheduled"]) == "publishing"
    assert resume(["published", "published"]) == "published"
    assert resume(["published", "failed"]) == "partially_published"
    assert resume(["failed", "failed"]) == "failed"
    # Les cibles annulées ou retirées ne comptent pas.
    assert resume(["published", "cancelled"]) == "published"
    assert resume(["cancelled", "cancelled"]) is None
    # Une cible pas encore programmée : pas de résumé.
    assert resume(["awaiting_scheduling", "scheduled"]) is None


# ---------------------------------------------------------------------------
# Création, brouillon, soumission
# ---------------------------------------------------------------------------


async def test_un_brouillon_se_modifie_puis_se_soumet(client: AsyncClient, equipe: Equipe) -> None:
    brouillon = await creer(client, equipe, submit=False, reseaux=("facebook",))
    pid = brouillon["id_publications"]
    assert brouillon["status_code"] == "draft"
    assert evenements(brouillon) == ["created"]
    assert evenements_cible(brouillon, "facebook") == []  # pas de journal de cible avant soumission

    change = await client.patch(
        f"{BASE}/{pid}",
        headers=equipe.h_marie,
        json={
            "title": "Nouveau titre",
            "targets": cibles(equipe, "facebook", "linkedin"),
        },
    )
    assert change.status_code == 200, change.text
    assert change.json()["title"] == "Nouveau titre"
    assert {c["platform_code"] for c in change.json()["targets"]} == {"facebook", "linkedin"}

    soumis = await client.post(f"{BASE}/{pid}/submit", headers=equipe.h_marie)
    assert soumis.status_code == 200, soumis.text
    assert soumis.json()["status_code"] == "pending_review"
    assert evenements(soumis.json()) == ["created", "created_submitted"]
    assert evenements_cible(soumis.json(), "linkedin") == ["created"]


async def test_la_soumission_exige_une_date_a_venir_une_legende_et_les_medias(
    client: AsyncClient, equipe: Equipe
) -> None:
    # Sans date = « Publier dès l'approbation » : soumise en relecture, puis programmée immédiatement à l'approbation.
    des_approbation = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "Dès approbation",
            "format_code": "image",
            "media_ids": [equipe.media],
            "targets": [{"id_social_accounts": equipe.comptes["facebook"], "description": "t"}],
            "submit": True,
        },
    )
    assert des_approbation.status_code == 201, des_approbation.text
    pub_immediat = des_approbation.json()
    assert pub_immediat["status_code"] == "pending_review"
    assert pub_immediat["targets"][0]["scheduled_at"] is None
    pub_approuvee = await approuver(client, equipe, pub_immediat["id_publications"])
    assert pub_approuvee["status_code"] == "scheduled"
    assert pub_approuvee["targets"][0]["status_code"] == "scheduled"
    assert pub_approuvee["targets"][0]["scheduled_at"] is not None

    passee = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [equipe.media],
            "targets": cibles(equipe, "facebook", quand=datetime.now(UTC) - timedelta(hours=1)),
            "submit": True,
        },
    )
    assert passee.status_code == 422
    assert "futur" in passee.json()["error"]["message"]

    sans_legende = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [equipe.media],
            "targets": [
                {"id_social_accounts": equipe.comptes["facebook"], "scheduled_at": iso(demain())}
            ],
            "submit": True,
        },
    )
    assert sans_legende.status_code == 422
    assert "légende" in sans_legende.json()["error"]["message"]

    sans_media = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [],
            "targets": cibles(equipe, "facebook"),
            "submit": True,
        },
    )
    assert sans_media.status_code == 422
    assert "média" in sans_media.json()["error"]["message"]
    # Le même contenu reste possible en brouillon.
    brouillon = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [],
            "targets": cibles(equipe, "facebook"),
            "submit": False,
        },
    )
    assert brouillon.status_code == 201


async def test_un_reseau_qui_n_accepte_pas_le_format_est_refuse(
    client: AsyncClient, equipe: Equipe
) -> None:
    reponse = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "text",
            "targets": cibles(equipe, "instagram"),
            "submit": False,
        },
    )
    assert reponse.status_code == 422
    assert reponse.json()["error"]["code"] == "invalid_format"


async def test_un_compte_ne_se_vise_qu_une_fois_et_doit_exister(
    client: AsyncClient, equipe: Equipe
) -> None:
    deux_fois = cibles(equipe, "facebook", "facebook")
    reponse = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={"title": "x", "format_code": "text", "targets": deux_fois},
    )
    assert reponse.status_code == 422
    inconnu = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "text",
            "targets": [{"id_social_accounts": 999999, "description": "t"}],
        },
    )
    assert inconnu.status_code == 422


async def test_les_medias_respectent_le_format(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    video = Media(
        storage_key="essai/clip.mp4",
        file_type="video/mp4",
        source="upload",
        display_name="clip.mp4",
        size_bytes=4096,
    )
    session.add(video)
    await session.flush()
    mauvais_genre = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [video.id_media],
            "targets": cibles(equipe, "facebook"),
        },
    )
    assert mauvais_genre.status_code == 422
    trop = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [equipe.media, video.id_media],
            "targets": cibles(equipe, "facebook"),
        },
    )
    assert trop.status_code == 422
    inexistant = await client.post(
        BASE,
        headers=equipe.h_marie,
        json={
            "title": "x",
            "format_code": "image",
            "media_ids": [999999],
            "targets": cibles(equipe, "facebook"),
        },
    )
    assert inexistant.status_code == 422
    assert inexistant.json()["error"]["code"] == "media_not_found"


# ---------------------------------------------------------------------------
# Droits
# ---------------------------------------------------------------------------


async def test_chaque_geste_demande_son_droit(client: AsyncClient, equipe: Equipe) -> None:
    sans_droit = await client.post(
        BASE,
        headers=equipe.h_zoe,
        json={"title": "x", "format_code": "text", "targets": cibles(equipe, "facebook")},
    )
    assert sans_droit.status_code == 403
    lectrice = await client.post(
        BASE,
        headers=equipe.h_lea,
        json={"title": "x", "format_code": "text", "targets": cibles(equipe, "facebook")},
    )
    assert lectrice.status_code == 403

    pub = await creer(client, equipe)
    pid = pub["id_publications"]
    # Marie n'approuve ni ne demande de correction : elle n'a pas `review`.
    assert (
        await client.post(
            f"{BASE}/{pid}/approve", headers=equipe.h_marie, json={"version": pub["version"]}
        )
    ).status_code == 403
    assert (
        await client.post(
            f"{BASE}/{pid}/request-changes", headers=equipe.h_marie, json={"comment": "x"}
        )
    ).status_code == 403
    # Léa lit, sans plus.
    assert (await client.get(f"{BASE}/{pid}", headers=equipe.h_lea)).status_code == 200
    assert (
        await client.patch(
            f"{BASE}/{pid}/targets/{pub['targets'][0]['id_publication_targets']}",
            headers=equipe.h_lea,
            json={"description": "x"},
        )
    ).status_code == 403
    # Zoé ne lit pas une publication qui n'est pas la sienne.
    assert (await client.get(f"{BASE}/{pid}", headers=equipe.h_zoe)).status_code == 403
    # Seule l'auteure soumet et modifie le contenu.
    assert (await client.post(f"{BASE}/{pid}/submit", headers=equipe.h_paul)).status_code == 403


async def test_on_n_approuve_pas_la_sienne_sans_le_droit(
    client: AsyncClient,
    equipe: Equipe,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    auto = await fabrique_utilisateur(
        droits=["read_publications", "create_publications", "review_publications"]
    )
    h_auto = entete(await connexion(auto.email))
    pub = (
        await client.post(
            BASE,
            headers=h_auto,
            json={
                "title": "La mienne",
                "format_code": "image",
                "media_ids": [equipe.media],
                "targets": cibles(equipe, "facebook"),
                "submit": True,
            },
        )
    ).json()
    refus = await client.post(
        f"{BASE}/{pub['id_publications']}/approve", headers=h_auto, json={"version": pub["version"]}
    )
    assert refus.status_code == 403
    assert "approve" not in pub["allowed_actions"]


async def test_avec_le_droit_de_valider_les_siennes_on_s_approuve(
    client: AsyncClient,
    equipe: Equipe,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    auto = await fabrique_utilisateur(
        droits=[
            "read_publications",
            "create_publications",
            "review_publications",
            "validate_own_publications",
        ]
    )
    h_auto = entete(await connexion(auto.email))
    pub = (
        await client.post(
            BASE,
            headers=h_auto,
            json={
                "title": "La mienne",
                "format_code": "image",
                "media_ids": [equipe.media],
                "targets": cibles(equipe, "facebook"),
                "submit": True,
            },
        )
    ).json()
    assert "approve" in pub["allowed_actions"]
    ok = await client.post(
        f"{BASE}/{pub['id_publications']}/approve", headers=h_auto, json={"version": pub["version"]}
    )
    assert ok.status_code == 200
    assert ok.json()["status_code"] == "scheduled"


# ---------------------------------------------------------------------------
# Approbation : verrou optimiste, date passée, programmation à la main
# ---------------------------------------------------------------------------


async def test_une_version_perimee_est_refusee(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    pid = pub["id_publications"]
    lue = (await lire(client, equipe, pid))["version"]
    # Marie corrige pendant que Paul relit : le journal bouge, la version aussi.
    facebook = cible(pub, "facebook")["id_publication_targets"]
    await client.patch(
        f"{BASE}/{pid}/targets/{facebook}", headers=equipe.h_marie, json={"description": "Changée"}
    )
    refus = await client.post(f"{BASE}/{pid}/approve", headers=equipe.h_paul, json={"version": lue})
    assert refus.status_code == 409
    assert "périmée" in refus.json()["error"]["message"]
    # Avec la version à jour, l'approbation passe.
    assert (await approuver(client, equipe, pid))["status_code"] == "scheduled"


async def test_une_date_passee_a_l_approbation_laisse_la_publication_approuvee(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    pid = pub["id_publications"]
    # La date passe pendant la relecture.
    ctx = await cycle_service._charger(session, pid, equipe.paul, verrouiller=True)
    ctx.cibles[0].current_scheduled_at_denormalized = datetime.now(UTC) - timedelta(minutes=5)
    await session.flush()

    approuvee = await approuver(client, equipe, pid)
    assert approuvee["status_code"] == "approved"
    assert cible(approuvee, "facebook")["status_code"] == "awaiting_scheduling"
    assert "schedule" in approuvee["allowed_actions"]

    # Une personne qui publie la programme à la main : événement `scheduled`, pas `rescheduled`.
    programmee = await client.post(
        f"{BASE}/{pid}/schedule", headers=equipe.h_paul, json={"scheduled_at": iso(demain())}
    )
    assert programmee.status_code == 200, programmee.text
    assert programmee.json()["status_code"] == "scheduled"
    assert evenements_cible(programmee.json(), "facebook")[-1] == "scheduled"
    assert evenements(programmee.json())[-1] == "scheduled"


async def test_programmer_demande_le_droit_de_publier(client: AsyncClient, equipe: Equipe) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    assert (
        await client.post(
            f"{BASE}/{pub['id_publications']}/schedule", headers=equipe.h_marie, json={}
        )
    ).status_code == 403
    # Déjà programmée : rien à programmer.
    assert (
        await client.post(
            f"{BASE}/{pub['id_publications']}/schedule", headers=equipe.h_paul, json={}
        )
    ).status_code == 409


# ---------------------------------------------------------------------------
# Modifier selon l'étape
# ---------------------------------------------------------------------------


async def test_en_relecture_l_auteure_change_legende_et_date_avec_journal(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    facebook = cible(pub, "facebook")["id_publication_targets"]
    nouvelle = demain() + timedelta(days=1)
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}/targets/{facebook}",
        headers=equipe.h_marie,
        json={"description": "Retouchée", "scheduled_at": iso(nouvelle)},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["status_code"] == "pending_review"
    assert evenements_cible(corps, "facebook") == ["created", "description_edited", "rescheduled"]
    # Médias, format et comptes sont verrouillés.
    verrou = await client.patch(
        f"{BASE}/{pub['id_publications']}", headers=equipe.h_marie, json={"title": "Autre"}
    )
    assert verrou.status_code == 409


async def test_reprogrammer_demande_le_droit_de_publier_et_garde_le_statut(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    pid = pub["id_publications"]
    instagram = cible(pub, "instagram")["id_publication_targets"]
    nouvelle = iso(demain() + timedelta(days=3))
    refus = await client.patch(
        f"{BASE}/{pid}/targets/{instagram}", headers=equipe.h_marie, json={"scheduled_at": nouvelle}
    )
    assert refus.status_code == 403
    ok = await client.patch(
        f"{BASE}/{pid}/targets/{instagram}", headers=equipe.h_paul, json={"scheduled_at": nouvelle}
    )
    assert ok.status_code == 200, ok.text
    corps = ok.json()
    assert corps["status_code"] == "scheduled"
    assert cible(corps, "instagram")["status_code"] == "scheduled"
    assert evenements_cible(corps, "instagram")[-1] == "rescheduled"
    # Une date passée, ou effacée, est refusée.
    passee = await client.patch(
        f"{BASE}/{pid}/targets/{instagram}",
        headers=equipe.h_paul,
        json={"scheduled_at": iso(datetime.now(UTC) - timedelta(hours=1))},
    )
    assert passee.status_code == 422
    efface = await client.patch(
        f"{BASE}/{pid}/targets/{instagram}", headers=equipe.h_paul, json={"scheduled_at": None}
    )
    assert efface.status_code == 422


async def test_la_legende_d_une_cible_publiee_se_corrige_sur_le_reseau(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await approuver(
        client, equipe, (await creer(client, equipe, reseaux=("facebook",)))["id_publications"]
    )
    pid = pub["id_publications"]
    ctx = await cycle_service._charger(session, pid, equipe.paul, verrouiller=True)
    cycle_service._ecrire_cible(ctx, ctx.cibles[0], "sent", "publishing", personne=False)
    cycle_service._ecrire_publication(ctx, "sent", "publishing", personne=False)
    cycle_service._ecrire_cible(ctx, ctx.cibles[0], "published", "published", personne=False)
    cycle_service.recalculer_statut(ctx)
    await session.flush()

    facebook = cible(await lire(client, equipe, pid), "facebook")["id_publication_targets"]
    refus = await client.patch(
        f"{BASE}/{pid}/targets/{facebook}", headers=equipe.h_marie, json={"description": "x"}
    )
    assert refus.status_code == 403
    ok = await client.patch(
        f"{BASE}/{pid}/targets/{facebook}",
        headers=equipe.h_paul,
        json={"description": "Corrigée sur le réseau"},
    )
    assert ok.status_code == 200, ok.text
    corps = ok.json()
    assert corps["status_code"] == "published"
    assert cible(corps, "facebook")["status_code"] == "published"
    assert evenements_cible(corps, "facebook")[-1] == "description_edited_on_platform"
    # Aucune ligne côté publication.
    assert evenements(corps)[-1] == "published"


async def test_un_envoi_en_cours_verrouille_tout(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await approuver(
        client, equipe, (await creer(client, equipe, reseaux=("facebook",)))["id_publications"]
    )
    pid = pub["id_publications"]
    ctx = await cycle_service._charger(session, pid, equipe.paul, verrouiller=True)
    cycle_service._ecrire_cible(ctx, ctx.cibles[0], "sent", "publishing", personne=False)
    cycle_service._ecrire_publication(ctx, "sent", "publishing", personne=False)
    await session.flush()
    facebook = cible(await lire(client, equipe, pid), "facebook")["id_publication_targets"]
    modif = await client.patch(
        f"{BASE}/{pid}/targets/{facebook}", headers=equipe.h_paul, json={"description": "x"}
    )
    assert modif.status_code == 409
    annule = await client.post(f"{BASE}/{pid}/cancel", headers=equipe.h_paul)
    assert annule.status_code == 409


# ---------------------------------------------------------------------------
# Annulation avant envoi
# ---------------------------------------------------------------------------


async def test_l_auteure_retire_sa_soumission(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe)
    pid = pub["id_publications"]
    reponse = await client.post(
        f"{BASE}/{pid}/cancel", headers=equipe.h_marie, json={"comment": "Mauvaise date"}
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["status_code"] == "cancelled"
    assert {c["status_code"] for c in corps["targets"]} == {"cancelled"}
    # Chaque cible a sa ligne, au nom de Marie, avec le motif.
    for reseau in ("facebook", "instagram", "linkedin"):
        derniere = cible(corps, reseau)["events"][-1]
        assert derniere["event_code"] == "cancelled"
        assert derniere["author"]["id_users"] == equipe.marie.id_users
        assert derniere["comment"] == "Mauvaise date"
    assert evenements(corps)[-1] == "cancelled"
    # Définitif.
    assert (await client.post(f"{BASE}/{pid}/cancel", headers=equipe.h_marie)).status_code == 409


async def test_apres_l_approbation_seule_une_personne_qui_publie_annule(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    pid = pub["id_publications"]
    assert (await client.post(f"{BASE}/{pid}/cancel", headers=equipe.h_marie)).status_code == 403
    ok = await client.post(f"{BASE}/{pid}/cancel", headers=equipe.h_paul)
    assert ok.status_code == 200
    assert ok.json()["status_code"] == "cancelled"
    # L'auteure est prévenue qu'on a annulé sa publication.
    notifications = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()
    assert any(n["notification_type"] == "PUBLICATION_ANNULEE" for n in notifications["items"])


async def test_annuler_les_cibles_une_a_une_annule_la_publication(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await approuver(
        client,
        equipe,
        (await creer(client, equipe, reseaux=("facebook", "linkedin")))["id_publications"],
    )
    pid = pub["id_publications"]
    fb = cible(pub, "facebook")["id_publication_targets"]
    li = cible(pub, "linkedin")["id_publication_targets"]
    premiere = await client.post(f"{BASE}/{pid}/targets/{fb}/cancel", headers=equipe.h_paul)
    assert premiere.status_code == 200, premiere.text
    assert premiere.json()["status_code"] == "scheduled"  # il reste LinkedIn
    assert cible(premiere.json(), "facebook")["status_code"] == "cancelled"
    seconde = await client.post(f"{BASE}/{pid}/targets/{li}/cancel", headers=equipe.h_paul)
    assert seconde.status_code == 200
    assert seconde.json()["status_code"] == "cancelled"
    assert evenements(seconde.json())[-1] == "cancelled"


async def test_une_cible_en_echec_ne_s_annule_pas(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await approuver(
        client, equipe, (await creer(client, equipe, reseaux=("facebook",)))["id_publications"]
    )
    pid = pub["id_publications"]
    ctx = await cycle_service._charger(session, pid, equipe.paul, verrouiller=True)
    cycle_service._ecrire_cible(ctx, ctx.cibles[0], "sent", "publishing", personne=False)
    cycle_service._ecrire_publication(ctx, "sent", "publishing", personne=False)
    cycle_service._ecrire_cible(ctx, ctx.cibles[0], "failed", "failed", personne=False)
    cycle_service.recalculer_statut(ctx)
    await session.flush()
    facebook = cible(await lire(client, equipe, pid), "facebook")["id_publication_targets"]
    refus = await client.post(f"{BASE}/{pid}/targets/{facebook}/cancel", headers=equipe.h_paul)
    assert refus.status_code == 409
    # Seule une cible en échec se relance, et seulement avec le droit de publier.
    assert (
        await client.post(f"{BASE}/{pid}/targets/{facebook}/retry", headers=equipe.h_marie)
    ).status_code == 403


async def test_relancer_une_cible_qui_n_a_pas_echoue_est_refuse(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await approuver(client, equipe, (await creer(client, equipe))["id_publications"])
    facebook = cible(pub, "facebook")["id_publication_targets"]
    refus = await client.post(
        f"{BASE}/{pub['id_publications']}/targets/{facebook}/retry", headers=equipe.h_paul
    )
    assert refus.status_code == 409


# ---------------------------------------------------------------------------
# Correction : comptes retirés, journal
# ---------------------------------------------------------------------------


async def test_un_compte_retire_pendant_la_correction_est_annule(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe)
    pid = pub["id_publications"]
    await client.post(
        f"{BASE}/{pid}/request-changes", headers=equipe.h_paul, json={"comment": "Sans LinkedIn."}
    )
    retire = await client.patch(
        f"{BASE}/{pid}",
        headers=equipe.h_marie,
        json={"targets": cibles(equipe, "facebook", "instagram")},
    )
    assert retire.status_code == 200, retire.text
    assert cible(retire.json(), "linkedin")["status_code"] == "cancelled"
    assert evenements_cible(retire.json(), "linkedin")[-1] == "cancelled"
    assert set(retire.json()["platform_codes"]) == {"facebook", "instagram"}
    # La nouvelle soumission ne porte plus que les deux autres comptes.
    renvoi = await client.post(f"{BASE}/{pid}/submit", headers=equipe.h_marie)
    assert renvoi.status_code == 200
    assert evenements_cible(renvoi.json(), "linkedin")[-1] == "cancelled"


# ---------------------------------------------------------------------------
# Notifications, commentaires, lecture
# ---------------------------------------------------------------------------


async def test_les_notifications_suivent_le_cycle(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    pid = pub["id_publications"]

    async def types(headers: dict[str, str]) -> list[str]:
        corps = (await client.get("/api/v1/notifications", headers=headers)).json()
        return [n["notification_type"] for n in corps["items"]]

    # La demande de validation va à Paul, pas à Marie, et son lien ouvre le nouvel écran.
    assert "PUBLICATION_A_VALIDER" in await types(equipe.h_paul)
    chez_paul = (await client.get("/api/v1/notifications", headers=equipe.h_paul)).json()["items"]
    assert any(n["action_url"] == f"/publications/cycle/{pid}" for n in chez_paul)
    assert "PUBLICATION_A_VALIDER" not in await types(equipe.h_marie)
    # Léa et Zoé ne relisent pas : rien pour elles.
    assert await types(equipe.h_lea) == []

    await client.post(
        f"{BASE}/{pid}/request-changes", headers=equipe.h_paul, json={"comment": "Reprends."}
    )
    assert "PUBLICATION_A_CORRIGER" in await types(equipe.h_marie)

    await client.post(f"{BASE}/{pid}/submit", headers=equipe.h_marie)
    await approuver(client, equipe, pid)
    assert "PUBLICATION_APPROUVEE" in await types(equipe.h_marie)


async def test_une_legende_changee_apres_approbation_redemande_la_relecture(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    pid = pub["id_publications"]
    await approuver(client, equipe, pid)
    cible_ = pub["targets"][0]["id_publication_targets"]

    reponse = await client.patch(
        f"{BASE}/{pid}/targets/{cible_}",
        headers=equipe.h_marie,
        json={"description": "Nouvelle légende"},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["status_code"] == "pending_review"
    chez_paul = (await client.get("/api/v1/notifications", headers=equipe.h_paul)).json()["items"]
    demandes = [n for n in chez_paul if n["notification_type"] == "PUBLICATION_A_VALIDER"]
    # La première demande est soldée, la nouvelle attend.
    assert sorted(n["is_read"] for n in demandes) == [False, True]


async def test_un_commentaire_ne_change_pas_le_statut(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    reponse = await client.post(
        f"{BASE}/{pub['id_publications']}/comments",
        headers=equipe.h_lea,
        json={"comment": "Joli visuel !"},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["status_code"] == "pending_review"
    assert evenements(corps)[-1] == "comment"
    assert corps["events"][-1]["comment"] == "Joli visuel !"
    assert (
        await client.post(
            f"{BASE}/{pub['id_publications']}/comments", headers=equipe.h_zoe, json={"comment": "x"}
        )
    ).status_code == 403
    vide = await client.post(
        f"{BASE}/{pub['id_publications']}/comments", headers=equipe.h_lea, json={"comment": ""}
    )
    assert vide.status_code == 422


async def test_la_fiche_donne_l_adresse_des_medias(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    vue = await lire(client, equipe, pub["id_publications"])
    assert vue["media"][0]["url"] is not None
    assert vue["media"][0]["url"].endswith("essai/logo.png")


async def test_les_gestes_annonces_dependent_du_role_et_de_l_etape(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe, submit=False, reseaux=("facebook",))
    pid = pub["id_publications"]
    assert set(pub["allowed_actions"]) == {"comment", "edit", "submit", "cancel"}
    lu_par_paul = await lire(client, equipe, pid)
    assert "edit" not in lu_par_paul["allowed_actions"]
    assert "cancel" in lu_par_paul["allowed_actions"]  # qui publie annule jusqu'à l'envoi

    soumise = (await client.post(f"{BASE}/{pid}/submit", headers=equipe.h_marie)).json()
    assert set(soumise["allowed_actions"]) == {"comment", "edit_targets", "cancel"}
    paul = (await lire(client, equipe, pid))["allowed_actions"]
    assert {"approve", "reject", "request_changes", "comment", "cancel"} == set(paul)


async def test_la_liste_se_filtre_et_respecte_le_droit_de_lire(
    client: AsyncClient, equipe: Equipe
) -> None:
    await creer(client, equipe, submit=False, reseaux=("facebook",), title="Brouillon")
    await creer(client, equipe, reseaux=("facebook",), title="Soumise")
    toutes = (await client.get(BASE, headers=equipe.h_paul)).json()
    assert toutes["total"] == 2
    assert [p["title"] for p in toutes["items"]] == ["Soumise", "Brouillon"]
    en_relecture = (await client.get(f"{BASE}?status=pending_review", headers=equipe.h_paul)).json()
    assert [p["title"] for p in en_relecture["items"]] == ["Soumise"]
    assert en_relecture["items"][0]["platform_codes"] == ["facebook"]
    assert en_relecture["items"][0]["first_scheduled_at"] is not None
    # Zoé n'a pas le droit de lire : elle ne voit que les siennes (aucune).
    assert (await client.get(BASE, headers=equipe.h_zoe)).json()["total"] == 0
    # Marie lit et voit les siennes.
    assert (await client.get(f"{BASE}?mine=true", headers=equipe.h_marie)).json()["total"] == 2


async def test_une_publication_inconnue_est_introuvable(
    client: AsyncClient, equipe: Equipe
) -> None:
    assert (await client.get(f"{BASE}/999999", headers=equipe.h_paul)).status_code == 404
    assert (await client.post(f"{BASE}/999999/cancel", headers=equipe.h_paul)).status_code == 404


# ---------------------------------------------------------------------------
# Liste générale, statistiques : le nouveau cycle y figure (lot P3b)
# ---------------------------------------------------------------------------


async def test_la_liste_generale_montre_les_publications_du_cycle(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook", "instagram"))
    reponse = await client.get("/api/v1/publications?source=cycle", headers=equipe.h_paul)
    assert reponse.status_code == 200, reponse.text
    lignes = reponse.json()["items"]
    assert len(lignes) == 1
    ligne = lignes[0]
    assert ligne["id_publications"] == pub["id_publications"]
    assert ligne["source"] == "cycle"
    assert ligne["status_code"] == "review"  # le vocabulaire que la liste connaît
    assert set(ligne["platform_codes"]) == {"facebook", "instagram"}
    assert ligne["author_name"] == equipe.marie.nom_affiche
    assert ligne["caption"].startswith("Légende facebook")
    assert ligne["hashtags"] == ["#IA"]
    assert ligne["scheduled_at"] is not None
    # L'aperçu : le premier visuel, en adresse lisible, sans exposer la clé de stockage.
    assert ligne["media_url"].endswith("essai/logo.png")
    assert ligne["thumbnail_url"] == ligne["media_url"]
    assert "media_storage_key" not in ligne

    await approuver(client, equipe, pub["id_publications"])
    apres = (await client.get("/api/v1/publications?source=cycle", headers=equipe.h_paul)).json()
    assert apres["items"][0]["status_code"] == "scheduled"


async def test_une_publication_annulee_est_masquee_puis_retrouvee(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    await client.post(f"{BASE}/{pub['id_publications']}/cancel", headers=equipe.h_marie)
    defaut = (await client.get("/api/v1/publications?source=cycle", headers=equipe.h_paul)).json()
    assert defaut["total"] == 0
    avec = (
        await client.get(
            "/api/v1/publications?source=cycle&include_withdrawn=true", headers=equipe.h_paul
        )
    ).json()
    assert [i["status_code"] for i in avec["items"]] == ["withdrawn"]
    # Annulée, elle garde les réseaux et la légende qu'elle visait : on la retrouve.
    assert avec["items"][0]["platform_codes"] == ["facebook"]
    assert avec["items"][0]["caption"].startswith("Légende facebook")
    cherchee = (
        await client.get(
            "/api/v1/publications?include_withdrawn=true&network=facebook&q=Légende",
            headers=equipe.h_paul,
        )
    ).json()
    assert cherchee["total"] == 1


async def test_les_statistiques_comptent_le_cycle(client: AsyncClient, equipe: Equipe) -> None:
    await creer(client, equipe, reseaux=("facebook", "instagram"))
    stats = (await client.get("/api/v1/publications/stats", headers=equipe.h_paul)).json()
    assert stats["by_source"]["cycle"] == 1
    assert stats["by_status"]["review"] == 1
    assert stats["by_network"]["facebook"] == 1
    assert stats["by_network"]["instagram"] == 1


async def test_un_post_rattache_a_une_cible_ne_compte_qu_une_fois(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    from app.modules.publications.models_cibles import PublicationTarget
    from app.modules.social_accounts.models import SocialPost

    pub = await creer(client, equipe, reseaux=("facebook",))
    libre = SocialPost(id_social_accounts=equipe.comptes["facebook"], post_external_id="libre")
    rattache = SocialPost(id_social_accounts=equipe.comptes["facebook"], post_external_id="lie")
    session.add_all([libre, rattache])
    await session.flush()
    cible_pub = (
        await session.execute(
            select(PublicationTarget).where(
                PublicationTarget.id_publications == pub["id_publications"]
            )
        )
    ).scalar_one()
    rattache.view_count = 120
    rattache.reaction_count = 15
    rattache.comment_count = 3
    rattache.share_count = 2
    cible_pub.id_social_posts = rattache.id_social_posts
    await session.flush()

    importes = (
        await client.get("/api/v1/publications?source=platform", headers=equipe.h_paul)
    ).json()
    assert [i["social_post_id"] for i in importes["items"]] == [libre.id_social_posts]

    # Les mesures du post rattaché restent dans la ligne du cycle et dans les statistiques.
    ligne = (await client.get("/api/v1/publications?source=cycle", headers=equipe.h_paul)).json()[
        "items"
    ][0]
    assert (ligne["view_count"], ligne["reaction_count"]) == (120, 15)
    assert (ligne["comment_count"], ligne["share_count"]) == (3, 2)
    stats = (await client.get("/api/v1/publications/stats", headers=equipe.h_paul)).json()
    assert stats["total_views"] == 120
    assert stats["total_reactions"] == 15


# ---------------------------------------------------------------------------
# Refus (lot P6)
# ---------------------------------------------------------------------------


async def test_un_refus_est_definitif_et_previent_l_auteure(
    client: AsyncClient, equipe: Equipe
) -> None:
    pub = await creer(client, equipe, reseaux=("facebook", "linkedin"))
    pid = pub["id_publications"]
    assert "reject" in (await lire(client, equipe, pid))["allowed_actions"]
    reponse = await client.post(
        f"{BASE}/{pid}/reject", headers=equipe.h_paul, json={"comment": "Hors ligne éditoriale."}
    )
    assert reponse.status_code == 200, reponse.text
    refusee = reponse.json()
    assert refusee["status_code"] == "rejected"
    assert refusee["status_label"] == "Refusée"
    assert {c["status_code"] for c in refusee["targets"]} == {"cancelled"}
    assert evenements(refusee)[-1] == "rejected"
    assert refusee["events"][-1]["comment"] == "Hors ligne éditoriale."
    # Définitif : ni soumission, ni approbation, ni modification, ni annulation.
    for geste, corps in (
        ("submit", None),
        ("approve", {"version": refusee["version"]}),
        ("cancel", None),
    ):
        suite = await client.post(f"{BASE}/{pid}/{geste}", headers=equipe.h_paul, json=corps)
        assert suite.status_code in (403, 409), (geste, suite.text)
    modif = await client.patch(
        f"{BASE}/{pid}", headers=equipe.h_marie, json={"title": "Autre titre"}
    )
    assert modif.status_code == 409
    # L'auteure est prévenue, avec le motif.
    recues = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()["items"]
    refus = [n for n in recues if n["notification_type"] == "PUBLICATION_REFUSEE"]
    assert refus and "Hors ligne éditoriale." in refus[0]["body"]


async def test_refuser_demande_un_motif_et_le_droit(client: AsyncClient, equipe: Equipe) -> None:
    pub = await creer(client, equipe, reseaux=("facebook",))
    url = f"{BASE}/{pub['id_publications']}/reject"
    assert (
        await client.post(url, headers=equipe.h_marie, json={"comment": "x"})
    ).status_code == 403
    assert (
        await client.post(url, headers=equipe.h_paul, json={"comment": "  "})
    ).status_code == 422
    brouillon = await creer(client, equipe, submit=False, reseaux=("facebook",))
    trop_tot = await client.post(
        f"{BASE}/{brouillon['id_publications']}/reject",
        headers=equipe.h_paul,
        json={"comment": "x"},
    )
    assert trop_tot.status_code == 409


# --- W3 : rattacher une publication à un webinaire --------------------------


@pytest.fixture
async def h_webinaires(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> dict[str, str]:
    personne = await fabrique_utilisateur(droits=["manage_webinars"])
    return entete(await connexion(personne.email))


async def _webinaire(client: AsyncClient, entetes: dict[str, str]) -> int:
    reponse = await client.post(
        "/api/v1/webinars",
        headers=entetes,
        json={
            "title": "Atelier IA",
            "starts_at": iso(datetime.now(UTC) + timedelta(days=10)),
            "link_mode": "manual",
        },
    )
    assert reponse.status_code == 201, reponse.text
    return int(reponse.json()["id_webinars"])


async def test_une_publication_se_rattache_a_un_webinaire_avec_son_role(
    client: AsyncClient, equipe: Equipe, h_webinaires: dict[str, str]
) -> None:
    webinaire = await _webinaire(client, h_webinaires)
    pub = await creer(client, equipe, id_webinars=webinaire, webinar_role_code="promotion")

    fiche = (await client.get(f"/api/v1/webinars/{webinaire}", headers=h_webinaires)).json()
    [lien] = fiche["publication_links"]
    assert lien["id_publications"] == pub["id_publications"]
    assert lien["type_code"] == "promotion"
    assert lien["label"] == "Masterclass IA"
    assert lien["publication_status_label"]
    assert lien["url"] is None  # pas encore parue sur un réseau

    encore = await client.post(
        f"/api/v1/webinars/{webinaire}/publication-links",
        headers=h_webinaires,
        json={"type_code": "other", "id_publications": pub["id_publications"]},
    )
    assert encore.status_code == 409, encore.text


async def test_le_lien_exige_un_role_et_une_cible_unique(
    client: AsyncClient, equipe: Equipe, h_webinaires: dict[str, str]
) -> None:
    webinaire = await _webinaire(client, h_webinaires)
    base = {
        "title": "Sans rôle",
        "format_code": "image",
        "media_ids": [equipe.media],
        "targets": cibles(equipe, "facebook"),
    }
    for champs, code in (
        ({"id_webinars": webinaire}, 422),
        ({"webinar_role_code": "promotion"}, 422),
        ({"id_webinars": webinaire, "webinar_role_code": "summary"}, 409),
    ):
        reponse = await client.post(BASE, headers=equipe.h_marie, json={**base, **champs})
        assert reponse.status_code == code, reponse.text

    deux_cibles = await client.post(
        f"/api/v1/webinars/{webinaire}/publication-links",
        headers=h_webinaires,
        json={"type_code": "other", "url": "https://exemple.fr/post", "id_publications": 1},
    )
    assert deux_cibles.status_code == 422, deux_cibles.text
    inconnue = await client.post(
        f"/api/v1/webinars/{webinaire}/publication-links",
        headers=h_webinaires,
        json={"type_code": "other", "id_publications": 999999},
    )
    assert inconnue.status_code == 422, inconnue.text
