"""Prompts système et gabarits : variables, versions, langue, liens, tâches lues."""

import base64
from collections.abc import Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.modules.ai_models.constants import (
    CREATE_PUBLICATIONS,
    MANAGE_AI_MODELS,
    UNFILLED_VARIABLE_TEXT,
)
from app.modules.ai_models.models import (
    AiModel,
    AiPrompt,
    AiTaskAssignment,
    OpenRouterApiKey,
)
from app.modules.media.models import Media, MediaReference, MediaReferenceNature
from app.modules.referentials.models import Language, PublicationType
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/openrouter"
APPEL = "app.modules.ai_models.openrouter_client.run_chat_completion"
IMAGE = "data:image/png;base64," + base64.b64encode(b"image-d-essai").decode()


class Api:
    """Raccourcis d'appel avec les droits de gestion des modèles."""

    def __init__(self, client: AsyncClient, session: AsyncSession, entetes: dict[str, str]):
        self.client = client
        self.session = session
        self.entetes = entetes

    async def lister(self, kind: str, task: str) -> list[dict[str, Any]]:
        reponse = await self.client.get(
            f"{BASE}/prompts", params={"kind": kind, "task_code": task}, headers=self.entetes
        )
        assert reponse.status_code == 200, reponse.text
        return reponse.json()

    async def en_service(self, kind: str, task: str, langue: str = "fr") -> dict[str, Any]:
        return next(
            p
            for p in await self.lister(kind, task)
            if p["is_default"] and p["language_code"] == langue
        )

    async def creer(self, **champs: Any) -> Response:
        corps = {
            "prompt_kind": "template",
            "task_code": "publication_description",
            "title": "Essai",
            "content": "Texte d'essai",
            **champs,
        }
        return await self.client.post(f"{BASE}/prompts", json=corps, headers=self.entetes)

    async def cree(self, **champs: Any) -> dict[str, Any]:
        reponse = await self.creer(**champs)
        assert reponse.status_code == 201, reponse.text
        return reponse.json()

    async def modifier(self, id_prompt: int, **champs: Any) -> Response:
        return await self.client.patch(
            f"{BASE}/prompts/{id_prompt}", json=champs, headers=self.entetes
        )

    async def modifie(self, id_prompt: int, **champs: Any) -> dict[str, Any]:
        reponse = await self.modifier(id_prompt, **champs)
        assert reponse.status_code == 200, reponse.text
        return reponse.json()

    async def langue(self, code: str) -> int:
        return (
            await self.session.execute(select(Language.id_languages).where(Language.code == code))
        ).scalar_one()

    async def modele(
        self,
        identifiant: str,
        sorties: tuple[str, ...] = ("text",),
        active: bool = True,
        entrees: tuple[str, ...] = ("text",),
        tarif: str | None = None,
    ) -> int:
        modele = AiModel(
            openrouter_model_id=identifiant,
            name=identifiant.upper(),
            provider_slug="essai",
            input_modalities_json=list(entrees),
            output_modalities_json=list(sorties),
            pricing_prompt=tarif,
            pricing_completion=tarif,
            is_enabled=active,
        )
        self.session.add(modele)
        await self.session.flush()
        return modele.id_ai_models

    async def nature(self, code: str) -> int:
        return (
            await self.session.execute(
                select(MediaReferenceNature.id_media_reference_natures).where(
                    MediaReferenceNature.code == code
                )
            )
        ).scalar_one()

    async def reference(self, nom: str, nature: str) -> int:
        """Un média de référence de cette nature, tel que le générateur le propose."""
        media = Media(
            storage_key=f"essai/{nom}.png",
            file_type="image/png",
            source="generated",
            display_name=nom,
            size_bytes=10,
        )
        self.session.add(media)
        await self.session.flush()
        reference = MediaReference(
            id_media=media.id_media,
            id_media_reference_natures=await self.nature(nature),
            label=nom,
        )
        self.session.add(reference)
        await self.session.flush()
        return reference.id_media_references

    async def preparer_generation(self) -> None:
        """Une clé Standard factice et un modèle affecté à chaque génération."""
        self.session.add(
            OpenRouterApiKey(
                key_kind="standard",
                api_key_encrypted=encrypt_token("sk-or-v1-factice-pour-les-tests"),
                key_masked="sk-or-v1-••••test",
            )
        )
        for tache, identifiant, sorties in (
            ("text-generation", "essai/texte-affecte", ("text",)),
            ("image-generation", "essai/image-affecte", ("image",)),
        ):
            id_modele = await self.modele(identifiant, sorties)
            affectation = (
                await self.session.execute(
                    select(AiTaskAssignment).where(AiTaskAssignment.task_code == tache)
                )
            ).scalar_one_or_none()
            if affectation is None:
                self.session.add(AiTaskAssignment(task_code=tache, id_ai_models=id_modele))
            else:
                affectation.id_ai_models = id_modele
        await self.session.flush()

    async def generer_textes(
        self, usage: dict[str, Any] | None = None, **champs: Any
    ) -> tuple[dict[str, Any], str, str, str]:
        """Génère et renvoie la réponse, le message système, le message utilisateur, le modèle."""
        faux = AsyncMock(
            return_value={"choices": [{"message": {"content": "{}"}}], "usage": usage or {}}
        )
        with patch(APPEL, new=faux):
            reponse = await self.client.post(
                f"{BASE}/generation/texts",
                json={"subject": "Formation cloud", "networks": ["linkedin"], **champs},
                headers=self.entetes,
            )
        assert reponse.status_code == 200, reponse.text
        envoi = faux.await_args.kwargs
        systeme, utilisateur = envoi["messages"]
        return reponse.json(), systeme["content"], utilisateur["content"], envoi["model"]

    async def generer_visuel(
        self, usage: dict[str, Any] | None = None, **champs: Any
    ) -> tuple[str, str, str]:
        faux = AsyncMock(
            return_value={"choices": [{"message": {"images": [IMAGE]}}], "usage": usage or {}}
        )
        with patch(APPEL, new=faux):
            reponse = await self.client.post(
                f"{BASE}/generation/visual",
                json={"subject": "Atelier data", **champs},
                headers=self.entetes,
            )
        assert reponse.status_code == 200, reponse.text
        envoi = faux.await_args.kwargs
        systeme, utilisateur = envoi["messages"]
        return systeme["content"], str(utilisateur["content"]), envoi["model"]


