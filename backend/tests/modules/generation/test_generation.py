"""Génération de contenu : demandes reprises, essais conservés, historique, publication réelle."""

import base64
import io
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient, Response
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.core.security import encrypt_token
from app.modules.ai_models.models import AiModel, AiTaskAssignment, OpenRouterApiKey
from app.modules.generation.models import GenerationRun
from app.modules.media.models import Media, MediaReference, MediaReferenceNature
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
)
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/generation"
APPEL = "app.modules.ai_models.openrouter_client.run_chat_completion"


async def comptes_raccordes(session: AsyncSession) -> None:
    """Un compte Facebook et un compte Instagram raccordés : les publications visent des comptes."""
    statut = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()
    for reseau in ("facebook", "instagram"):
        plateforme = (
            await session.execute(select(SocialPlatform).where(SocialPlatform.code == reseau))
        ).scalar_one()
        compte = SocialAccount(
            id_social_platforms=plateforme.id_social_platforms,
            id_social_account_statuses_current=statut.id_social_account_statuses,
            account_external_id=f"{reseau}-essai",
            account_display_name=f"Compte {reseau}",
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


def png(largeur: int = 30, hauteur: int = 20) -> str:
    """Une vraie petite image, comme en renvoie un modèle : on en lit les dimensions."""
    tampon = io.BytesIO()
    Image.new("RGB", (largeur, hauteur), "#4F46E5").save(tampon, format="PNG")
    return "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()


def reponse_textes(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Ce qu'un modèle renverrait : un texte par angle et par réseau demandés."""
    consigne = str(messages[0]["content"])
    ligne = next(
        x for x in consigne.split("\n") if x.startswith("Réseaux attendus comme clés exactes")
    )
    reseaux = [r.strip().rstrip(".") for r in ligne.split(":", 1)[1].split(",")]
    contenu = {
        "proposals_by_network": {
            r: [
                {
                    "angle": angle,
                    "title": f"{angle} {r}",
                    "paragraphs": [f"Texte {angle} pour {r}.", "Appel à l'action."],
                    "hashtags": ["#Data", "#Cloud"],
                }
                for angle in ("Annonce", "Bénéfice", "Question")
            ]
            for r in reseaux
        }
    }
    return {
        "choices": [{"message": {"content": json.dumps(contenu)}}],
        "usage": {"prompt_tokens": 120, "completion_tokens": 80, "cost": 0.0012},
    }


class Ecran:
    """Ce que fait l'écran « Générer une publication », appel par appel."""

    def __init__(self, client: AsyncClient, session: AsyncSession, entetes: dict[str, str]):
        self.client = client
        self.session = session
        self.entetes = entetes

    async def appeler(self, methode: str, chemin: str, **kw: Any) -> Response:
        return await self.client.request(methode, f"{BASE}{chemin}", headers=self.entetes, **kw)

    async def ouvrir(self, **corps: Any) -> dict[str, Any]:
        reponse = await self.appeler("POST", "/requests", json=corps)
        assert reponse.status_code == 201, reponse.text
        return reponse.json()

    async def brief(self, id_demande: int, **champs: Any) -> Response:
        return await self.appeler("PATCH", f"/requests/{id_demande}", json=champs)

    async def lire(self, id_demande: int) -> dict[str, Any]:
        reponse = await self.appeler("GET", f"/requests/{id_demande}")
        assert reponse.status_code == 200, reponse.text
        return reponse.json()

    async def options(self) -> dict[str, Any]:
        return (await self.appeler("GET", "/options")).json()

    async def textes(self, id_demande: int) -> tuple[Response, AsyncMock]:
        faux = AsyncMock(side_effect=lambda *a, **k: reponse_textes(k["messages"]))
        with patch(APPEL, new=faux):
            reponse = await self.appeler("POST", f"/requests/{id_demande}/texts")
        return reponse, faux

    async def visuels(self, id_demande: int, **corps: Any) -> tuple[Response, AsyncMock]:
        faux = AsyncMock(
            return_value={
                "choices": [{"message": {"images": [png()]}}],
                "usage": {"prompt_tokens": 50, "completion_tokens": 10, "cost": 0.04},
            }
        )
        with patch(APPEL, new=faux):
            reponse = await self.appeler("POST", f"/requests/{id_demande}/visuals", json=corps)
        return reponse, faux

    async def preparer_ia(self, *, avec_cle: bool = True) -> None:
        # Les réseaux proposés sont ceux qui sont ouverts : on en ouvre deux.
        await self.session.execute(
            update(SocialPlatform)
            .where(SocialPlatform.code.in_(["facebook", "instagram"]))
            .values(is_enabled=True)
        )
        if avec_cle:
            self.session.add(
                OpenRouterApiKey(
                    key_kind="standard",
                    api_key_encrypted=encrypt_token("sk-or-v1-factice-pour-les-tests"),
                    key_masked="sk-or-v1-••••test",
                )
            )
        for tache, identifiant, sorties in (
            ("text-generation", "essai/texte", ["text"]),
            ("image-generation", "essai/image", ["image", "text"]),
        ):
            modele = AiModel(
                openrouter_model_id=identifiant,
                name=identifiant.upper(),
                provider_slug="essai",
                input_modalities_json=["text", "image"],
                output_modalities_json=sorties,
                is_enabled=True,
            )
            self.session.add(modele)
            await self.session.flush()
            affectation = (
                await self.session.execute(
                    select(AiTaskAssignment).where(AiTaskAssignment.task_code == tache)
                )
            ).scalar_one_or_none()
            if affectation is None:
                self.session.add(
                    AiTaskAssignment(task_code=tache, id_ai_models=modele.id_ai_models)
                )
            else:
                affectation.id_ai_models = modele.id_ai_models
        await self.session.flush()

    async def reference(self, nom: str, nature: str) -> int:
        id_nature = (
            await self.session.execute(
                select(MediaReferenceNature.id_media_reference_natures).where(
                    MediaReferenceNature.code == nature
                )
            )
        ).scalar_one()
        media = Media(
            storage_key=f"essai/{nom}.png",
            file_type="image/png",
            source="upload",
            display_name=nom,
            size_bytes=10,
        )
        self.session.add(media)
        await self.session.flush()
        reference = MediaReference(
            id_media=media.id_media, id_media_reference_natures=id_nature, label=nom
        )
        self.session.add(reference)
        await self.session.flush()
        return reference.id_media_references

    async def demande_prete(self, **brief: Any) -> dict[str, Any]:
        """Une demande avec son brief, ses textes et un visuel : prête à devenir publication."""
        demande = await self.ouvrir(format_code="image", platform_codes=["facebook", "instagram"])
        options = await self.options()
        champs = {
            "subject": "Les avantages du cloud AWS",
            "id_tones": options["tones"][0]["id_tones"],
            **brief,
        }
        assert (await self.brief(demande["id_generation_requests"], **champs)).status_code == 200
        textes, _ = await self.textes(demande["id_generation_requests"])
        assert textes.status_code == 200, textes.text
        visuels, _ = await self.visuels(demande["id_generation_requests"], count=1)
        assert visuels.status_code == 200, visuels.text
        return visuels.json()


@pytest.fixture
async def ecran(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Ecran:
    redacteur = await fabrique_utilisateur(droits=["create_publications"])
    ecran = Ecran(client, session, entete(await connexion(redacteur.email)))
    await ecran.preparer_ia()
    await comptes_raccordes(session)
    return ecran


@pytest.fixture
async def autre_ecran(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Ecran:
    autre = await fabrique_utilisateur(droits=["create_publications"])
    return Ecran(client, session, entete(await connexion(autre.email)))


@pytest.fixture
async def relecteur(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Ecran:
    utilisateur = await fabrique_utilisateur(droits=["create_publications", "review_publications"])
    return Ecran(client, session, entete(await connexion(utilisateur.email)))


# --- droits et listes de choix ------------------------------------------------


async def test_generer_demande_le_droit_de_rediger(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    simple = await fabrique_utilisateur()
    entetes = entete(await connexion(simple.email))
    reponses = [
        await client.get(f"{BASE}/options", headers=entetes),
        await client.post(f"{BASE}/requests", json={}, headers=entetes),
        await client.get(f"{BASE}/requests", headers=entetes),
        # Les routes d'IA sans état suivent la même règle (GEN-3).
        await client.get("/api/v1/openrouter/generation/context", headers=entetes),
        await client.post(
            "/api/v1/openrouter/generation/texts",
            json={"subject": "Essai", "networks": ["facebook"]},
            headers=entetes,
        ),
        await client.post(
            "/api/v1/openrouter/generation/visual", json={"subject": "Essai"}, headers=entetes
        ),
    ]
    assert [r.status_code for r in reponses] == [403] * 6, [r.text for r in reponses]


async def test_les_listes_viennent_de_la_base(ecran: Ecran) -> None:
    options = await ecran.options()

    assert [t["code"] for t in options["tones"]] == [
        "professional",
        "inspiring",
        "direct",
        "educational",
        "playful",
    ]
    assert [a["label"] for a in options["angles"]] == ["Annonce", "Bénéfice", "Question"]
    assert [la["code"] for la in options["languages"]] == ["fr", "en"]
    assert "webinar_registration" in [t["code"] for t in options["publication_types"]]
    assert {"facebook", "instagram"} <= {p["code"] for p in options["platforms"]}


# --- brief repris (GEN-6, GEN-7) --------------------------------------------


async def test_le_brief_s_ecrit_et_se_relit(ecran: Ecran) -> None:
    demande = await ecran.ouvrir(format_code="reel", platform_codes=["facebook"])
    options = await ecran.options()
    id_demande = demande["id_generation_requests"]
    reference = await ecran.reference("Logo Acme", "logo")

    reponse = await ecran.brief(
        id_demande,
        current_step=2,
        subject="Webinaire cloud",
        visual_description="Fond bleu nuit",
        id_tones=options["tones"][2]["id_tones"],
        id_publication_types=options["publication_types"][2]["id_publication_types"],
        hashtags_min=2,
        hashtags_max=4,
        event_name="Cloud AWS en ligne",
        event_starts_at="2027-01-12T18:30:00",
        registration_url="https://datumacademy.com/inscription",
        target_audience="Développeurs juniors",
        duration_text="2 heures",
        platform_codes=["facebook", "instagram"],
        reference_media_ids=[reference],
    )

    assert reponse.status_code == 200, reponse.text
    relue = await ecran.lire(id_demande)
    assert relue["current_step"] == 2
    assert relue["subject"] == "Webinaire cloud"
    assert relue["platform_codes"] == ["facebook", "instagram"]
    assert relue["reference_media_ids"] == [reference]
    assert relue["event_name"] == "Cloud AWS en ligne"
    assert relue["event_starts_at"].startswith("2027-01-12T18:30")
    assert relue["can_edit"] is True


async def test_un_champ_facultatif_se_vide_avec_null(ecran: Ecran) -> None:
    demande = await ecran.ouvrir()
    id_demande = demande["id_generation_requests"]
    await ecran.brief(id_demande, event_name="Formation", target_audience="Étudiants")

    await ecran.brief(id_demande, event_name=None)

    relue = await ecran.lire(id_demande)
    assert relue["event_name"] is None
    assert relue["target_audience"] == "Étudiants"


async def test_un_brief_incoherent_est_refuse(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir())["id_generation_requests"]

    refus = [
        await ecran.brief(id_demande, hashtags_min=5, hashtags_max=2),
        await ecran.brief(id_demande, id_tones=999_999),
        await ecran.brief(id_demande, id_languages=999_999),
        await ecran.brief(id_demande, id_publication_types=999_999),
        await ecran.brief(id_demande, platform_codes=["myspace"]),
        await ecran.brief(id_demande, reference_media_ids=[999_999]),
        await ecran.brief(id_demande, format_code="hologramme"),
    ]

    assert [r.status_code for r in refus] == [422] * 7, [r.text for r in refus]


async def test_un_webinaire_lie_renseigne_l_evenement(
    ecran: Ecran,
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    animateur = await fabrique_utilisateur(droits=["manage_webinars"])
    creation = await client.post(
        "/api/v1/webinars",
        json={
            "title": "Le RAG en pratique",
            "starts_at": "2027-03-04T14:00:00+00:00",
            "duration_minutes": 90,
            "category_codes": ["ai_and_big_data"],
        },
        headers=entete(await connexion(animateur.email)),
    )
    assert creation.status_code == 201, creation.text
    id_webinaire = creation.json()["id_webinars"]
    id_demande = (await ecran.ouvrir(subject="Premier"))["id_generation_requests"]
    proposes = [w["id_webinars"] for w in (await ecran.options())["webinars"]]

    reponse = await ecran.brief(id_demande, id_webinars=id_webinaire)

    assert id_webinaire in proposes
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["event_name"] == "Le RAG en pratique"
    assert corps["webinar_title"] == "Le RAG en pratique"
    assert corps["event_starts_at"].startswith("2027-03-04T14:00")
    # Un champ déjà saisi n'est pas écrasé par le webinaire.
    autre = (await ecran.ouvrir(subject="Second"))["id_generation_requests"]
    await ecran.brief(autre, event_name="Titre à moi")
    garde = await ecran.brief(autre, id_webinars=id_webinaire)
    assert garde.json()["event_name"] == "Titre à moi"
    inconnu = await ecran.brief(autre, id_webinars=999_999)
    assert inconnu.status_code == 422


async def test_une_demande_n_appartient_qu_a_son_auteur(ecran: Ecran, autre_ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir())["id_generation_requests"]

    lecture = await autre_ecran.appeler("GET", f"/requests/{id_demande}")
    ecriture = await autre_ecran.brief(id_demande, subject="Intrus")
    liste = await autre_ecran.appeler("GET", "/requests")

    assert lecture.status_code == 404
    assert ecriture.status_code == 404
    assert liste.json()["total"] == 0


async def test_un_relecteur_lit_sans_pouvoir_modifier(ecran: Ecran, relecteur: Ecran) -> None:
    id_demande = (await ecran.ouvrir(subject="Annonce"))["id_generation_requests"]

    lecture = await relecteur.appeler("GET", f"/requests/{id_demande}")
    ecriture = await relecteur.brief(id_demande, subject="Changé")

    assert lecture.status_code == 200
    assert lecture.json()["can_edit"] is False
    assert ecriture.status_code == 404


# --- textes (GEN-6, GEN-7, GEN-9) -------------------------------------------


async def test_les_textes_sont_enregistres_avec_leur_essai(ecran: Ecran) -> None:
    demande = await ecran.ouvrir(platform_codes=["facebook", "instagram"])
    id_demande = demande["id_generation_requests"]
    options = await ecran.options()
    await ecran.brief(id_demande, subject="Cloud AWS", id_tones=options["tones"][1]["id_tones"])

    reponse, appel = await ecran.textes(id_demande)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert len(corps["proposals"]) == 6  # 3 angles, 2 réseaux
    assert {p["angle_label"] for p in corps["proposals"]} == {"Annonce", "Bénéfice", "Question"}
    # Le premier texte de chaque réseau est retenu d'office, un seul par réseau.
    retenus = [p for p in corps["proposals"] if p["is_selected"]]
    assert sorted(p["platform_code"] for p in retenus) == ["facebook", "instagram"]
    essai = corps["runs"][0]
    assert (essai["run_kind"], essai["status_code"], essai["run_number"]) == ("text", "done", 1)
    assert essai["total_tokens"] == 200
    assert float(essai["cost_usd"]) == pytest.approx(0.0012)
    assert float(corps["total_cost_usd"]) == pytest.approx(0.0012)
    # Le ton et les angles viennent de la base et entrent dans le prompt.
    systeme = appel.await_args.kwargs["messages"][0]["content"]
    assert "inspirant et motivant" in systeme
    assert "Consignes par angle" in systeme


async def test_regenerer_ajoute_un_lot_sans_rien_effacer(ecran: Ecran) -> None:
    demande = await ecran.ouvrir(platform_codes=["facebook"])
    id_demande = demande["id_generation_requests"]
    await ecran.brief(id_demande, subject="Cloud AWS")
    await ecran.textes(id_demande)

    reponse, _ = await ecran.textes(id_demande)

    corps = reponse.json()
    assert len(corps["proposals"]) == 6
    assert {p["proposal_batch_number"] for p in corps["proposals"]} == {1, 2}
    assert [r["run_number"] for r in corps["runs"]] == [1, 2]
    # La sélection du premier lot n'a pas bougé.
    assert [p["proposal_batch_number"] for p in corps["proposals"] if p["is_selected"]] == [1]


async def test_le_brief_remplit_les_variables_des_prompts(ecran: Ecran) -> None:
    demande = await ecran.ouvrir(platform_codes=["facebook"])
    id_demande = demande["id_generation_requests"]
    await ecran.brief(
        id_demande,
        subject="Cloud AWS",
        event_name="Cloud AWS en ligne",
        event_starts_at="2027-01-12T18:30:00",
        registration_url="https://datumacademy.com/inscription",
        target_audience="Développeurs juniors",
        duration_text="2 heures",
    )

    _, appel = await ecran.textes(id_demande)

    envoi = appel.await_args.kwargs["messages"]
    utilisateur = str(envoi[1]["content"])
    # Les cinq variables du gabarit de départ sont enfin remplies.
    assert "Cloud AWS en ligne" in utilisateur
    assert "Développeurs juniors" in utilisateur
    assert "2 heures" in utilisateur
    assert "https://datumacademy.com/inscription" in utilisateur
    assert "[non précisé]" not in utilisateur + str(envoi[0]["content"])


async def test_sans_sujet_ni_reseau_rien_n_est_genere(ecran: Ecran) -> None:
    sans_sujet = (await ecran.ouvrir(platform_codes=["facebook"]))["id_generation_requests"]
    sans_reseau = (await ecran.ouvrir(subject="Cloud AWS"))["id_generation_requests"]

    r1, _ = await ecran.textes(sans_sujet)
    r2, _ = await ecran.textes(sans_reseau)

    assert (r1.status_code, r2.status_code) == (422, 422)
    assert (await ecran.lire(sans_sujet))["runs"] == []


async def test_un_echec_de_l_ia_laisse_une_trace(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Cloud AWS"))[
        "id_generation_requests"
    ]

    with patch(
        APPEL, new=AsyncMock(side_effect=ApiError("openrouter_error", "Quota épuisé.", 502))
    ):
        reponse = await ecran.appeler("POST", f"/requests/{id_demande}/texts")

    assert reponse.status_code == 502
    relue = await ecran.lire(id_demande)
    assert relue["proposals"] == []
    assert [(r["status_code"], r["error_message"]) for r in relue["runs"]] == [
        ("failed", "Quota épuisé.")
    ]


async def test_un_texte_se_corrige_sans_perdre_l_original(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Cloud AWS"))[
        "id_generation_requests"
    ]
    corps = (await ecran.textes(id_demande))[0].json()
    premiere = corps["proposals"][0]

    reponse = await ecran.appeler(
        "PATCH",
        f"/proposals/{premiere['id_generation_proposals']}",
        json={"edited_content": "Mon texte corrigé.", "hashtags": ["Data", "#IA"]},
    )

    modifiee = next(
        p
        for p in reponse.json()["proposals"]
        if p["id_generation_proposals"] == premiere["id_generation_proposals"]
    )
    assert modifiee["content"] == "Mon texte corrigé."
    assert modifiee["initial_content"] == premiere["initial_content"]
    assert modifiee["hashtags"] == ["#Data", "#IA"]
    # Remettre le texte d'origine retire la correction.
    rendu = await ecran.appeler(
        "PATCH",
        f"/proposals/{premiere['id_generation_proposals']}",
        json={"edited_content": premiere["initial_content"]},
    )
    assert (
        next(
            p
            for p in rendu.json()["proposals"]
            if p["id_generation_proposals"] == premiere["id_generation_proposals"]
        )["edited_content"]
        is None
    )


async def test_un_seul_texte_est_retenu_par_reseau(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Cloud AWS"))[
        "id_generation_requests"
    ]
    corps = (await ecran.textes(id_demande))[0].json()
    autre = next(p for p in corps["proposals"] if not p["is_selected"])

    reponse = await ecran.appeler(
        "PATCH", f"/proposals/{autre['id_generation_proposals']}", json={"is_selected": True}
    )

    retenus = [p for p in reponse.json()["proposals"] if p["is_selected"]]
    assert [p["id_generation_proposals"] for p in retenus] == [autre["id_generation_proposals"]]


async def test_un_texte_se_reprend_pour_tous_les_reseaux(ecran: Ecran) -> None:
    id_demande = (
        await ecran.ouvrir(platform_codes=["facebook", "instagram"], subject="Cloud AWS")
    )["id_generation_requests"]
    corps = (await ecran.textes(id_demande))[0].json()
    facebook = next(
        p for p in corps["proposals"] if p["platform_code"] == "facebook" and not p["is_selected"]
    )
    await ecran.appeler(
        "PATCH",
        f"/proposals/{facebook['id_generation_proposals']}",
        json={"edited_content": "Texte commun corrigé.", "is_selected": True},
    )

    reponse = await ecran.appeler(
        "POST", f"/proposals/{facebook['id_generation_proposals']}/copy-to-all"
    )

    retenus = {p["platform_code"]: p for p in reponse.json()["proposals"] if p["is_selected"]}
    assert set(retenus) == {"facebook", "instagram"}
    assert retenus["instagram"]["content"] == "Texte commun corrigé."
    assert retenus["instagram"]["is_copy"] is True


# --- visuels (GEN-4, GEN-8, GEN-10) -----------------------------------------


async def test_le_prompt_se_voit_sans_appeler_l_ia(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Atelier data"))[
        "id_generation_requests"
    ]
    logo = await ecran.reference("Logo Acme", "logo")
    await ecran.brief(id_demande, reference_media_ids=[logo], visual_description="Fond bleu nuit")

    faux = AsyncMock()
    with patch(APPEL, new=faux):
        reponse = await ecran.appeler(
            "POST", f"/requests/{id_demande}/visuals/preview", json={"mode": "create"}
        )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert "Atelier data" in apercu["user_prompt_text"]
    assert "Consignes pour les médias de référence" in apercu["system_prompt_text"]
    assert "Logo Acme" in apercu["system_prompt_text"]
    assert apercu["model_id"] == "essai/image"
    assert apercu["has_api_key"] is True
    faux.assert_not_awaited()
    # Voir le prompt ne crée aucun essai.
    assert (await ecran.lire(id_demande))["runs"] == []


async def test_le_prompt_se_voit_meme_sans_cle(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    redacteur = await fabrique_utilisateur(droits=["create_publications"])
    sans_cle = Ecran(client, session, entete(await connexion(redacteur.email)))
    await sans_cle.preparer_ia(avec_cle=False)
    id_demande = (await sans_cle.ouvrir(subject="Atelier data"))["id_generation_requests"]

    reponse = await sans_cle.appeler(
        "POST", f"/requests/{id_demande}/visuals/preview", json={"mode": "create"}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["has_api_key"] is False


async def test_trois_variantes_puis_une_retouche(ecran: Ecran, session: AsyncSession) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Atelier data"))[
        "id_generation_requests"
    ]

    reponse, appel = await ecran.visuels(id_demande, count=3)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    visuels = sorted(corps["visuals"], key=lambda v: v["version_number"])
    assert [(v["version_number"], v["visual_batch_number"], v["slot_number"]) for v in visuels] == [
        (1, 1, 1),
        (2, 1, 2),
        (3, 1, 3),
    ]
    assert [v["is_selected"] for v in visuels] == [True, False, False]
    assert appel.await_count == 3
    assert [r["status_code"] for r in corps["runs"]] == ["done"] * 3
    assert float(corps["total_cost_usd"]) == pytest.approx(0.12)
    # Les dimensions sont lues sur le fichier (GEN-10).
    assert (visuels[0]["width"], visuels[0]["height"]) == (30, 20)
    media = await session.get(Media, visuels[0]["id_media"])
    assert media is not None and (media.width, media.height) == (30, 20)

    retouche, _ = await ecran.visuels(
        id_demande,
        mode="retouch",
        id_generation_visuals_parent=visuels[1]["id_generation_visuals"],
        retouch_prompt="Agrandis le logo",
    )

    enfant = max(retouche.json()["visuals"], key=lambda v: v["version_number"])
    assert enfant["id_generation_visuals_parent"] == visuels[1]["id_generation_visuals"]
    assert enfant["retouch_prompt"] == "Agrandis le logo"
    assert enfant["is_selected"] is True
    assert [v["id_generation_visuals"] for v in retouche.json()["visuals"] if v["is_selected"]] == [
        enfant["id_generation_visuals"]
    ]


async def test_le_modele_recoit_les_medias_et_le_format_de_la_demande(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Atelier data"))[
        "id_generation_requests"
    ]
    logo = await ecran.reference("Logo Acme", "logo")
    await ecran.brief(id_demande, format_code="reel", reference_media_ids=[logo])

    _, appel = await ecran.visuels(id_demande, count=1)

    envoi = appel.await_args.kwargs
    assert envoi["image_aspect_ratio"] == "9:16"
    assert "Logo Acme" in envoi["messages"][0]["content"]


async def test_un_visuel_non_enregistre_est_signale(ecran: Ecran, stockage_de_test: Any) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Atelier data"))[
        "id_generation_requests"
    ]

    async def en_panne(*_args: Any, **_kw: Any) -> int:
        raise OSError("R2 ne répond pas")

    with patch.object(stockage_de_test, "deposer", new=en_panne):
        reponse, _ = await ecran.visuels(id_demande, count=1)

    assert reponse.status_code == 502
    assert reponse.json()["error"]["code"] == "image_storage_failed"
    relue = await ecran.lire(id_demande)
    assert relue["visuals"] == []
    assert [
        (r["status_code"], "pas été enregistré" in r["error_message"]) for r in relue["runs"]
    ] == [("failed", True)]


async def test_le_format_texte_seul_n_a_pas_de_visuel(ecran: Ecran) -> None:
    id_demande = (
        await ecran.ouvrir(format_code="text", platform_codes=["facebook"], subject="Annonce")
    )["id_generation_requests"]

    reponse, _ = await ecran.visuels(id_demande, count=1)

    assert reponse.status_code == 422


async def test_une_retouche_demande_un_visuel_et_une_consigne(ecran: Ecran) -> None:
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]
    visuel = corps["visuals"][0]

    sans_consigne, _ = await ecran.visuels(
        id_demande, mode="retouch", id_generation_visuals_parent=visuel["id_generation_visuals"]
    )
    sans_visuel, _ = await ecran.visuels(id_demande, mode="retouch", retouch_prompt="Plus clair")

    assert (sans_consigne.status_code, sans_visuel.status_code) == (422, 422)


async def test_un_fichier_de_la_mediatheque_devient_un_visuel(
    ecran: Ecran, session: AsyncSession
) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Atelier data"))[
        "id_generation_requests"
    ]
    media = Media(
        storage_key="essai/flyer.png",
        file_type="image/png",
        source="upload",
        display_name="flyer.png",
        size_bytes=10,
        width=1080,
        height=1350,
    )
    session.add(media)
    await session.flush()
    document = Media(
        storage_key="essai/doc.pdf",
        file_type="application/pdf",
        source="upload",
        display_name="doc.pdf",
        size_bytes=10,
    )
    session.add(document)
    await session.flush()

    reponse = await ecran.appeler(
        "POST", f"/requests/{id_demande}/visuals/import", json={"id_media": media.id_media}
    )
    refus = await ecran.appeler(
        "POST", f"/requests/{id_demande}/visuals/import", json={"id_media": document.id_media}
    )

    visuel = reponse.json()["visuals"][0]
    assert (visuel["origin"], visuel["is_selected"], visuel["width"]) == ("imported", True, 1080)
    assert refus.status_code == 422


async def test_on_choisit_le_visuel_retenu(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Atelier data"))[
        "id_generation_requests"
    ]
    corps = (await ecran.visuels(id_demande, count=2))[0].json()
    second = next(v for v in corps["visuals"] if not v["is_selected"])

    reponse = await ecran.appeler("POST", f"/visuals/{second['id_generation_visuals']}/select")

    assert [v["id_generation_visuals"] for v in reponse.json()["visuals"] if v["is_selected"]] == [
        second["id_generation_visuals"]
    ]


# --- publication réelle (GEN-2) ---------------------------------------------


async def test_la_publication_est_vraiment_creee(ecran: Ecran, session: AsyncSession) -> None:
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]
    quand = (datetime.now(UTC) + timedelta(days=3)).replace(microsecond=0)
    await ecran.brief(id_demande, schedule_mode="later", scheduled_at=quand.isoformat())

    reponse = await ecran.appeler("POST", f"/requests/{id_demande}/publication", json={})

    assert reponse.status_code == 200, reponse.text
    termine = reponse.json()
    assert termine["status"] == "completed"
    assert termine["id_publications"] is not None
    assert termine["can_edit"] is False
    from app.modules.publications.models_cibles import (
        PublicationMedia,
        PublicationRecord,
        PublicationTarget,
    )

    publication = await session.get(PublicationRecord, termine["id_publications"])
    assert publication is not None
    assert publication.title == "Les avantages du cloud AWS"
    assert publication.id_users_created_by == termine["id_users_created_by"]
    cibles = (
        (
            await session.execute(
                select(PublicationTarget).where(
                    PublicationTarget.id_publications == publication.id_publications
                )
            )
        )
        .scalars()
        .all()
    )
    # Une cible par compte raccordé, avec la légende du réseau, la date et le texte IA d'origine.
    assert len(cibles) == 2
    legendes = [c.description_publication_targets or "" for c in cibles]
    assert any("Texte Annonce pour facebook." in legende for legende in legendes)
    assert all(c.current_scheduled_at_denormalized is not None for c in cibles)
    assert all(c.id_generation_proposals is not None for c in cibles)
    media = (
        (
            await session.execute(
                select(PublicationMedia).where(
                    PublicationMedia.id_publications == publication.id_publications
                )
            )
        )
        .scalars()
        .all()
    )
    assert [m.carousel_position for m in media] == [1]
    # Une demande terminée ne se modifie plus, et ne crée pas deux publications.
    assert (await ecran.brief(id_demande, subject="Autre")).status_code == 409
    assert (
        await ecran.appeler("POST", f"/requests/{id_demande}/publication", json={})
    ).status_code == 409


async def test_la_publication_demande_un_texte_un_visuel_et_une_date_future(ecran: Ecran) -> None:
    sans_texte = (await ecran.ouvrir(platform_codes=["facebook"], subject="Annonce"))[
        "id_generation_requests"
    ]
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]
    futur = (datetime.now(UTC) + timedelta(days=2)).isoformat()

    r_texte = await ecran.appeler("POST", f"/requests/{sans_texte}/publication", json={})
    await ecran.brief(id_demande, schedule_mode="later", scheduled_at=None)
    r_sans_date = await ecran.appeler("POST", f"/requests/{id_demande}/publication", json={})
    await ecran.brief(
        id_demande,
        schedule_mode="later",
        scheduled_at=(datetime.now(UTC) - timedelta(days=1)).isoformat(),
    )
    r_passee = await ecran.appeler("POST", f"/requests/{id_demande}/publication", json={})
    await ecran.brief(id_demande, schedule_mode="later", scheduled_at=futur)

    assert [r.status_code for r in (r_texte, r_sans_date, r_passee)] == [422, 422, 422]
    assert "Aucun texte" in r_texte.json()["error"]["message"]
    assert "futur" in r_passee.json()["error"]["message"]


async def test_un_visuel_est_exige_sauf_pour_le_texte_seul(ecran: Ecran) -> None:
    sans_visuel = (await ecran.ouvrir(platform_codes=["facebook"], subject="Annonce"))[
        "id_generation_requests"
    ]
    await ecran.textes(sans_visuel)
    await ecran.brief(sans_visuel, schedule_mode="now")

    refus = await ecran.appeler("POST", f"/requests/{sans_visuel}/publication", json={})
    await ecran.brief(sans_visuel, format_code="text")
    accepte = await ecran.appeler("POST", f"/requests/{sans_visuel}/publication", json={})

    assert refus.status_code == 422
    assert "visuel" in refus.json()["error"]["message"]
    assert accepte.status_code == 200, accepte.text
    assert accepte.json()["status"] == "completed"


async def test_plus_de_dix_comptes_est_refuse_avec_un_message_clair(
    ecran: Ecran, session: AsyncSession
) -> None:
    plateforme = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "facebook"))
    ).scalar_one()
    statut = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()
    for numero in range(10):  # 10 comptes en plus : 11 avec celui de la fixture
        session.add(
            SocialAccount(
                id_social_platforms=plateforme.id_social_platforms,
                id_social_account_statuses_current=statut.id_social_account_statuses,
                account_external_id=f"page-{numero}",
                account_display_name=f"Page {numero}",
                credential_mode="own",
            )
        )
    await session.flush()
    corps = await ecran.demande_prete()
    quand = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    await ecran.brief(corps["id_generation_requests"], schedule_mode="later", scheduled_at=quand)
    reponse = await ecran.appeler(
        "POST", f"/requests/{corps['id_generation_requests']}/publication", json={}
    )
    assert reponse.status_code == 422
    message = reponse.json()["error"]["message"]
    assert "au plus 10 comptes" in message


