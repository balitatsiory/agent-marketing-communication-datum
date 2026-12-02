"""Publications : droits, statuts, date, médias, retrait, webinaire, envoi (PUB-1 à PUB-10)."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import encrypt_token
from app.modules.media.models import Media
from app.modules.platforms.models import SocialPlatform
from app.modules.publications.connectors import (
    ConnecteurFacebook,
    DemandeEnvoi,
    EnvoiError,
    MediaAEnvoyer,
    ResultatEnvoi,
)
from app.modules.publications.dispatcher import envoyer_les_dues, envoyer_une
from app.modules.publications.models import Publication
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
)
from app.modules.webinars.models import WebinarPublicationLink
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/publications"


def demain() -> str:
    return (datetime.now(UTC) + timedelta(days=1)).isoformat()


@dataclass
class Acteurs:
    """Les profils d'une équipe : chacun avec ses droits et ses en-têtes."""

    autrice: Any
    relectrice: Any
    programmeuse: Any
    sans_droit: Any
    h_autrice: dict[str, str]
    h_relectrice: dict[str, str]
    h_programmeuse: dict[str, str]
    h_sans_droit: dict[str, str]


@pytest.fixture
async def acteurs(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Acteurs:
    autrice = await fabrique_utilisateur(droits=["read_publications", "create_publications"])
    relectrice = await fabrique_utilisateur(droits=["read_publications", "review_publications"])
    programmeuse = await fabrique_utilisateur(droits=["read_publications", "publish_publications"])
    sans_droit = await fabrique_utilisateur()
    return Acteurs(
        autrice,
        relectrice,
        programmeuse,
        sans_droit,
        entete(await connexion(autrice.email)),
        entete(await connexion(relectrice.email)),
        entete(await connexion(programmeuse.email)),
        entete(await connexion(sans_droit.email)),
    )


async def creer(client: AsyncClient, headers: dict[str, str], **champs: Any) -> dict[str, Any]:
    corps: dict[str, Any] = {
        "title": "Masterclass IA",
        "caption": "Rejoignez-nous ! #IA",
        "format_code": "text",
        "platform_codes": ["facebook"],
        "scheduled_at": demain(),
        "submit_for_validation": False,
    }
    corps.update(champs)
    reponse = await client.post(BASE, headers=headers, json=corps)
    assert reponse.status_code == 201, reponse.text
    return dict(reponse.json())


async def approuvee(client: AsyncClient, acteurs: Acteurs, **champs: Any) -> dict[str, Any]:
    """Une publication créée par l'autrice puis approuvée par la relectrice."""
    pub = await creer(client, acteurs.h_autrice, submit_for_validation=True, **champs)
    reponse = await client.post(
        f"{BASE}/{pub['id_publications']}/approve", headers=acteurs.h_relectrice, json={}
    )
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


async def media(session: AsyncSession, nom: str = "logo.png") -> Media:
    ligne = Media(
        storage_key=f"essai/{nom}",
        file_type="image/png",
        source="upload",
        display_name=nom,
        size_bytes=2048,
        width=10,
        height=10,
    )
    session.add(ligne)
    await session.flush()
    return ligne


# ---------------------------------------------------------------------------
# PUB-1 : droits
# ---------------------------------------------------------------------------


async def test_sans_droit_aucune_ecriture(client: AsyncClient, acteurs: Acteurs) -> None:
    pub = await creer(client, acteurs.h_autrice, submit_for_validation=True)
    cible = f"{BASE}/{pub['id_publications']}"
    appels = [
        ("post", BASE, {"title": "x", "platform_codes": ["facebook"]}),
        ("patch", cible, {"title": "autre"}),
        ("post", f"{cible}/submit", {}),
        ("post", f"{cible}/request-changes", {"comment": "non"}),
        ("post", f"{cible}/comments", {"comment": "salut"}),
        ("post", f"{cible}/approve", {}),
        ("post", f"{cible}/withdraw", {}),
        ("post", f"{cible}/retry", {}),
        ("post", f"{BASE}/import", {}),
        ("get", f"{BASE}/options", None),
    ]
    for methode, url, corps in appels:
        reponse = await client.request(methode, url, headers=acteurs.h_sans_droit, json=corps)
        assert reponse.status_code == 403, (methode, url, reponse.text)
        assert reponse.json()["error"]["code"] == "permission_denied"


async def test_chaque_droit_ouvre_son_geste(client: AsyncClient, acteurs: Acteurs) -> None:
    # Rédiger ne permet pas de relire ; relire ne permet pas de rédiger.
    refus = await client.post(
        BASE,
        headers=acteurs.h_relectrice,
        json={"title": "x", "platform_codes": ["facebook"]},
    )
    assert refus.status_code == 403
    pub = await creer(client, acteurs.h_autrice, submit_for_validation=True)
    refus = await client.post(
        f"{BASE}/{pub['id_publications']}/approve", headers=acteurs.h_autrice, json={}
    )
    assert refus.status_code == 403
    # La lecture reste ouverte à tout compte connecté.
    assert (await client.get(BASE, headers=acteurs.h_sans_droit)).status_code == 200
    assert (
        await client.get(f"{BASE}/{pub['id_publications']}", headers=acteurs.h_sans_droit)
    ).status_code == 200


async def test_on_n_approuve_pas_la_sienne_sans_le_droit(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    seule = await fabrique_utilisateur(
        droits=["read_publications", "create_publications", "review_publications"]
    )
    h_seule = entete(await connexion(seule.email))
    pub = await creer(client, h_seule, submit_for_validation=True)
    cible = f"{BASE}/{pub['id_publications']}/approve"
    assert "approve" not in pub["allowed_actions"]
    refus = await client.post(cible, headers=h_seule, json={})
    assert refus.status_code == 403
    assert "validate_own_publications" in refus.json()["error"]["message"]

    privilegiee = await fabrique_utilisateur(
        droits=[
            "read_publications",
            "create_publications",
            "review_publications",
            "validate_own_publications",
        ]
    )
    h_privilegiee = entete(await connexion(privilegiee.email))
    sienne = await creer(client, h_privilegiee, submit_for_validation=True)
    assert "approve" in sienne["allowed_actions"]
    ok = await client.post(
        f"{BASE}/{sienne['id_publications']}/approve", headers=h_privilegiee, json={}
    )
    assert ok.status_code == 200


async def test_on_n_approuve_qu_une_publication_en_validation(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    brouillon = await creer(client, acteurs.h_autrice)
    reponse = await client.post(
        f"{BASE}/{brouillon['id_publications']}/approve", headers=acteurs.h_relectrice, json={}
    )
    assert reponse.status_code == 409
    correction = await client.post(
        f"{BASE}/{brouillon['id_publications']}/request-changes",
        headers=acteurs.h_relectrice,
        json={"comment": "à revoir"},
    )
    assert correction.status_code == 409


async def test_actions_permises_selon_droits_et_statut(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    pub = await creer(client, acteurs.h_autrice)
    pid = pub["id_publications"]
    assert set(pub["allowed_actions"]) == {"comment", "edit", "submit", "withdraw"}

    en_validation = await client.post(f"{BASE}/{pid}/submit", headers=acteurs.h_autrice, json={})
    assert set(en_validation.json()["allowed_actions"]) == {"comment", "edit", "withdraw"}
    vue_relectrice = await client.get(f"{BASE}/{pid}", headers=acteurs.h_relectrice)
    assert set(vue_relectrice.json()["allowed_actions"]) == {
        "comment",
        "request_changes",
        "approve",
    }

    await client.post(f"{BASE}/{pid}/approve", headers=acteurs.h_relectrice, json={})
    vue_programmeuse = await client.get(f"{BASE}/{pid}", headers=acteurs.h_programmeuse)
    assert set(vue_programmeuse.json()["allowed_actions"]) == {
        "comment",
        "reschedule",
        "publish_now",
        "withdraw",
    }
    vue_vide = await client.get(f"{BASE}/{pid}", headers=acteurs.h_sans_droit)
    assert vue_vide.json()["allowed_actions"] == []


# ---------------------------------------------------------------------------
# PUB-2 : modifier une publication approuvée
# ---------------------------------------------------------------------------


async def test_contenu_modifie_apres_approbation_repart_en_validation(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    pub = await approuvee(client, acteurs)
    assert pub["status_code"] == "scheduled"
    pid = pub["id_publications"]

    modifiee = await client.patch(
        f"{BASE}/{pid}", headers=acteurs.h_autrice, json={"caption": "Texte changé #IA"}
    )
    assert modifiee.status_code == 200, modifiee.text
    corps = modifiee.json()
    assert corps["status_code"] == "review"
    assert corps["caption"] == "Texte changé #IA"
    libelles = [e["label"] for e in corps["events"]]
    assert "Contenu modifié après l'approbation" in libelles
    assert any("a changé après l'approbation" in x for x in libelles)

    # La relectrice a une nouvelle demande à traiter.
    notifications = (await client.get("/api/v1/notifications", headers=acteurs.h_relectrice)).json()
    assert [n for n in notifications["items"] if n["notification_type"] == "validation_request"]


async def test_une_modification_sans_changement_ne_renvoie_pas_en_validation(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    pub = await approuvee(client, acteurs)
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=acteurs.h_autrice,
        json={"title": pub["title"]},
    )
    assert reponse.json()["status_code"] == "scheduled"


async def test_reprogrammer_garde_le_statut(client: AsyncClient, acteurs: Acteurs) -> None:
    pub = await approuvee(client, acteurs)
    nouvelle = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=acteurs.h_programmeuse,
        json={"scheduled_at": nouvelle},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["status_code"] == "scheduled"
    assert reponse.json()["events"][-1]["label"] == "Publication reprogrammée"

    # Qui programme ne change pas le contenu.
    refus = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=acteurs.h_programmeuse,
        json={"caption": "Autre texte"},
    )
    assert refus.status_code == 403


async def test_le_contenu_est_reserve_a_l_auteur(
    client: AsyncClient,
    acteurs: Acteurs,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    pub = await creer(client, acteurs.h_autrice)
    autre = await fabrique_utilisateur(droits=["create_publications"])
    refus = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=entete(await connexion(autre.email)),
        json={"title": "Je prends la main"},
    )
    assert refus.status_code == 403
    soumission = await client.post(
        f"{BASE}/{pub['id_publications']}/submit",
        headers=entete(await connexion(autre.email)),
        json={},
    )
    assert soumission.status_code == 403


async def test_une_publication_parue_ne_se_modifie_plus(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession
) -> None:
    pub = await creer(client, acteurs.h_autrice)
    ligne = await session.get(Publication, pub["id_publications"])
    assert ligne is not None
    ligne.status_code = "published"
    await session.flush()
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice, json={"title": "Autre"}
    )
    assert reponse.status_code == 409


# ---------------------------------------------------------------------------
# PUB-3 : médias de la Médiathèque
# ---------------------------------------------------------------------------


async def test_un_media_doit_etre_dans_la_mediatheque(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession
) -> None:
    sans_identifiant = await client.post(
        BASE,
        headers=acteurs.h_autrice,
        json={
            "title": "x",
            "format_code": "image",
            "platform_codes": ["facebook"],
            "media_items": [{"name": "photo.jpg", "kind": "image"}],
        },
    )
    assert sans_identifiant.status_code == 422
    assert sans_identifiant.json()["error"]["code"] == "media_not_in_library"
    assert "Médiathèque" in sans_identifiant.json()["error"]["message"]

    inconnu = await client.post(
        BASE,
        headers=acteurs.h_autrice,
        json={
            "title": "x",
            "format_code": "image",
            "platform_codes": ["facebook"],
            "media_items": [{"id_media": 999_999}],
        },
    )
    assert inconnu.status_code == 422
    assert inconnu.json()["error"]["code"] == "media_not_found"

    logo = await media(session)
    valide = await client.post(
        BASE,
        headers=acteurs.h_autrice,
        json={
            "title": "x",
            "format_code": "image",
            "platform_codes": ["facebook"],
            # Le nom et le genre déclarés par le client ne sont pas crus.
            "media_items": [{"id_media": logo.id_media, "name": "menteur.exe", "kind": "video"}],
        },
    )
    assert valide.status_code == 201, valide.text
    element = valide.json()["media_items"][0]
    assert element["id_media"] == logo.id_media
    assert element["name"] == "logo.png"
    assert element["kind"] == "image"
    assert element["size_label"] == "2 ko"


async def test_un_media_ne_figure_qu_une_fois(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession
) -> None:
    logo = await media(session)
    reponse = await client.post(
        BASE,
        headers=acteurs.h_autrice,
        json={
            "title": "x",
            "format_code": "carousel",
            "platform_codes": ["facebook"],
            "media_items": [{"id_media": logo.id_media}, {"id_media": logo.id_media}],
        },
    )
    assert reponse.status_code == 422


# ---------------------------------------------------------------------------
# PUB-4 : approuver n'écrit plus « publiée »
# ---------------------------------------------------------------------------


async def test_approuver_avec_envoi_desactive_ne_dit_pas_publie(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    assert get_settings().PUBLICATION_SENDING_ENABLED is False
    pub = await creer(client, acteurs.h_autrice, scheduled_at=None, submit_for_validation=True)
    reponse = await client.post(
        f"{BASE}/{pub['id_publications']}/approve",
        headers=acteurs.h_relectrice,
        json={"publish_now": True},
    )
    corps = reponse.json()
    assert corps["status_code"] == "approved"
    assert corps["published_at"] is None
    assert corps["sending_enabled"] is False
    assert "l'envoi n'est pas activé" in corps["events"][-1]["label"]

    notifications = (await client.get("/api/v1/notifications", headers=acteurs.h_autrice)).json()
    approbation = next(
        n for n in notifications["items"] if n["notification_type"] == "publication_approved"
    )
    assert "rien n'a été publié" in approbation["body"]
    assert all(n["notification_type"] != "publication_published" for n in notifications["items"])


async def test_approuver_avec_envoi_actif_met_en_file(
    client: AsyncClient, acteurs: Acteurs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "PUBLICATION_SENDING_ENABLED", True)
    pub = await creer(client, acteurs.h_autrice, scheduled_at=None, submit_for_validation=True)
    corps = (
        await client.post(
            f"{BASE}/{pub['id_publications']}/approve", headers=acteurs.h_relectrice, json={}
        )
    ).json()
    assert corps["status_code"] == "scheduled"
    assert corps["published_at"] is None
    assert corps["sending_enabled"] is True
    assert "part dans la minute" in corps["events"][-1]["label"]


async def test_date_passee_a_l_approbation(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession
) -> None:
    pub = await creer(client, acteurs.h_autrice, submit_for_validation=True)
    ligne = await session.get(Publication, pub["id_publications"])
    assert ligne is not None
    ligne.scheduled_at = datetime.now(UTC) - timedelta(hours=1)
    await session.flush()

    refus = await client.post(
        f"{BASE}/{pub['id_publications']}/approve", headers=acteurs.h_relectrice, json={}
    )
    assert refus.status_code == 409
    assert "date prévue est passée" in refus.json()["error"]["message"]

    maintenant = await client.post(
        f"{BASE}/{pub['id_publications']}/approve",
        headers=acteurs.h_relectrice,
        json={"publish_now": True},
    )
    assert maintenant.status_code == 200
    assert maintenant.json()["status_code"] == "approved"


async def test_lancer_maintenant_demande_le_droit_de_publier(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    pub = await approuvee(client, acteurs)
    pid = pub["id_publications"]
    refus = await client.post(
        f"{BASE}/{pid}/approve", headers=acteurs.h_relectrice, json={"publish_now": True}
    )
    assert refus.status_code == 403
    ok = await client.post(
        f"{BASE}/{pid}/approve", headers=acteurs.h_programmeuse, json={"publish_now": True}
    )
    assert ok.status_code == 200
    assert ok.json()["status_code"] == "approved"


# ---------------------------------------------------------------------------
# PUB-5 et PUB-6 : webinaire lié, réseaux raccordés
# ---------------------------------------------------------------------------


async def un_webinaire(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
    titre: str = "Le RAG en pratique",
) -> int:
    animateur = await fabrique_utilisateur(droits=["manage_webinars"])
    creation = await client.post(
        "/api/v1/webinars",
        json={"title": titre, "starts_at": "2027-03-04T14:00:00+00:00", "duration_minutes": 90},
        headers=entete(await connexion(animateur.email)),
    )
    assert creation.status_code == 201, creation.text
    return int(creation.json()["id_webinars"])


async def test_webinaire_lie_et_enregistre(
    client: AsyncClient,
    acteurs: Acteurs,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    id_webinaire = await un_webinaire(client, fabrique_utilisateur, connexion)
    pub = await creer(
        client, acteurs.h_autrice, id_webinars=id_webinaire, webinar_role_code="promotion"
    )
    assert pub["id_webinars"] == id_webinaire
    assert pub["webinar_title"] == "Le RAG en pratique"
    assert pub["webinar_role_code"] == "promotion"
    assert pub["webinar_role_label"]

    relu = (await client.get(f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice)).json()
    assert relu["webinar_title"] == "Le RAG en pratique"

    # On peut changer le rôle, puis retirer le lien.
    change = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=acteurs.h_autrice,
        json={"id_webinars": id_webinaire, "webinar_role_code": "replay"},
    )
    assert change.json()["webinar_role_code"] == "replay"
    retire = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=acteurs.h_autrice,
        json={"id_webinars": None, "webinar_role_code": None},
    )
    assert retire.json()["id_webinars"] is None
    assert retire.json()["webinar_role_code"] is None


async def test_webinaire_invalide_refuse(
    client: AsyncClient,
    acteurs: Acteurs,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    id_webinaire = await un_webinaire(client, fabrique_utilisateur, connexion)
    base = {"title": "x", "platform_codes": ["facebook"]}
    for extra in (
        {"id_webinars": 999_999, "webinar_role_code": "promotion"},
        {"id_webinars": id_webinaire},
        {"webinar_role_code": "promotion"},
        {"id_webinars": id_webinaire, "webinar_role_code": "inconnu"},
    ):
        reponse = await client.post(BASE, headers=acteurs.h_autrice, json={**base, **extra})
        assert reponse.status_code == 422, (extra, reponse.text)


async def test_options_reseaux_raccordes_et_webinaires(
    client: AsyncClient,
    acteurs: Acteurs,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    id_webinaire = await un_webinaire(client, fabrique_utilisateur, connexion)
    plateformes = {
        p.code: p for p in (await session.execute(select(SocialPlatform))).scalars().all()
    }
    statuts = {
        s.code: s for s in (await session.execute(select(SocialAccountStatus))).scalars().all()
    }
    for code, statut, nom in (
        ("facebook", "active", "Page DATUM"),
        ("linkedin", "disconnected", "Ancien compte"),
    ):
        session.add(
            SocialAccount(
                id_social_platforms=plateformes[code].id_social_platforms,
                id_social_account_statuses_current=statuts[statut].id_social_account_statuses,
                account_external_id=f"ext_{code}",
                account_display_name=nom,
                credential_mode="own",
            )
        )
    await session.flush()

    reponse = await client.get(f"{BASE}/options", headers=acteurs.h_autrice)
    assert reponse.status_code == 200, reponse.text
    options = reponse.json()
    # Seul le réseau réellement raccordé est proposé, avec le nom de son compte.
    assert [p["code"] for p in options["platforms"]] == ["facebook"]
    assert options["platforms"][0]["accounts"][0]["name"] == "Page DATUM"
    assert options["sending_enabled"] is False
    assert id_webinaire in [w["id_webinars"] for w in options["webinars"]]
    assert {"promotion", "summary", "replay"} <= {r["code"] for r in options["webinar_roles"]}


# ---------------------------------------------------------------------------
# PUB-7 : date dans le futur
# ---------------------------------------------------------------------------


async def test_date_dans_le_passe_refusee(client: AsyncClient, acteurs: Acteurs) -> None:
    passe = (datetime.now(UTC) - timedelta(minutes=5)).isoformat()
    reponse = await client.post(
        BASE,
        headers=acteurs.h_autrice,
        json={"title": "x", "platform_codes": ["facebook"], "scheduled_at": passe},
    )
    assert reponse.status_code == 422
    assert "dans le futur" in reponse.json()["error"]["message"]

    pub = await creer(client, acteurs.h_autrice)
    modif = await client.patch(
        f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice, json={"scheduled_at": passe}
    )
    assert modif.status_code == 422
    # Rien n'a été modifié par le refus.
    relu = (await client.get(f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice)).json()
    assert relu["scheduled_at"] == pub["scheduled_at"]


async def test_effacer_la_date_publie_des_l_approbation(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    pub = await creer(client, acteurs.h_autrice)
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice, json={"scheduled_at": None}
    )
    assert reponse.json()["scheduled_at"] is None


# ---------------------------------------------------------------------------
# PUB-8 : retirer
# ---------------------------------------------------------------------------


async def test_l_auteur_retire_son_brouillon(client: AsyncClient, acteurs: Acteurs) -> None:
    pub = await creer(client, acteurs.h_autrice)
    reponse = await client.post(
        f"{BASE}/{pub['id_publications']}/withdraw",
        headers=acteurs.h_autrice,
        json={"comment": "Doublon"},
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["status_code"] == "withdrawn"
    assert corps["events"][-1]["kind"] == "withdrawn"
    assert corps["events"][-1]["comment"] == "Doublon"
    assert corps["allowed_actions"] == ["comment"]
    # Définitif.
    encore = await client.post(
        f"{BASE}/{pub['id_publications']}/withdraw", headers=acteurs.h_autrice, json={}
    )
    assert encore.status_code == 409


async def test_apres_approbation_il_faut_le_droit_de_publier(
    client: AsyncClient, acteurs: Acteurs
) -> None:
    pub = await approuvee(client, acteurs)
    pid = pub["id_publications"]
    refus = await client.post(f"{BASE}/{pid}/withdraw", headers=acteurs.h_autrice, json={})
    assert refus.status_code == 403
    ok = await client.post(
        f"{BASE}/{pid}/withdraw", headers=acteurs.h_programmeuse, json={"comment": "Report"}
    )
    assert ok.status_code == 200
    assert ok.json()["status_code"] == "withdrawn"
    assert [d["status_code"] for d in ok.json()["deliveries"]] == ["cancelled"]

    # L'autrice en est informée.
    notifications = (await client.get("/api/v1/notifications", headers=acteurs.h_autrice)).json()
    assert any(
        n["title"].startswith("Publication retirée") and "Report" in n["body"]
        for n in notifications["items"]
    )


async def test_une_publication_parue_ne_se_retire_pas(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession
) -> None:
    pub = await creer(client, acteurs.h_autrice)
    ligne = await session.get(Publication, pub["id_publications"])
    assert ligne is not None
    ligne.status_code = "partiallyPublished"
    await session.flush()
    reponse = await client.post(
        f"{BASE}/{pub['id_publications']}/withdraw", headers=acteurs.h_programmeuse, json={}
    )
    assert reponse.status_code == 409
    assert "déjà parue" in reponse.json()["error"]["message"]


# ---------------------------------------------------------------------------
# PUB-9 : tout se modifie
# ---------------------------------------------------------------------------


async def test_tout_se_modifie_avant_approbation(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession
) -> None:
    pub = await creer(client, acteurs.h_autrice)
    logo = await media(session)
    quand = (datetime.now(UTC) + timedelta(days=5)).isoformat()
    reponse = await client.patch(
        f"{BASE}/{pub['id_publications']}",
        headers=acteurs.h_autrice,
        json={
            "format_code": "image",
            "platform_codes": ["facebook", "linkedin"],
            "media_items": [{"id_media": logo.id_media}],
            "captions_by_platform": {"facebook": "Texte FB", "linkedin": "Texte LI"},
            "scheduled_at": quand,
        },
    )
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["format_code"] == "image"
    assert corps["platform_codes"] == ["facebook", "linkedin"]
    assert corps["media_items"][0]["id_media"] == logo.id_media
    assert corps["captions_by_platform"] == {"facebook": "Texte FB", "linkedin": "Texte LI"}
    assert corps["status_code"] == "draft"

    inconnu = await client.patch(
        f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice, json={"format_code": "gif"}
    )
    assert inconnu.status_code == 422
    assert inconnu.json()["error"]["code"] == "invalid_format"
    vider = await client.patch(
        f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice, json={"media_items": []}
    )
    assert vider.json()["media_items"] == []


# ---------------------------------------------------------------------------
# PUB-10 : envoi programmé
# ---------------------------------------------------------------------------


class FauxConnecteur:
    """Un réseau de laboratoire : note ce qu'on lui envoie, réussit ou échoue."""

    def __init__(self, erreur: str | None = None) -> None:
        self.erreur = erreur
        self.appels: list[tuple[str, str, DemandeEnvoi]] = []

    async def publier(
        self, plateforme: Any, compte: Any, jeton: str, demande: DemandeEnvoi
    ) -> ResultatEnvoi:
        self.appels.append((compte.account_external_id, jeton, demande))
        if self.erreur:
            raise EnvoiError(self.erreur)
        return ResultatEnvoi(external_id="123_456", permalink="https://fb.test/123_456")


async def compte_facebook(session: AsyncSession) -> SocialAccount:
    plateforme = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "facebook"))
    ).scalar_one()
    statut = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()
    compte = SocialAccount(
        id_social_platforms=plateforme.id_social_platforms,
        id_social_account_statuses_current=statut.id_social_account_statuses,
        account_external_id="PAGE1",
        account_display_name="Page DATUM",
        credential_mode="own",
    )
    session.add(compte)
    await session.flush()
    session.add(
        SocialAccountToken(
            id_social_accounts=compte.id_social_accounts,
            access_token_encrypted=encrypt_token("jeton-de-page"),
        )
    )
    await session.flush()
    return compte


def apres_l_echeance() -> datetime:
    return datetime.now(UTC) + timedelta(days=2)


async def test_envoi_reussi_publie_et_trace(
    client: AsyncClient,
    acteurs: Acteurs,
    session: AsyncSession,
    stockage_de_test: Any,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    await compte_facebook(session)
    logo = await media(session)
    id_webinaire = await un_webinaire(client, fabrique_utilisateur, connexion)
    pub = await approuvee(
        client,
        acteurs,
        format_code="image",
        media_items=[{"id_media": logo.id_media}],
        id_webinars=id_webinaire,
        webinar_role_code="promotion",
        captions_by_platform={"facebook": "Texte pour Facebook"},
    )
    faux = FauxConnecteur()

    traite = await envoyer_une(
        session,
        pub["id_publications"],
        connecteur_de=lambda code: faux if code == "facebook" else None,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    assert traite is True
    assert len(faux.appels) == 1
    page, jeton, demande = faux.appels[0]
    assert (page, jeton) == ("PAGE1", "jeton-de-page")
    assert demande.texte == "Texte pour Facebook"
    assert demande.medias == (
        MediaAEnvoyer(url="https://medias.test/essai/logo.png", kind="image"),
    )

    vue = (await client.get(f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice)).json()
    assert vue["status_code"] == "published"
    assert vue["published_at"] is not None
    envoi = vue["deliveries"][0]
    assert (envoi["status_code"], envoi["external_post_id"], envoi["attempts"]) == (
        "published",
        "123_456",
        1,
    )
    assert envoi["permalink"] == "https://fb.test/123_456"
    assert vue["events"][-1]["kind"] == "published"
    assert vue["allowed_actions"] == ["comment"]

    notifications = (await client.get("/api/v1/notifications", headers=acteurs.h_autrice)).json()
    assert any(n["notification_type"] == "publication_published" for n in notifications["items"])

    # L'adresse de la publication rejoint la fiche du webinaire.
    liens = (
        (
            await session.execute(
                select(WebinarPublicationLink).where(
                    WebinarPublicationLink.id_webinars == id_webinaire
                )
            )
        )
        .scalars()
        .all()
    )
    assert [lien.url for lien in liens] == ["https://fb.test/123_456"]

    # Un second passage n'envoie rien : la publication n'est plus « programmée ».
    encore = await envoyer_une(
        session,
        pub["id_publications"],
        connecteur_de=lambda code: faux,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    assert encore is False
    assert len(faux.appels) == 1


async def test_avant_l_heure_rien_ne_part(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession, stockage_de_test: Any
) -> None:
    await compte_facebook(session)
    pub = await approuvee(client, acteurs)
    faux = FauxConnecteur()
    traite = await envoyer_une(
        session,
        pub["id_publications"],
        connecteur_de=lambda code: faux,
        stockage=stockage_de_test,
    )
    assert traite is False
    assert faux.appels == []
    ligne = await session.get(Publication, pub["id_publications"])
    assert ligne is not None
    assert ligne.status_code == "scheduled"


async def test_un_reseau_sur_deux_publication_partielle(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession, stockage_de_test: Any
) -> None:
    await compte_facebook(session)
    pub = await approuvee(client, acteurs, platform_codes=["facebook", "linkedin"])
    faux = FauxConnecteur()
    await envoyer_une(
        session,
        pub["id_publications"],
        connecteur_de=lambda code: faux if code == "facebook" else None,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    vue = (await client.get(f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice)).json()
    assert vue["status_code"] == "partiallyPublished"
    par_reseau = {d["platform_code"]: d for d in vue["deliveries"]}
    assert par_reseau["facebook"]["status_code"] == "published"
    assert par_reseau["linkedin"]["status_code"] == "failed"
    assert "pas pris en charge" in par_reseau["linkedin"]["error_message"]
    assert any(e["kind"] == "failed" and "linkedin" in e["comment"] for e in vue["events"])


async def test_echec_puis_relance(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession, stockage_de_test: Any
) -> None:
    await compte_facebook(session)
    pub = await approuvee(client, acteurs)
    pid = pub["id_publications"]
    en_panne = FauxConnecteur(erreur="Facebook a refusé la publication : jeton expiré")
    await envoyer_une(
        session,
        pid,
        connecteur_de=lambda code: en_panne,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    vue = (await client.get(f"{BASE}/{pid}", headers=acteurs.h_programmeuse)).json()
    assert vue["status_code"] == "failed"
    assert vue["deliveries"][0]["error_message"].endswith("jeton expiré")
    assert "retry" in vue["allowed_actions"]
    notifications = (await client.get("/api/v1/notifications", headers=acteurs.h_autrice)).json()
    assert any(n["notification_type"] == "publication_failed" for n in notifications["items"])

    # L'autrice ne relance pas ; la programmeuse, oui.
    assert (
        await client.post(f"{BASE}/{pid}/retry", headers=acteurs.h_autrice, json={})
    ).status_code == 403
    relance = await client.post(f"{BASE}/{pid}/retry", headers=acteurs.h_programmeuse, json={})
    assert relance.status_code == 200, relance.text
    assert relance.json()["status_code"] == "scheduled"
    assert relance.json()["deliveries"][0]["status_code"] == "pending"

    bon = FauxConnecteur()
    await envoyer_une(
        session,
        pid,
        connecteur_de=lambda code: bon,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    final = (await client.get(f"{BASE}/{pid}", headers=acteurs.h_autrice)).json()
    assert final["status_code"] == "published"
    assert final["deliveries"][0]["attempts"] == 2


async def test_sans_compte_raccorde_l_envoi_echoue_clairement(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await approuvee(client, acteurs)
    await envoyer_une(
        session,
        pub["id_publications"],
        connecteur_de=lambda code: FauxConnecteur(),
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    vue = (await client.get(f"{BASE}/{pub['id_publications']}", headers=acteurs.h_autrice)).json()
    assert vue["status_code"] == "failed"
    assert "Aucun compte" in vue["deliveries"][0]["error_message"]


async def test_une_publication_retiree_ne_part_pas(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession, stockage_de_test: Any
) -> None:
    await compte_facebook(session)
    pub = await approuvee(client, acteurs)
    await client.post(
        f"{BASE}/{pub['id_publications']}/withdraw", headers=acteurs.h_programmeuse, json={}
    )
    faux = FauxConnecteur()
    traite = await envoyer_une(
        session,
        pub["id_publications"],
        connecteur_de=lambda code: faux,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    assert traite is False
    assert faux.appels == []


class _Fabrique:
    """Un `async_sessionmaker` de laboratoire qui prête la session du test."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def __call__(self) -> "_Fabrique":
        return self

    async def __aenter__(self) -> AsyncSession:
        return self._session

    async def __aexit__(self, *_: object) -> None:
        return None


async def test_le_repartiteur_traite_toutes_les_echues(
    client: AsyncClient, acteurs: Acteurs, session: AsyncSession, stockage_de_test: Any
) -> None:
    await compte_facebook(session)
    premiere = await approuvee(client, acteurs, title="Première")
    seconde = await approuvee(client, acteurs, title="Seconde")
    faux = FauxConnecteur()
    nombre = await envoyer_les_dues(
        _Fabrique(session),  # type: ignore[arg-type]
        connecteur_de=lambda code: faux,
        stockage=stockage_de_test,
        maintenant=apres_l_echeance(),
    )
    assert nombre == 2
    for pub in (premiere, seconde):
        ligne = await session.get(Publication, pub["id_publications"])
        assert ligne is not None
        await session.refresh(ligne)
        assert ligne.status_code == "published"


# ---------------------------------------------------------------------------
# Connecteur Facebook (Graph API simulée)
# ---------------------------------------------------------------------------


def facebook(handler: Callable[[httpx.Request], httpx.Response]) -> ConnecteurFacebook:
    return ConnecteurFacebook(lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def plateforme() -> SocialPlatform:
    return SocialPlatform(code="facebook", label="Facebook")


def compte() -> SocialAccount:
    return SocialAccount(account_external_id="PAGE1", account_display_name="Page")


async def test_facebook_texte_seul_utilise_feed() -> None:
    vus: list[httpx.Request] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        vus.append(requete)
        return httpx.Response(200, json={"id": "PAGE1_99"})

    resultat = await facebook(repondre).publier(
        plateforme(), compte(), "jeton", DemandeEnvoi(texte="Bonjour", medias=())
    )
    assert resultat == ResultatEnvoi("PAGE1_99", "https://www.facebook.com/PAGE1_99")
    assert vus[0].url.path.endswith("/PAGE1/feed")
    corps = vus[0].content.decode()
    assert "message=Bonjour" in corps
    assert "access_token=jeton" in corps


async def test_facebook_image_et_video() -> None:
    chemins: list[str] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        chemins.append(requete.url.path.rsplit("/", 1)[1])
        return httpx.Response(200, json={"id": "7", "post_id": "PAGE1_7"})

    connecteur = facebook(repondre)
    image = DemandeEnvoi(texte="t", medias=(MediaAEnvoyer("https://m.test/a.png", "image"),))
    video = DemandeEnvoi(texte="t", medias=(MediaAEnvoyer("https://m.test/a.mp4", "video"),))
    premier = await connecteur.publier(plateforme(), compte(), "j", image)
    await connecteur.publier(plateforme(), compte(), "j", video)
    assert chemins == ["photos", "videos"]
    assert premier.external_id == "PAGE1_7"


async def test_facebook_refus_et_cas_non_geres() -> None:
    def refuse(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"message": "Session expirée", "code": 190}})

    connecteur = facebook(refuse)
    with pytest.raises(EnvoiError, match="Session expirée"):
        await connecteur.publier(plateforme(), compte(), "j", DemandeEnvoi(texte="t", medias=()))

    deux = DemandeEnvoi(
        texte="t",
        medias=(
            MediaAEnvoyer("https://m.test/a.png", "image"),
            MediaAEnvoyer("https://m.test/b.png", "image"),
        ),
    )
    with pytest.raises(EnvoiError, match="carrousel"):
        await connecteur.publier(plateforme(), compte(), "j", deux)

    pdf = DemandeEnvoi(texte="t", medias=(MediaAEnvoyer("https://m.test/a.pdf", "document"),))
    with pytest.raises(EnvoiError, match="type de fichier"):
        await connecteur.publier(plateforme(), compte(), "j", pdf)

    def sans_corps(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"pas du json")

    with pytest.raises(EnvoiError, match="sans identifiant"):
        await facebook(sans_corps).publier(
            plateforme(), compte(), "j", DemandeEnvoi(texte="t", medias=())
        )


async def test_facebook_panne_reseau() -> None:
    def coupe(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("hors ligne")

    with pytest.raises(EnvoiError, match="Impossible de joindre Facebook"):
        await facebook(coupe).publier(
            plateforme(), compte(), "j", DemandeEnvoi(texte="t", medias=())
        )

    def trop_lent(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("lent")

    with pytest.raises(EnvoiError, match="délai"):
        await facebook(trop_lent).publier(
            plateforme(), compte(), "j", DemandeEnvoi(texte="t", medias=())
        )


async def test_le_registre_ne_connait_que_facebook() -> None:
    from app.modules.publications.connectors import connecteur_pour

    assert connecteur_pour("facebook") is not None
    assert connecteur_pour("linkedin") is None