@pytest.fixture
async def api(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Api:
    admin = await fabrique_utilisateur(droits=[MANAGE_AI_MODELS, CREATE_PUBLICATIONS])
    return Api(client, session, entete(await connexion(admin.email)))


# --- IA-1 : aucun marqueur ne part au modèle --------------------------------


async def test_la_generation_de_texte_n_envoie_aucun_marqueur(api: Api) -> None:
    await api.preparer_generation()

    _, systeme, utilisateur, _ = await api.generer_textes()

    # Le gabarit de départ cite cinq variables dont trois ne sont pas remplies.
    assert "{{" not in systeme + utilisateur
    assert UNFILLED_VARIABLE_TEXT in utilisateur
    assert "N'invente rien" in systeme
    assert "format : image" in utilisateur


async def test_la_generation_d_image_n_envoie_aucun_marqueur(api: Api) -> None:
    await api.preparer_generation()

    systeme, utilisateur, _ = await api.generer_visuel()

    assert "{{" not in systeme + utilisateur
    assert "Atelier data" in utilisateur
    assert UNFILLED_VARIABLE_TEXT in utilisateur
    assert "N'invente rien" in systeme


async def test_les_marqueurs_d_un_prompt_systeme_sont_traites(api: Api) -> None:
    await api.preparer_generation()
    systeme_actuel = await api.en_service("system", "publication_description")
    await api.modifie(
        systeme_actuel["id_ai_prompts"], content="Écris pour {{ public }} en {{ton}}."
    )
    gabarit = await api.en_service("template", "publication_description")
    await api.modifie(gabarit["id_ai_prompts"], content="Sujet : {{ sujet }}.")

    _, systeme, utilisateur, _ = await api.generer_textes(subject="Guide {{brut}}")

    assert f"Écris pour {UNFILLED_VARIABLE_TEXT} en Professionnel" in systeme
    # Une variable écrite avec des espaces est remplie, et le brief n'est pas réinterprété.
    assert "Sujet : Guide {{brut}}." in utilisateur


async def test_sans_variable_manquante_aucune_consigne_n_est_ajoutee(api: Api) -> None:
    await api.preparer_generation()
    gabarit = await api.en_service("template", "publication_description")
    await api.modifie(gabarit["id_ai_prompts"], content="Sujet : {{sujet}}.")

    _, systeme, utilisateur, _ = await api.generer_textes()

    assert UNFILLED_VARIABLE_TEXT not in systeme + utilisateur


# --- IA-2 : modifier garde l'ancienne version -------------------------------


async def test_modifier_le_texte_cree_une_version_et_garde_l_ancienne(api: Api) -> None:
    ancien = await api.en_service("template", "publication_description")

    nouveau = await api.modifie(ancien["id_ai_prompts"], content="Nouveau texte")

    assert nouveau["id_ai_prompts"] != ancien["id_ai_prompts"]
    assert nouveau["version_number"] == ancien["version_number"] + 1
    assert nouveau["is_default"] is True
    versions = {
        p["id_ai_prompts"]: p for p in await api.lister("template", "publication_description")
    }
    conserve = versions[ancien["id_ai_prompts"]]
    assert conserve["content"] == ancien["content"]
    assert conserve["is_default"] is False


async def test_modifier_sans_mettre_en_service_laisse_l_ancienne_en_service(api: Api) -> None:
    ancien = await api.en_service("template", "publication_description")

    brouillon = await api.modifie(ancien["id_ai_prompts"], content="Essai", is_default=False)

    assert brouillon["is_default"] is False
    en_service = await api.en_service("template", "publication_description")
    assert en_service["id_ai_prompts"] == ancien["id_ai_prompts"]


async def test_titre_seul_ou_rien_ne_cree_pas_de_version(api: Api) -> None:
    ancien = await api.en_service("template", "publication_description")
    total = len(await api.lister("template", "publication_description"))

    renomme = await api.modifie(
        ancien["id_ai_prompts"], title="Autre titre", content=ancien["content"]
    )
    inchange = await api.modifie(ancien["id_ai_prompts"], content=ancien["content"])

    assert renomme["id_ai_prompts"] == inchange["id_ai_prompts"] == ancien["id_ai_prompts"]
    assert renomme["title"] == "Autre titre"
    assert len(await api.lister("template", "publication_description")) == total


async def test_un_titre_seul_peut_mettre_en_service(api: Api) -> None:
    autre = next(
        p for p in await api.lister("system", "publication_description") if not p["is_default"]
    )

    resultat = await api.modifie(autre["id_ai_prompts"], is_default=True)

    assert resultat["id_ai_prompts"] == autre["id_ai_prompts"]
    en_service = await api.en_service("system", "publication_description")
    assert en_service["id_ai_prompts"] == autre["id_ai_prompts"]


# --- IA-5 : langue par version ----------------------------------------------


async def test_les_prompts_repris_sont_en_francais(api: Api) -> None:
    prompts = await api.lister("template", "publication_description")
    assert {p["language_code"] for p in prompts} == {"fr"}


async def test_une_version_en_service_par_langue(api: Api) -> None:
    francais = await api.en_service("template", "publication_description")

    anglais = await api.cree(
        content="Write about {{sujet}}", id_languages=await api.langue("en"), is_default=True
    )

    assert anglais["language_label"] == "Anglais"
    assert (await api.en_service("template", "publication_description", "fr"))[
        "id_ai_prompts"
    ] == francais["id_ai_prompts"]
    assert (await api.en_service("template", "publication_description", "en"))[
        "id_ai_prompts"
    ] == anglais["id_ai_prompts"]


async def test_la_base_refuse_deux_versions_en_service_dans_une_langue(api: Api) -> None:
    francais = await api.en_service("template", "publication_description")
    with pytest.raises(IntegrityError):
        await api.session.execute(
            text(
                "INSERT INTO ai_prompts (prompt_kind, task_code, title, version_number, content,"
                " is_default, id_languages) VALUES ('template', 'publication_description', 'x',"
                " 999, 'x', true, :langue)"
            ),
            {"langue": francais["id_languages"]},
        )


async def test_la_base_reserve_les_liens_aux_gabarits(api: Api) -> None:
    with pytest.raises(IntegrityError):
        await api.session.execute(
            text(
                "UPDATE ai_prompts SET id_publication_types ="
                " (SELECT min(id_publication_types) FROM publication_types)"
                " WHERE prompt_kind = 'system'"
            )
        )


async def test_changer_la_langue_cree_une_version_hors_service(api: Api) -> None:
    francais = await api.en_service("template", "publication_description")

    anglais = await api.modifie(francais["id_ai_prompts"], id_languages=await api.langue("en"))

    assert anglais["language_code"] == "en"
    assert anglais["is_default"] is False
    assert (await api.en_service("template", "publication_description"))[
        "id_ai_prompts"
    ] == francais["id_ai_prompts"]


async def test_la_generation_prend_la_langue_demandee_sinon_le_francais(api: Api) -> None:
    await api.preparer_generation()
    anglais = await api.cree(
        content="Write about {{sujet}}", id_languages=await api.langue("en"), is_default=True
    )

    reponse_en, _, message_en, _ = await api.generer_textes(language="Anglais")
    _, _, message_fr, _ = await api.generer_textes(language="Français")
    _, _, message_inconnu, _ = await api.generer_textes(language="Italien")

    assert "Write about Formation cloud" in message_en
    assert reponse_en["template_prompt_label"].startswith(f"v{anglais['version_number']} ")
    assert "Rédige un post de lancement" in message_fr
    assert "Rédige un post de lancement" in message_inconnu


async def test_le_contexte_suit_la_langue(api: Api) -> None:
    anglais = await api.cree(content="Write", id_languages=await api.langue("en"), is_default=True)

    reponse = await api.client.get(
        f"{BASE}/generation/context", params={"language": "Anglais"}, headers=api.entetes
    )

    assert reponse.json()["text_template_prompt"]["id_ai_prompts"] == anglais["id_ai_prompts"]


# --- IA-5 : prompt système lié, type de publication, modèle -----------------


async def test_un_gabarit_porte_ses_liens(api: Api) -> None:
    systeme = await api.en_service("system", "publication_description")
    id_modele = await api.modele("essai/gabarit")
    id_type = (
        await api.session.execute(
            select(PublicationType.id_publication_types).where(PublicationType.code == "campaign")
        )
    ).scalar_one()

    cree = await api.cree(
        id_ai_prompts_system=systeme["id_ai_prompts"],
        id_publication_types=id_type,
        id_ai_models_default=id_modele,
    )

    assert cree["system_prompt_label"].startswith(f"v{systeme['version_number']} ")
    assert cree["publication_type_label"] == "Campagne"
    assert cree["default_model_name"] == "ESSAI/GABARIT"

    # Un lien absent est conservé, un lien à null est retiré, dans une nouvelle version.
    texte = await api.modifie(cree["id_ai_prompts"], content="Autre")
    assert texte["id_ai_models_default"] == id_modele
    retire = await api.modifie(texte["id_ai_prompts"], id_ai_models_default=None)
    assert retire["id_ai_prompts"] != texte["id_ai_prompts"]
    assert retire["id_ai_models_default"] is None
    assert retire["id_publication_types"] == id_type


async def test_les_liens_invalides_sont_refuses(api: Api) -> None:
    autre_tache = await api.en_service("system", "message_reply")
    systeme = await api.en_service("system", "publication_description")
    gabarit = await api.en_service("template", "publication_description")
    image = await api.modele("essai/image", ("image",))
    inactif = await api.modele("essai/inactif", active=False)
    anglais = await api.langue("en")

    refus = [
        await api.creer(id_ai_prompts_system=autre_tache["id_ai_prompts"]),
        await api.creer(id_ai_prompts_system=gabarit["id_ai_prompts"]),
        await api.creer(id_ai_prompts_system=systeme["id_ai_prompts"], id_languages=anglais),
        await api.creer(id_ai_models_default=image),
        await api.creer(id_ai_models_default=inactif),
        await api.creer(id_ai_models_default=999_999),
        await api.creer(id_publication_types=999_999),
        await api.creer(id_languages=999_999),
        await api.creer(prompt_kind="system", id_ai_models_default=await api.modele("essai/ok")),
        await api.modifier(systeme["id_ai_prompts"], id_ai_prompts_system=systeme["id_ai_prompts"]),
    ]

    assert [r.status_code for r in refus] == [422] * len(refus), [r.text for r in refus]


async def test_un_modele_desactive_ensuite_n_empeche_pas_de_corriger_le_texte(api: Api) -> None:
    id_modele = await api.modele("essai/bientot-inactif")
    cree = await api.cree(id_ai_models_default=id_modele)
    (await api.session.get_one(AiModel, id_modele)).is_enabled = False
    await api.session.flush()

    corrige = await api.modifie(cree["id_ai_prompts"], content="Corrigé")

    assert corrige["id_ai_models_default"] == id_modele
    assert corrige["is_default_model_enabled"] is False


async def test_la_generation_suit_le_lien_et_le_modele_du_gabarit(api: Api) -> None:
    await api.preparer_generation()
    variante = next(
        p for p in await api.lister("system", "publication_description") if not p["is_default"]
    )
    id_modele = await api.modele("essai/modele-du-gabarit")
    await api.cree(
        content="Sujet : {{sujet}}",
        id_ai_prompts_system=variante["id_ai_prompts"],
        id_ai_models_default=id_modele,
        is_default=True,
    )

    reponse, systeme, _, modele = await api.generer_textes()
    _, _, _, modele_choisi = await api.generer_textes(model_id="essai/texte-affecte")
    contexte = (await api.client.get(f"{BASE}/generation/context", headers=api.entetes)).json()

    assert variante["content"] in systeme
    assert modele == "essai/modele-du-gabarit"
    assert reponse["system_prompt_label"].startswith(f"v{variante['version_number']} ")
    # Le choix fait dans le générateur l'emporte sur le modèle du gabarit.
    assert modele_choisi == "essai/texte-affecte"
    assert contexte["text_model"]["model_id"] == "essai/modele-du-gabarit"
    assert contexte["text_model"]["is_from_template"] is True
    assert contexte["image_model"]["is_from_template"] is False


async def test_un_modele_de_gabarit_desactive_rend_la_main_a_la_tache(api: Api) -> None:
    await api.preparer_generation()
    id_modele = await api.modele("essai/eteint")
    await api.cree(content="x", id_ai_models_default=id_modele, is_default=True)
    (await api.session.get_one(AiModel, id_modele)).is_enabled = False
    await api.session.flush()

    _, _, _, modele = await api.generer_textes()

    assert modele == "essai/texte-affecte"


async def test_l_anglais_prefere_son_prompt_systeme_au_lien_du_gabarit_francais(api: Api) -> None:
    await api.preparer_generation()
    francais = await api.en_service("system", "publication_description")
    gabarit = await api.en_service("template", "publication_description")
    await api.modifie(gabarit["id_ai_prompts"], id_ai_prompts_system=francais["id_ai_prompts"])
    await api.cree(
        prompt_kind="system",
        content="You write for the academy.",
        id_languages=await api.langue("en"),
        is_default=True,
    )

    _, systeme, _, _ = await api.generer_textes(language="Anglais")

    assert "You write for the academy." in systeme


async def test_la_retouche_suit_aussi_le_modele_du_gabarit(api: Api) -> None:
    await api.preparer_generation()
    id_modele = await api.modele(
        "essai/image-du-gabarit", ("image", "text"), entrees=("text", "image")
    )
    await api.cree(
        task_code="image_generation",
        content="Visuel {{ratio}}",
        id_ai_models_default=id_modele,
        is_default=True,
    )

    _, _, modele = await api.generer_visuel(
        mode="retouch", retouch_instruction="Plus clair", source_image_url=IMAGE
    )

    assert modele == "essai/image-du-gabarit"


async def test_modifier_un_prompt_systeme_peut_entrainer_les_gabarits_lies(api: Api) -> None:
    systeme = await api.en_service("system", "publication_description")
    gabarit = await api.en_service("template", "publication_description")
    lie = await api.modifie(gabarit["id_ai_prompts"], id_ai_prompts_system=systeme["id_ai_prompts"])
    assert (await api.en_service("system", "publication_description"))[
        "linked_templates_count"
    ] == 1

    nouveau = await api.modifie(
        systeme["id_ai_prompts"], content="Nouveau rôle", repoint_linked_templates=True
    )

    suivant = await api.en_service("template", "publication_description")
    assert suivant["id_ai_prompts"] != lie["id_ai_prompts"]
    assert suivant["id_ai_prompts_system"] == nouveau["id_ai_prompts"]
    assert suivant["content"] == lie["content"]
    # L'ancienne version du gabarit garde son ancien lien.
    ancienne = await api.session.get_one(AiPrompt, lie["id_ai_prompts"])
    assert ancienne.id_ai_prompts_system == systeme["id_ai_prompts"]


async def test_sans_report_les_gabarits_gardent_l_ancien_prompt_systeme(api: Api) -> None:
    systeme = await api.en_service("system", "publication_description")
    gabarit = await api.en_service("template", "publication_description")
    lie = await api.modifie(gabarit["id_ai_prompts"], id_ai_prompts_system=systeme["id_ai_prompts"])

    await api.modifie(systeme["id_ai_prompts"], content="Nouveau rôle")

    assert (await api.en_service("template", "publication_description"))["id_ai_prompts"] == lie[
        "id_ai_prompts"
    ]


async def test_un_prompt_systeme_lie_ne_se_supprime_pas(api: Api) -> None:
    systeme = await api.en_service("system", "publication_description")
    gabarit = await api.en_service("template", "publication_description")
    lie = await api.modifie(gabarit["id_ai_prompts"], id_ai_prompts_system=systeme["id_ai_prompts"])

    refus = await api.client.delete(
        f"{BASE}/prompts/{systeme['id_ai_prompts']}", headers=api.entetes
    )
    await api.modifie(lie["id_ai_prompts"], id_ai_prompts_system=None)
    accepte = await api.client.delete(
        f"{BASE}/prompts/{systeme['id_ai_prompts']}", headers=api.entetes
    )

    assert refus.status_code == 409, refus.text
    assert accepte.status_code == 204, accepte.text
    # L'ancienne version du gabarit signale que son prompt système a disparu.
    ancienne = next(
        p
        for p in await api.lister("template", "publication_description")
        if p["id_ai_prompts"] == lie["id_ai_prompts"]
    )
    assert ancienne["is_system_prompt_deleted"] is True


async def test_les_options_listent_langues_et_types(api: Api) -> None:
    reponse = await api.client.get(f"{BASE}/prompts/options", headers=api.entetes)

    corps = reponse.json()
    assert [la["code"] for la in corps["languages"]] == ["fr", "en"]
    assert [t["code"] for t in corps["publication_types"]] == [
        "campaign",
        "event_promotion",
        "webinar_registration",
        "training_highlight",
        "other",
    ]


async def test_les_options_demandent_le_droit_de_gestion(
    client: AsyncClient,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    simple = await fabrique_utilisateur()
    reponse = await client.get(
        f"{BASE}/prompts/options", headers=entete(await connexion(simple.email))
    )
    assert reponse.status_code == 403


# --- IA-6 : tâches que la génération ne lit pas -----------------------------


async def test_les_taches_disent_si_la_generation_les_lit(api: Api) -> None:
    reponse = await api.client.get(
        f"{BASE}/prompts/tasks", params={"kind": "template"}, headers=api.entetes
    )

    taches = {t["code"]: t for t in reponse.json()}
    assert {code for code, t in taches.items() if t["is_read_by_generation"]} == {
        "publication_description",
        "image_generation",
        "reference_media_usage",
    }
    assert taches["publication_description"]["default_language_codes"] == ["fr"]
    assert taches["rag_synthesis"]["default_language_codes"] == []


# --- Retours de revue (PR 44) -----------------------------------------------


async def test_un_modele_de_gabarit_qui_ne_lit_pas_les_images_cede_la_place(api: Api) -> None:
    await api.preparer_generation()
    texte_seul = await api.modele("essai/image-sans-entree", ("image",), entrees=("text",))
    await api.cree(
        task_code="image_generation",
        content="Visuel {{ratio}}",
        id_ai_models_default=texte_seul,
        is_default=True,
    )

    _, _, sans_image = await api.generer_visuel()
    _, _, retouche = await api.generer_visuel(
        mode="retouch", retouch_instruction="Plus clair", source_image_url=IMAGE
    )

    assert sans_image == "essai/image-sans-entree"
    assert retouche == "essai/image-affecte"


async def test_le_cout_n_est_estime_que_pour_le_modele_appele(api: Api) -> None:
    await api.preparer_generation()
    cher = await api.modele("essai/cher", tarif="0.01")
    await api.cree(content="x", id_ai_models_default=cher, is_default=True)
    usage = {"prompt_tokens": 100, "completion_tokens": 50}

    reponse_gabarit, *_ = await api.generer_textes(usage=usage)
    reponse_inconnu, *_ = await api.generer_textes(usage=usage, model_id="ailleurs/inconnu")

    assert reponse_gabarit["cost_usd"] == pytest.approx(1.5)
    # Un modèle absent du catalogue ne reçoit pas le tarif du gabarit.
    assert reponse_inconnu["cost_usd"] == 0.0


async def _gabarit_lie_a_un_systeme_archive(api: Api) -> dict[str, Any]:
    """Un gabarit hors service dont le prompt système lié est ensuite archivé."""
    systeme = await api.cree(prompt_kind="system", content="Rôle")
    gabarit = await api.cree(content="Texte", id_ai_prompts_system=systeme["id_ai_prompts"])
    supprime = await api.client.delete(
        f"{BASE}/prompts/{systeme['id_ai_prompts']}", headers=api.entetes
    )
    assert supprime.status_code == 204, supprime.text
    return gabarit


async def test_un_gabarit_au_lien_archive_ne_passe_pas_en_service(api: Api) -> None:
    gabarit = await _gabarit_lie_a_un_systeme_archive(api)

    par_activation = await api.client.post(
        f"{BASE}/prompts/{gabarit['id_ai_prompts']}/set-default", headers=api.entetes
    )
    par_modification = await api.modifier(gabarit["id_ai_prompts"], is_default=True)
    par_nouvelle_version = await api.modifier(
        gabarit["id_ai_prompts"], content="Autre texte", is_default=True
    )

    assert [r.status_code for r in (par_activation, par_modification, par_nouvelle_version)] == [
        409,
        409,
        409,
    ]
    assert "supprimé" in par_activation.json()["error"]["message"]
    assert (await api.en_service("template", "publication_description"))["id_ai_prompts"] != (
        gabarit["id_ai_prompts"]
    )


async def test_le_lien_archive_reste_lisible_et_se_retire_pour_mettre_en_service(
    api: Api,
) -> None:
    gabarit = await _gabarit_lie_a_un_systeme_archive(api)

    lu = next(
        p
        for p in await api.lister("template", "publication_description")
        if p["id_ai_prompts"] == gabarit["id_ai_prompts"]
    )
    sans_lien = await api.modifie(
        gabarit["id_ai_prompts"], id_ai_prompts_system=None, is_default=True
    )

    assert lu["is_system_prompt_deleted"] is True
    assert sans_lien["is_default"] is True
    assert sans_lien["id_ai_prompts_system"] is None


# --- Consignes des médias de référence --------------------------------------

CONSIGNES = "reference_media_usage"


async def test_les_consignes_de_depart_existent_pour_les_logos_et_les_personnes(api: Api) -> None:
    consignes = await api.lister("template", CONSIGNES)

    assert {c["media_nature_label"]: c["is_default"] for c in consignes} == {
        "Logo": True,
        "Personne": True,
    }
    assert {c["language_code"] for c in consignes} == {"fr"}
    assert {c["version_number"] for c in consignes} == {1}


async def test_cette_tache_n_existe_que_pour_les_gabarits(api: Api) -> None:
    gabarits = await api.client.get(
        f"{BASE}/prompts/tasks", params={"kind": "template"}, headers=api.entetes
    )
    systemes = await api.client.get(
        f"{BASE}/prompts/tasks", params={"kind": "system"}, headers=api.entetes
    )
    refus = await api.creer(prompt_kind="system", task_code=CONSIGNES)

    tache = next(t for t in gabarits.json() if t["code"] == CONSIGNES)
    assert tache["is_read_by_generation"] is True
    assert CONSIGNES not in [t["code"] for t in systemes.json()]
    assert refus.status_code == 422


async def test_la_nature_ne_se_choisit_que_pour_ces_consignes(api: Api) -> None:
    logo = await api.nature("logo")

    refus = [
        await api.creer(id_media_reference_natures=logo),
        await api.creer(task_code=CONSIGNES, id_media_reference_natures=999_999),
        await api.modifier(
            (await api.en_service("template", "publication_description"))["id_ai_prompts"],
            id_media_reference_natures=logo,
        ),
    ]

    assert [r.status_code for r in refus] == [422, 422, 422]


async def test_chaque_nature_a_sa_serie_de_versions_et_sa_version_en_service(api: Api) -> None:
    logo = await api.nature("logo")
    personne = await api.nature("personne")
    v1_logo = next(
        c for c in await api.lister("template", CONSIGNES) if c["media_nature_label"] == "Logo"
    )

    v2_logo = await api.modifie(v1_logo["id_ai_prompts"], content="Logos : {{medias}}")
    v3_personne = await api.cree(
        task_code=CONSIGNES, content="Gens : {{medias}}", id_media_reference_natures=personne
    )

    assert v2_logo["version_number"] == 2
    assert v2_logo["id_media_reference_natures"] == logo
    # La série des personnes continue la sienne, sans se mélanger à celle des logos.
    assert v3_personne["version_number"] == 2
    assert v3_personne["is_default"] is False
    en_service = [c for c in await api.lister("template", CONSIGNES) if c["is_default"]]
    assert sorted(c["media_nature_label"] for c in en_service) == ["Logo", "Personne"]
    assert next(c for c in en_service if c["media_nature_label"] == "Logo")["version_number"] == 2


async def test_la_base_garde_une_consigne_en_service_par_nature(api: Api) -> None:
    logo = await api.nature("logo")
    francais = await api.langue("fr")
    with pytest.raises(IntegrityError):
        await api.session.execute(
            text(
                "INSERT INTO ai_prompts (prompt_kind, task_code, title, version_number, content,"
                " is_default, id_languages, id_media_reference_natures) VALUES ('template',"
                " 'reference_media_usage', 'x', 99, 'x', true, :langue, :nature)"
            ),
            {"langue": francais, "nature": logo},
        )


async def test_les_consignes_s_ajoutent_selon_la_nature_des_medias_joints(api: Api) -> None:
    await api.preparer_generation()
    partenaires = [
        await api.reference("Logo Acme", "logo"),
        await api.reference("Logo Beta", "logo"),
    ]
    animateur = await api.reference("Dr Rakoto", "personne")

    systeme, utilisateur, _ = await api.generer_visuel(
        reference_media_ids=[*partenaires, animateur]
    )

    assert "Consignes pour les médias de référence" in systeme
    assert "Les logos fournis (Logo Acme, Logo Beta) sont ceux de partenaires" in systeme
    assert "doivent tous apparaître sur le flyer de « Atelier data »" in systeme
    assert "Les photos fournies (Dr Rakoto) montrent les animateurs ou intervenants" in systeme
    assert "{{" not in systeme + utilisateur
    # La liste des médias existante reste, avec les noms.
    assert "[Logo] Logo Acme" in systeme


async def test_sans_consigne_pour_la_nature_rien_n_est_ajoute(api: Api) -> None:
    await api.preparer_generation()
    lieu = await api.reference("Salle Nord", "lieu")

    systeme, _, _ = await api.generer_visuel(reference_media_ids=[lieu])
    sans_media, _, _ = await api.generer_visuel()

    assert "Consignes pour les médias de référence" not in systeme
    assert "[Lieu] Salle Nord" in systeme
    assert "Consignes pour les médias de référence" not in sans_media


async def test_une_consigne_sans_nature_sert_aux_natures_sans_consigne_propre(api: Api) -> None:
    await api.preparer_generation()
    await api.cree(
        task_code=CONSIGNES, content="Intégrer {{nombre}} élément(s) : {{medias}}.", is_default=True
    )
    lieu = await api.reference("Salle Nord", "lieu")
    logo = await api.reference("Logo Acme", "logo")

    systeme, _, _ = await api.generer_visuel(reference_media_ids=[lieu, logo])

    assert "Intégrer 1 élément(s) : Salle Nord." in systeme
    # Le logo garde sa consigne propre, pas celle par défaut.
    assert "Les logos fournis (Logo Acme)" in systeme
    assert "Intégrer 1 élément(s) : Logo Acme." not in systeme


async def test_une_consigne_archivee_n_est_plus_ajoutee(api: Api) -> None:
    await api.preparer_generation()
    logo = await api.reference("Logo Acme", "logo")
    consigne = next(
        c for c in await api.lister("template", CONSIGNES) if c["media_nature_label"] == "Logo"
    )
    supprime = await api.client.delete(
        f"{BASE}/prompts/{consigne['id_ai_prompts']}", headers=api.entetes
    )

    systeme, _, _ = await api.generer_visuel(reference_media_ids=[logo])

    assert supprime.status_code == 204
    assert "Consignes pour les médias de référence" not in systeme


async def test_la_retouche_n_ajoute_pas_de_consigne_de_medias(api: Api) -> None:
    await api.preparer_generation()
    logo = await api.reference("Logo Acme", "logo")

    systeme, _, _ = await api.generer_visuel(
        mode="retouch",
        retouch_instruction="Plus clair",
        source_image_url=IMAGE,
        reference_media_ids=[logo],
    )

    assert "Consignes pour les médias de référence" not in systeme
    assert "[Logo] Logo Acme" in systeme


async def test_les_options_listent_les_natures_de_medias(api: Api) -> None:
    corps = (await api.client.get(f"{BASE}/prompts/options", headers=api.entetes)).json()

    assert [n["code"] for n in corps["media_natures"]] == [
        "logo",
        "personne",
        "lieu",
        "objet",
        "fond",
    ]