async def test_envoyer_a_la_validation_exige_une_date_et_des_comptes(
    ecran: Ecran, session: AsyncSession
) -> None:
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]
    await ecran.brief(id_demande, schedule_mode="later", scheduled_at=None)
    sans_date = await ecran.appeler(
        "POST", f"/requests/{id_demande}/publication", json={"submit_for_validation": True}
    )
    assert sans_date.status_code == 422
    assert "date" in sans_date.json()["error"]["message"]

    quand = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    await ecran.brief(id_demande, schedule_mode="later", scheduled_at=quand)
    soumise = await ecran.appeler(
        "POST", f"/requests/{id_demande}/publication", json={"submit_for_validation": True}
    )
    assert soumise.status_code == 200, soumise.text
    from app.modules.publications.models_cibles import PublicationRecord, PublicationStatus

    publication = await session.get(PublicationRecord, soumise.json()["id_publications"])
    assert publication is not None
    statut = await session.get(PublicationStatus, publication.id_publication_statuses)
    assert statut is not None and statut.code == "pending_review"


async def test_envoyer_a_la_validation_des_approbation_sans_date(
    ecran: Ecran, session: AsyncSession
) -> None:
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]
    await ecran.brief(id_demande, schedule_mode="now", scheduled_at=None)
    soumise = await ecran.appeler(
        "POST", f"/requests/{id_demande}/publication", json={"submit_for_validation": True}
    )
    assert soumise.status_code == 200, soumise.text
    from app.modules.publications.models_cibles import PublicationRecord, PublicationStatus

    publication = await session.get(PublicationRecord, soumise.json()["id_publications"])
    assert publication is not None
    statut = await session.get(PublicationStatus, publication.id_publication_statuses)
    assert statut is not None and statut.code == "pending_review"


