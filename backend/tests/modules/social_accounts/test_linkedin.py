"""Raccordement, renouvellement et lecture d'une Page LinkedIn. LinkedIn est simulé."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import decrypt_token, encrypt_token
from app.modules.notifications import veille
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts import linkedin_api, linkedin_collector, linkedin_connexion
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountToken,
    SocialPost,
)
from app.modules.social_accounts.schemas import LinkedinConnectRequest
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/social-accounts"
ORG = "urn:li:organization:42"


@dataclass
class FauxLinkedin:
    """Ce que LinkedIn répond pendant l'essai, et ce qu'on lui a demandé."""

    roles: list[tuple[str, str]] = field(default_factory=lambda: [("42", "ADMINISTRATOR")])
    jeton: dict[str, Any] = field(
        default_factory=lambda: {
            "access_token": "acces-1",
            "expires_in": 5_184_000,
            "refresh_token": "renouvellement-1",
            "refresh_token_expires_in": 31_536_000,
            "scope": "rw_organization_admin,r_organization_social,w_organization_social",
        }
    )
    statut_jeton: int = 200
    # Publications de la Page ; `None` : les trois du jeu d'essai.
    posts: list[dict[str, Any]] | None = None
    # Taille réelle des pages de résultats, avec un lien `next` tant qu'il en reste.
    par_page: int | None = None
    # Morceau de chemin → code HTTP à renvoyer à la place de la réponse.
    refus: dict[str, int] = field(default_factory=dict)
    appels: list[httpx.Request] = field(default_factory=list)

    def chemins(self) -> list[str]:
        return [r.url.raw_path.decode() for r in self.appels]

    def paginer(self, requete: httpx.Request, elements: list[Any]) -> httpx.Response:
        if self.par_page is None:
            return httpx.Response(200, json={"elements": elements})
        # `start` avance de `count` : on sert la page de ce rang, peut-être plus courte.
        rang = int(requete.url.params["start"]) // int(requete.url.params["count"])
        debut = rang * self.par_page
        liens = [{"rel": "next"}] if debut + self.par_page < len(elements) else []
        return httpx.Response(
            200,
            json={
                "elements": elements[debut : debut + self.par_page],
                "paging": {"links": liens},
            },
        )

    def repondre(self, requete: httpx.Request) -> httpx.Response:
        self.appels.append(requete)
        chemin = requete.url.raw_path.decode()
        for morceau, statut in self.refus.items():
            if morceau in chemin:
                return httpx.Response(statut, json={"message": "refusé", "status": statut})

        if chemin.startswith("/oauth/v2/accessToken"):
            if self.statut_jeton != 200:
                return httpx.Response(
                    self.statut_jeton,
                    json={"error": "invalid_request", "error_description": "refresh token revoked"},
                )
            return httpx.Response(200, json=self.jeton)
        if chemin.startswith("/oauth/v2/introspectToken"):
            return httpx.Response(
                200,
                json={"active": True, "scope": self.jeton["scope"], "expires_at": 2_000_000_000},
            )
        if chemin.startswith("/rest/organizationAcls"):
            elements = [
                {"organization": f"urn:li:organization:{n}", "role": role, "state": "APPROVED"}
                for n, role in self.roles
            ]
            return self.paginer(requete, elements)
        if chemin.startswith("/rest/organizations/"):
            return httpx.Response(
                200, json={"localizedName": "Datum Academy", "vanityName": "datumacademy"}
            )
        if chemin.startswith("/rest/networkSizes/"):
            return httpx.Response(200, json={"firstDegreeSize": 1234})
        if chemin.startswith("/rest/organizationalEntityShareStatistics"):
            if "timeIntervals" in chemin:
                hier = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
                depart = int((hier - timedelta(days=1)).timestamp() * 1000)
                return httpx.Response(
                    200,
                    json={
                        "elements": [
                            {
                                "timeRange": {"start": depart, "end": depart + 86_400_000},
                                "totalShareStatistics": {
                                    "impressionCount": 90,
                                    "uniqueImpressionsCount": 60,
                                    "likeCount": -1,
                                    "commentCount": 2,
                                    "shareCount": 3,
                                    "clickCount": 4,
                                },
                            }
                        ]
                    },
                )
            if "shares=List(" in chemin:
                return httpx.Response(
                    200,
                    json={
                        "elements": [
                            {
                                "share": "urn:li:share:1",
                                "totalShareStatistics": {"impressionCount": 50, "likeCount": 7},
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"elements": []})
        if chemin.startswith("/rest/posts"):
            if self.posts is not None:
                return self.paginer(requete, self.posts)
            return httpx.Response(
                200,
                json={
                    "elements": [
                        {
                            "id": "urn:li:share:1",
                            "commentary": r"Bonjour \(à tous\) {hashtag|\#|Datum}",
                            "lifecycleState": "PUBLISHED",
                            "publishedAt": 1_790_000_000_000,
                            "content": {"media": {"id": "urn:li:image:abc"}},
                        },
                        {
                            "id": "urn:li:ugcPost:2",
                            "commentary": "Vidéo",
                            "lifecycleState": "PUBLISHED",
                            "content": {"media": {"id": "urn:li:video:v"}},
                        },
                        {"id": "urn:li:share:3", "lifecycleState": "DRAFT"},
                    ]
                },
            )
        if chemin.startswith("/rest/images"):
            return httpx.Response(
                200, json={"results": {"urn:li:image:abc": {"downloadUrl": "https://img.test/a"}}}
            )
        return httpx.Response(404)


@pytest.fixture
def linkedin(monkeypatch: pytest.MonkeyPatch) -> FauxLinkedin:
    faux = FauxLinkedin()
    monkeypatch.setattr(
        linkedin_api,
        "nouveau_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(faux.repondre)),
    )
    reglages = get_settings()
    monkeypatch.setattr(reglages, "LINKEDIN_CLIENT_ID", "client-essai")
    monkeypatch.setattr(reglages, "LINKEDIN_CLIENT_SECRET", SecretStr("secret-essai"))
    monkeypatch.setattr(reglages, "LINKEDIN_REDIRECT_URI", "")
    return faux


@pytest.fixture
async def gestion(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> dict[str, str]:
    personne = await fabrique_utilisateur(droits=["manage_social_accounts"])
    return entete(await connexion(personne.email))


async def _plateforme(session: AsyncSession) -> SocialPlatform:
    plateforme = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "linkedin"))
    ).scalar_one()
    plateforme.supports_account_metrics = True
    await session.flush()
    return plateforme


async def _autoriser(client: AsyncClient, h: dict[str, str]) -> dict[str, Any]:
    reponse = await client.get(f"{BASE}/linkedin/authorization", headers=h)
    assert reponse.status_code == 200, reponse.text
    adresse = urlsplit(reponse.json()["authorization_url"])
    etat = parse_qs(adresse.query)["state"][0]
    reponse = await client.post(
        f"{BASE}/linkedin/pages", headers=h, json={"code": "code-essai", "state": etat}
    )
    assert reponse.status_code == 200, reponse.text
    return dict(reponse.json())


async def _raccorder(client: AsyncClient, h: dict[str, str]) -> int:
    pages = await _autoriser(client, h)
    reponse = await client.post(
        f"{BASE}/linkedin/connect",
        headers=h,
        json={"ticket": pages["ticket"], "organization_ids": ["42"]},
    )
    assert reponse.status_code == 200, reponse.text
    return int(reponse.json()[0]["id_social_accounts"])


async def _cles(session: AsyncSession, id_compte: int) -> list[SocialAccountToken]:
    return list(
        (
            await session.execute(
                select(SocialAccountToken)
                .where(SocialAccountToken.id_social_accounts == id_compte)
                .order_by(SocialAccountToken.id_social_account_tokens)
            )
        ).scalars()
    )


async def _etat(session: AsyncSession, id_compte: int) -> str:
    return (
        await session.execute(
            select(SocialAccountStatus.code)
            .join(
                SocialAccount,
                SocialAccount.id_social_account_statuses_current
                == SocialAccountStatus.id_social_account_statuses,
            )
            .where(SocialAccount.id_social_accounts == id_compte)
        )
    ).scalar_one()


async def test_l_adresse_d_autorisation_demande_les_permissions(
    client: AsyncClient, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    reponse = await client.get(f"{BASE}/linkedin/authorization", headers=gestion)
    adresse = urlsplit(reponse.json()["authorization_url"])
    parametres = parse_qs(adresse.query)

    assert adresse.netloc == "www.linkedin.com"
    assert parametres["client_id"] == ["client-essai"]
    assert parametres["redirect_uri"] == [
        f"{get_settings().PUBLIC_APP_URL.rstrip('/')}/reseaux/retour-linkedin"
    ]
    assert parametres["scope"] == [
        "rw_organization_admin r_organization_social w_organization_social"
    ]
    assert "secret-essai" not in reponse.text


async def test_sans_configuration_la_connexion_le_dit(
    client: AsyncClient, gestion: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "LINKEDIN_CLIENT_ID", "")
    reponse = await client.get(f"{BASE}/linkedin/authorization", headers=gestion)
    assert reponse.status_code == 400
    assert "linkedin_not_configured" in reponse.text


async def test_un_etat_forge_est_refuse_sans_appeler_linkedin(
    client: AsyncClient, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    reponse = await client.post(
        f"{BASE}/linkedin/pages", headers=gestion, json={"code": "c", "state": "forge"}
    )
    assert reponse.status_code == 400
    assert linkedin.appels == []


async def test_l_autorisation_d_une_personne_ne_sert_pas_a_une_autre(
    client: AsyncClient,
    linkedin: FauxLinkedin,
    gestion: dict[str, str],
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    pages = await _autoriser(client, gestion)
    autre = await fabrique_utilisateur(droits=["manage_social_accounts"])
    reponse = await client.post(
        f"{BASE}/linkedin/connect",
        headers=entete(await connexion(autre.email)),
        json={"ticket": pages["ticket"], "organization_ids": ["42"]},
    )
    assert reponse.status_code == 400


async def test_seules_les_pages_administrees_sont_proposees_sans_montrer_les_cles(
    client: AsyncClient, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    linkedin.roles.append(("7", "CONTENT_ADMINISTRATOR"))
    pages = await _autoriser(client, gestion)

    assert [p["organization_id"] for p in pages["pages"]] == ["42"]
    assert "acces-1" not in str(pages) and "renouvellement-1" not in str(pages)


async def test_sans_page_administree_le_message_l_explique(
    client: AsyncClient, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    linkedin.roles = []
    adresse = (await client.get(f"{BASE}/linkedin/authorization", headers=gestion)).json()
    etat = parse_qs(urlsplit(adresse["authorization_url"]).query)["state"][0]
    reponse = await client.post(
        f"{BASE}/linkedin/pages", headers=gestion, json={"code": "c", "state": etat}
    )
    assert reponse.status_code == 400
    assert "linkedin_no_page" in reponse.text


async def test_raccorder_puis_raccorder_a_nouveau_la_meme_page(
    client: AsyncClient, session: AsyncSession, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    compte = await _raccorder(client, gestion)
    fiche = (await client.get(f"{BASE}/{compte}", headers=gestion)).json()
    assert (fiche["platform_code"], fiche["account_external_id"]) == ("linkedin", "42")
    assert fiche["account_display_name"] == "Datum Academy"
    assert fiche["profile_url"] == "https://www.linkedin.com/company/datumacademy/"

    linkedin.jeton = {**linkedin.jeton, "access_token": "acces-2"}
    assert await _raccorder(client, gestion) == compte

    cles = await _cles(session, compte)
    assert [decrypt_token(c.access_token_encrypted) for c in cles] == ["acces-1", "acces-2"]
    assert cles[0].superseded_at is not None and cles[1].superseded_at is None
    assert cles[1].granted_api_permissions_json == {
        "scopes": ["rw_organization_admin", "r_organization_social", "w_organization_social"]
    }


async def test_verifier_releve_et_importe_une_page(
    client: AsyncClient, session: AsyncSession, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    await _plateforme(session)
    compte = await _raccorder(client, gestion)

    verification = await client.post(f"{BASE}/{compte}/verify", headers=gestion)
    assert verification.json()["verified"] is True, verification.text

    stats = (await client.post(f"{BASE}/{compte}/sync-statistics", headers=gestion)).json()
    assert stats["ok"] is True, stats
    mesures = stats["account"]["metrics"]
    # -1 « J'aime » + 2 commentaires + 3 partages + 4 clics.
    assert (mesures["followers"], mesures["reach"], mesures["views_30d"]) == (1234, 60, 90)
    assert mesures["interactions_30d"] == 8

    importe = (await client.post(f"{BASE}/{compte}/sync-posts", headers=gestion)).json()
    assert (importe["ok"], importe["imported_count"]) == (True, 2), importe
    posts = {p["post_external_id"]: p for p in importe["posts"]}
    premier = posts["urn:li:share:1"]
    assert premier["caption"] == "Bonjour (à tous) #Datum"
    assert premier["hashtags"] == ["#Datum"]
    assert (premier["view_count"], premier["reaction_count"]) == (50, 7)
    assert premier["format_code"] == "image"
    assert premier["media_url"] == "https://img.test/a"
    assert posts["urn:li:ugcPost:2"]["format_code"] == "video"

    # Les adresses gardent la forme Rest.li : parenthèses en clair, URN encodés.
    chemins = " ".join(linkedin.chemins())
    assert "organizationalEntity=urn%3Ali%3Aorganization%3A42" in chemins
    assert "timeIntervals=(timeRange:(start:" in chemins
    assert "shares=List(urn%3Ali%3Ashare%3A1)" in chemins
    assert "ugcPosts%5B0%5D=urn%3Ali%3AugcPost%3A2" in chemins or "ugcPosts[0]=" in chemins
    entetes = linkedin.appels[-1].headers
    assert entetes["LinkedIn-Version"] == "202611"
    assert entetes["X-Restli-Protocol-Version"] == "2.0.0"


async def test_des_compteurs_illisibles_ne_remettent_pas_a_zero(
    client: AsyncClient, session: AsyncSession, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    compte = await _raccorder(client, gestion)
    await client.post(f"{BASE}/{compte}/sync-posts", headers=gestion)

    linkedin.refus = {"organizationalEntityShareStatistics": 403}
    reponse = (await client.post(f"{BASE}/{compte}/sync-posts", headers=gestion)).json()

    assert reponse["ok"] is True
    post = (
        await session.execute(
            select(SocialPost).where(SocialPost.post_external_id == "urn:li:share:1")
        )
    ).scalar_one()
    assert (post.view_count, post.reaction_count) == (50, 7)


@pytest.mark.parametrize(
    ("statut_http", "cause"),
    [
        (401, "token_expired"),
        (403, "permission_missing"),
        (429, "rate_limited"),
        (426, "platform_unavailable"),
        (503, "platform_unavailable"),
    ],
)
async def test_les_refus_de_linkedin_sont_traduits(
    session: AsyncSession, linkedin: FauxLinkedin, statut_http: int, cause: str
) -> None:
    linkedin.refus = {"networkSizes": statut_http}
    resultat = await linkedin_collector.collecter_statistiques_linkedin(
        await _plateforme(session), "urn:li:organization:42", "jeton"
    )
    assert (resultat.ok, resultat.cause_code) == (False, cause)


async def test_perdre_le_role_d_administrateur_se_voit_a_la_verification(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    linkedin.roles = [("42", "ANALYST")]
    resultat = await linkedin_collector.verifier_compte_linkedin(
        await _plateforme(session), "42", "jeton"
    )
    assert (resultat.valide, resultat.cause_code) == (False, "permission_missing")


# --- renouvellement ---------------------------------------------------------------


async def _compte_avec_cle(
    session: AsyncSession,
    externe: str,
    *,
    fin: timedelta,
    renouvellement: str | None = "renouvellement-1",
) -> int:
    plateforme = await _plateforme(session)
    actif = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()
    compte = SocialAccount(
        id_social_platforms=plateforme.id_social_platforms,
        id_social_account_statuses_current=actif.id_social_account_statuses,
        account_external_id=externe,
        account_display_name=f"Page {externe}",
        credential_mode="own",
    )
    session.add(compte)
    await session.flush()
    maintenant = datetime.now(UTC)
    session.add(
        SocialAccountToken(
            id_social_accounts=compte.id_social_accounts,
            access_token_encrypted=encrypt_token("acces-1"),
            refresh_token_encrypted=encrypt_token(renouvellement) if renouvellement else None,
            access_expires_at=maintenant + fin,
            refresh_expires_at=maintenant + timedelta(days=200) if renouvellement else None,
            obtained_at=maintenant - timedelta(days=55),
        )
    )
    await session.flush()
    return int(compte.id_social_accounts)


async def test_une_cle_proche_de_l_echeance_est_renouvelee_en_un_appel_par_autorisation(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    premier = await _compte_avec_cle(session, "1", fin=timedelta(days=3))
    second = await _compte_avec_cle(session, "2", fin=timedelta(days=3))
    lointain = await _compte_avec_cle(session, "3", fin=timedelta(days=30))
    linkedin.jeton = {**linkedin.jeton, "access_token": "acces-2", "refresh_token": "renouv-2"}

    assert await linkedin_connexion.renouveler_jetons(session) == 2

    assert len(linkedin.appels) == 1
    for compte in (premier, second):
        ancienne, nouvelle = await _cles(session, compte)
        assert ancienne.superseded_at is not None
        assert decrypt_token(nouvelle.access_token_encrypted) == "acces-2"
        assert decrypt_token(str(nouvelle.refresh_token_encrypted)) == "renouv-2"
        assert nouvelle.id_users_created_by is None
    assert len(await _cles(session, lointain)) == 1


async def test_sans_renouvellement_possible_le_compte_est_a_reconnecter_a_l_echeance(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    bientot = await _compte_avec_cle(session, "1", fin=timedelta(days=3), renouvellement=None)
    echu = await _compte_avec_cle(session, "2", fin=timedelta(days=-1), renouvellement=None)

    await linkedin_connexion.renouveler_jetons(session)

    assert await _etat(session, bientot) == "active"
    assert await _etat(session, echu) == "to_reconnect"
    assert linkedin.appels == []


@pytest.mark.parametrize(("fin", "etat"), [(3, "active"), (-1, "to_reconnect")])
async def test_un_renouvellement_refuse_n_arrete_le_compte_qu_a_l_echeance(
    session: AsyncSession, linkedin: FauxLinkedin, fin: int, etat: str
) -> None:
    compte = await _compte_avec_cle(session, "1", fin=timedelta(days=fin))
    linkedin.statut_jeton = 400

    assert await linkedin_connexion.renouveler_jetons(session) == 0
    assert await _etat(session, compte) == etat


async def test_sans_identifiants_les_echeances_sont_quand_meme_surveillees(
    session: AsyncSession, linkedin: FauxLinkedin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "LINKEDIN_CLIENT_ID", "")
    echu = await _compte_avec_cle(session, "1", fin=timedelta(days=-1))

    await linkedin_connexion.renouveler_jetons(session)

    assert await _etat(session, echu) == "to_reconnect"
    assert linkedin.appels == []


async def test_un_refus_partage_n_arrete_que_les_pages_echues(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    echue = await _compte_avec_cle(session, "1", fin=timedelta(days=-1))
    valable = await _compte_avec_cle(session, "2", fin=timedelta(days=3))
    linkedin.statut_jeton = 400

    await linkedin_connexion.renouveler_jetons(session)

    assert await _etat(session, echue) == "to_reconnect"
    assert await _etat(session, valable) == "active"


async def test_la_lecture_n_exige_pas_le_droit_de_publier(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    linkedin.jeton = {**linkedin.jeton, "scope": "rw_organization_admin r_organization_social"}
    resultat = await linkedin_collector.verifier_compte_linkedin(
        await _plateforme(session), "42", "jeton"
    )
    assert resultat.valide is True


async def test_les_roles_sont_lus_sur_toutes_les_pages_de_resultats(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    linkedin.roles = [(str(n), "ANALYST") for n in range(100, 200)] + [("42", "ADMINISTRATOR")]
    linkedin.par_page = 100
    resultat = await linkedin_collector.verifier_compte_linkedin(
        await _plateforme(session), "42", "jeton"
    )
    assert resultat.valide is True


async def test_l_import_suit_les_pages_de_resultats_jusqu_a_la_limite(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    linkedin.posts = [
        {"id": f"urn:li:share:{n}", "lifecycleState": "PUBLISHED"} for n in range(1, 8)
    ]
    linkedin.par_page = 2  # LinkedIn peut rendre moins que demandé et annoncer une suite
    resultat = await linkedin_collector.importer_posts_linkedin(
        await _plateforme(session), "42", "jeton", limite=5
    )
    assert [p.post_external_id for p in resultat.posts] == [
        f"urn:li:share:{n}" for n in range(1, 6)
    ]


async def test_un_compteur_absent_reste_inconnu(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    resultat = await linkedin_collector.importer_posts_linkedin(
        await _plateforme(session), "42", "jeton"
    )
    partiel, sans_activite = resultat.posts
    assert (partiel.view_count, partiel.reaction_count) == (50, 7)
    assert (partiel.comment_count, partiel.share_count) == (None, None)
    assert (sans_activite.view_count, sans_activite.comment_count) == (0, 0)


async def test_un_billet_charge_de_pages_reste_accepte() -> None:
    billet = LinkedinConnectRequest(ticket="x" * 400_000, organization_ids=["42"])
    assert len(billet.ticket) == 400_000


async def test_une_page_linkedin_sans_releve_est_signalee(
    session: AsyncSession, linkedin: FauxLinkedin, gestion: dict[str, str]
) -> None:
    await _compte_avec_cle(session, "1", fin=timedelta(days=40))

    assert await veille.donnees_manquantes(session, datetime.now(UTC) + timedelta(days=3)) >= 1


async def test_un_secret_refuse_ne_met_aucun_compte_en_faute(
    session: AsyncSession, linkedin: FauxLinkedin
) -> None:
    compte = await _compte_avec_cle(session, "1", fin=timedelta(days=-1))
    linkedin.statut_jeton = 401

    await linkedin_connexion.renouveler_jetons(session)

    assert await _etat(session, compte) == "active"