# --- historique (qui, quoi, quand, comment) ---------------------------------


async def test_l_historique_dit_qui_quoi_quand_comment(ecran: Ecran) -> None:
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]
    en_cours = (await ecran.ouvrir(subject="Brouillon", format_code="text"))[
        "id_generation_requests"
    ]

    liste = (await ecran.appeler("GET", "/requests")).json()

    assert liste["total"] == 2
    par_id = {d["id_generation_requests"]: d for d in liste["items"]}
    complete = par_id[id_demande]
    assert complete["subject"] == "Les avantages du cloud AWS"
    assert complete["created_by_name"]
    assert complete["platform_codes"] == ["facebook", "instagram"]
    assert (complete["runs_count"], complete["failed_runs_count"]) == (2, 0)
    assert float(complete["total_cost_usd"]) == pytest.approx(0.0412)
    assert complete["models"] == ["essai/image", "essai/texte"]
    assert (complete["has_texts"], complete["has_visual"]) == (True, True)
    assert complete["can_resume"] is True
    assert par_id[en_cours]["runs_count"] == 0
    # Le plus récemment touché vient en premier.
    assert liste["items"][0]["id_generation_requests"] == en_cours


async def test_l_historique_filtre_par_etat_sujet_et_format(ecran: Ecran) -> None:
    await ecran.demande_prete()
    termine = await ecran.demande_prete(subject="Webinaire data")
    quand = (datetime.now(UTC) + timedelta(days=3)).isoformat()
    await ecran.brief(termine["id_generation_requests"], schedule_mode="later", scheduled_at=quand)
    await ecran.appeler(
        "POST", f"/requests/{termine['id_generation_requests']}/publication", json={}
    )

    en_cours = (await ecran.appeler("GET", "/requests", params={"status": "in_progress"})).json()
    finies = (await ecran.appeler("GET", "/requests", params={"status": "completed"})).json()
    cherche = (await ecran.appeler("GET", "/requests", params={"q": "webinaire"})).json()
    formats = (await ecran.appeler("GET", "/requests", params={"format": "reel"})).json()

    assert (en_cours["total"], finies["total"], cherche["total"], formats["total"]) == (1, 1, 1, 0)
    assert finies["items"][0]["can_resume"] is False
    assert finies["items"][0]["id_publications"] is not None


async def test_voir_les_generations_des_autres_demande_la_relecture(
    ecran: Ecran, autre_ecran: Ecran, relecteur: Ecran
) -> None:
    await ecran.ouvrir(subject="De l'auteur")

    refus = await autre_ecran.appeler("GET", "/requests", params={"scope": "all"})
    tout = await relecteur.appeler("GET", "/requests", params={"scope": "all"})
    siennes = await relecteur.appeler("GET", "/requests")

    assert refus.status_code == 403
    assert tout.json()["total"] == 1
    assert tout.json()["items"][0]["can_resume"] is False
    assert siennes.json()["total"] == 0


async def test_un_essai_montre_les_prompts_envoyes(ecran: Ecran) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Cloud AWS"))[
        "id_generation_requests"
    ]
    corps = (await ecran.textes(id_demande))[0].json()
    id_essai = corps["runs"][0]["id_generation_runs"]

    essai = (await ecran.appeler("GET", f"/runs/{id_essai}")).json()

    assert "Réseaux attendus comme clés exactes : facebook" in essai["rendered_system_prompt"]
    assert "Cloud AWS" in essai["rendered_user_prompt"]
    assert essai["variables_values"]["networks"] == ["facebook"]
    assert essai["system_prompt_label"].startswith("v")


async def test_un_essai_reste_lisible_par_son_relecteur_seulement(
    ecran: Ecran, autre_ecran: Ecran, relecteur: Ecran
) -> None:
    id_demande = (await ecran.ouvrir(platform_codes=["facebook"], subject="Cloud AWS"))[
        "id_generation_requests"
    ]
    id_essai = (await ecran.textes(id_demande))[0].json()["runs"][0]["id_generation_runs"]

    autre = await autre_ecran.appeler("GET", f"/runs/{id_essai}")
    relu = await relecteur.appeler("GET", f"/runs/{id_essai}")

    assert (autre.status_code, relu.status_code) == (404, 200)


async def test_une_demande_archivee_sort_de_l_historique_mais_garde_ses_essais(
    ecran: Ecran, session: AsyncSession
) -> None:
    corps = await ecran.demande_prete()
    id_demande = corps["id_generation_requests"]

    supprime = await ecran.appeler("DELETE", f"/requests/{id_demande}")

    assert supprime.status_code == 204
    assert (await ecran.appeler("GET", "/requests")).json()["total"] == 0
    assert (await ecran.appeler("GET", f"/requests/{id_demande}")).status_code == 404
    essais = (
        (
            await session.execute(
                select(GenerationRun).where(GenerationRun.id_generation_requests == id_demande)
            )
        )
        .scalars()
        .all()
    )
    assert len(essais) == 2


async def test_ouvrir_l_ecran_sans_rien_saisir_reprend_la_demande_vierge(ecran: Ecran) -> None:
    premiere = await ecran.ouvrir()
    seconde = await ecran.ouvrir()
    avec_sujet = await ecran.ouvrir(subject="Cloud AWS")
    apres = await ecran.ouvrir()

    assert premiere["id_generation_requests"] == seconde["id_generation_requests"]
    assert avec_sujet["id_generation_requests"] != premiere["id_generation_requests"]
    # Une fois la demande commencée, l'écran en ouvre une nouvelle.
    await ecran.brief(premiere["id_generation_requests"], subject="Commencée")
    nouvelle = await ecran.ouvrir()
    assert nouvelle["id_generation_requests"] not in (
        premiere["id_generation_requests"],
        avec_sujet["id_generation_requests"],
    )
    assert apres["id_generation_requests"] == premiere["id_generation_requests"]


async def test_une_demande_vierge_n_entre_pas_dans_l_historique(ecran: Ecran) -> None:
    vierge = await ecran.ouvrir()
    commencee = await ecran.ouvrir(subject="Cloud AWS")

    liste = (await ecran.appeler("GET", "/requests")).json()

    assert [d["id_generation_requests"] for d in liste["items"]] == [
        commencee["id_generation_requests"]
    ]
    assert vierge["id_generation_requests"] != commencee["id_generation_requests"]
