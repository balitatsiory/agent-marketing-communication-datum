"""Publications, lot P4 : l'envoi des comptes visés vers les réseaux (réseaux simulés)."""

# ruff: noqa: F401, F811  (la fixture `equipe` vient du lot P2)

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.publications import cycle_envoi
from app.modules.publications.connectors import (
    ConnecteurFacebook,
    ConnecteurInstagram,
    DemandeEnvoi,
    EnvoiError,
    EnvoiIncertainError,
    MediaAEnvoyer,
    ResultatEnvoi,
    connecteur_pour,
)
from app.modules.publications.models_cibles import PublicationTarget
from app.modules.social_accounts.models import SocialPost
from tests.modules.publications.test_cycle_p2 import (
    BASE,
    Equipe,
    approuver,
    cible,
    creer,
    equipe,
    evenements,
    evenements_cible,
    lire,
)

pytestmark = pytest.mark.asyncio


class FauxReseau:
    """Un réseau de laboratoire : note ce qu'on lui envoie, réussit ou échoue."""

    def __init__(self, *, erreur: Exception | None = None) -> None:
        self.erreur = erreur
        self.appels: list[tuple[str, str, DemandeEnvoi]] = []
        self._numero = 0

    async def publier(
        self, plateforme: Any, compte: Any, jeton: str, demande: DemandeEnvoi
    ) -> ResultatEnvoi:
        self.appels.append((compte.account_external_id, jeton, demande))
        if self.erreur is not None:
            raise self.erreur
        self._numero += 1
        suffixe = "" if self._numero == 1 else f"_{self._numero}"
        return ResultatEnvoi(
            external_id=f"post_{compte.account_external_id}{suffixe}",
            permalink=f"https://reseau.test/{compte.account_external_id}{suffixe}",
        )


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


def plus_tard() -> datetime:
    """Un instant après la date de départ que prennent les essais (demain)."""
    return datetime.now(UTC) + timedelta(days=2)


async def programmee(
    client: AsyncClient, equipe: Equipe, *, reseaux: tuple[str, ...] = ("facebook",), **champs: Any
) -> dict[str, Any]:
    pub = await creer(client, equipe, reseaux=reseaux, **champs)
    return await approuver(client, equipe, pub["id_publications"])


async def envoyer(
    session: AsyncSession,
    id_publications: int,
    connecteurs: dict[str, Any],
    stockage: Any,
    maintenant: datetime | None = None,
) -> bool:
    return await cycle_envoi.envoyer_une(
        session,
        id_publications,
        connecteur_de=lambda code: connecteurs.get(code),
        stockage=stockage,
        maintenant=maintenant or plus_tard(),
    )


async def test_un_envoi_reussi_publie_le_compte_et_la_publication(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    faux = FauxReseau()

    assert await envoyer(session, pid, {"facebook": faux}, stockage_de_test) is True

    # Le réseau a reçu la légende du compte, son jeton et le média, dans l'ordre.
    assert len(faux.appels) == 1
    page, jeton, demande = faux.appels[0]
    assert (page, jeton) == ("FB1", "jeton")
    assert demande.texte == "Légende facebook #IA"
    assert demande.medias == (
        MediaAEnvoyer(url="https://medias.test/essai/logo.png", kind="image"),
    )

    vue = await lire(client, equipe, pid)
    assert vue["sending_enabled"] is False  # réglage du serveur d'essai : l'écran le dit
    assert vue["status_code"] == "published"
    assert cible(vue, "facebook")["status_code"] == "published"
    # Le journal : `sent` puis `published`, sans personne (le planificateur, puis le réseau).
    assert evenements(vue)[-3:] == ["scheduled", "sent", "published"]
    assert evenements_cible(vue, "facebook") == ["created", "scheduled", "sent", "published"]
    sans_personne = [e for e in vue["events"] if e["event_code"] in ("sent", "published")]
    assert sans_personne and all(e["author"] is None for e in sans_personne)
    assert all(e["author"] is None for e in cible(vue, "facebook")["events"][2:])

    # Le post paru est gardé et rattaché au compte visé : un seul pour la liste générale.
    assert cible(vue, "facebook")["id_social_posts"] is not None
    post = await session.get(SocialPost, cible(vue, "facebook")["id_social_posts"])
    assert post is not None
    assert post.post_external_id == "post_FB1"
    assert post.permalink == "https://reseau.test/FB1"
    assert post.caption == "Légende facebook #IA"
    assert post.hashtags == ["#IA"]

    # L'auteure est prévenue, avec le lien du nouvel écran.
    notifications = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()
    publiee = [
        n for n in notifications["items"] if n["notification_type"] == "PUBLICATION_CONFIRMEE"
    ]
    assert publiee and publiee[0]["action_url"] == f"/publications/cycle/{pid}"
    assert "est publiée sur Facebook" in publiee[0]["body"]


async def test_rien_ne_part_avant_l_heure(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await programmee(client, equipe)
    faux = FauxReseau()
    avant = datetime.now(UTC) + timedelta(hours=1)  # le départ est demain
    assert (
        await envoyer(session, pub["id_publications"], {"facebook": faux}, stockage_de_test, avant)
        is False
    )
    assert faux.appels == []
    assert (await lire(client, equipe, pub["id_publications"]))["status_code"] == "scheduled"


async def test_un_echec_net_se_relance_a_la_main_et_jamais_tout_seul(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    refus = FauxReseau(erreur=EnvoiError("Facebook a refusé la publication : jeton expiré"))
    await envoyer(session, pid, {"facebook": refus}, stockage_de_test)

    vue = await lire(client, equipe, pid)
    assert vue["status_code"] == "failed"
    echec = cible(vue, "facebook")["events"][-1]
    assert echec["event_code"] == "failed"
    assert echec["error"] == {
        "message": "Facebook a refusé la publication : jeton expiré",
        "uncertain": False,
    }
    # L'auteure est prévenue de l'échec, avec une action à mener.
    notifications = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()
    echecs = [n for n in notifications["items"] if n["notification_type"] == "PUBLICATION_ECHOUEE"]
    assert echecs and echecs[0]["requires_action"] is True

    # Un nouveau passage ne le renvoie pas.
    assert await envoyer(session, pid, {"facebook": refus}, stockage_de_test) is False
    assert len(refus.appels) == 1

    # Une personne qui publie le relance : il repart, et réussit.
    id_cible = cible(vue, "facebook")["id_publication_targets"]
    relance = await client.post(f"{BASE}/{pid}/targets/{id_cible}/retry", headers=equipe.h_paul)
    assert relance.status_code == 200, relance.text
    bon = FauxReseau()
    assert await envoyer(session, pid, {"facebook": bon}, stockage_de_test) is True
    final = await lire(client, equipe, pid)
    assert final["status_code"] == "published"
    assert evenements_cible(final, "facebook")[-4:] == ["failed", "retried", "sent", "published"]
    # La relance solde l'alerte d'échec : elle n'attend plus personne.
    suite = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()["items"]
    assert [n["is_read"] for n in suite if n["notification_type"] == "PUBLICATION_ECHOUEE"] == [
        True
    ]
    assert any(n["notification_type"] == "PUBLICATION_CONFIRMEE" for n in suite)


async def test_un_resultat_inconnu_est_a_verifier_et_jamais_renvoye(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    lent = FauxReseau(erreur=EnvoiIncertainError("Facebook n'a pas répondu : vérifiez la Page."))
    await envoyer(session, pid, {"facebook": lent}, stockage_de_test)

    vue = await lire(client, equipe, pid)
    assert vue["status_code"] == "failed"
    assert cible(vue, "facebook")["events"][-1]["error"]["uncertain"] is True
    assert await envoyer(session, pid, {"facebook": lent}, stockage_de_test) is False
    assert len(lent.appels) == 1


async def test_un_reseau_sans_connecteur_echoue_sans_rien_simuler(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await programmee(client, equipe, reseaux=("facebook", "instagram"))
    pid = pub["id_publications"]
    faux = FauxReseau()
    await envoyer(session, pid, {"facebook": faux}, stockage_de_test)  # pas d'Instagram

    vue = await lire(client, equipe, pid)
    assert vue["status_code"] == "partially_published"
    assert cible(vue, "facebook")["status_code"] == "published"
    instagram = cible(vue, "instagram")
    assert instagram["status_code"] == "failed"
    assert "pas pris en charge" in instagram["events"][-1]["error"]["message"]
    assert evenements(vue)[-1] == "partially_published"
    # Un avis par compte (D17) : l'un confirmé, l'autre en échec, chacun avec son réseau.
    recues = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()["items"]
    par_type = {n["notification_type"]: n for n in recues}
    assert par_type["PUBLICATION_CONFIRMEE"]["platform_code"] == "facebook"
    assert par_type["PUBLICATION_ECHOUEE"]["platform_code"] == "instagram"
    assert "pas pris en charge" in par_type["PUBLICATION_ECHOUEE"]["body"]


async def test_un_envoi_interrompu_devient_a_verifier(
    client: AsyncClient,
    equipe: Equipe,
    session: AsyncSession,
    stockage_de_test: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    # Le serveur s'arrête après avoir marqué le compte « en cours » : le réseau n'est pas appelé.
    assert await cycle_envoi.preparer_envoi(session, pid, maintenant=plus_tard())
    vue = await lire(client, equipe, pid)
    assert vue["status_code"] == "publishing"
    assert cible(vue, "facebook")["status_code"] == "publishing"

    # Tant que l'envoi est récent, un autre passage n'y touche pas.
    faux = FauxReseau()
    assert await envoyer(session, pid, {"facebook": faux}, stockage_de_test) is False
    assert faux.appels == []

    # Passé le délai, il devient « à vérifier » : jamais renvoyé tout seul.
    monkeypatch.setattr(cycle_envoi, "DELAI_ENVOI_PERIME_MINUTES", -1)
    assert await envoyer(session, pid, {"facebook": faux}, stockage_de_test) is False
    assert faux.appels == []
    final = await lire(client, equipe, pid)
    assert final["status_code"] == "failed"
    erreur = cible(final, "facebook")["events"][-1]["error"]
    assert erreur["uncertain"] is True and "peut-être paru" in erreur["message"]

    # L'auteure est prévenue une seule fois, avec la demande de vérifier la Page.
    async def echecs() -> list[dict[str, Any]]:
        corps = (await client.get("/api/v1/notifications", headers=equipe.h_marie)).json()
        return [n for n in corps["items"] if n["notification_type"] == "PUBLICATION_ECHOUEE"]

    prevenue = await echecs()
    assert len(prevenue) == 1
    assert "vérifiez la Page" in prevenue[0]["body"]
    assert await envoyer(session, pid, {"facebook": faux}, stockage_de_test) is False
    assert len(await echecs()) == 1


async def test_un_compte_debranche_n_est_jamais_appele(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    from app.modules.social_accounts.models import SocialAccount, SocialAccountStatus

    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    debranche = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "disconnected")
        )
    ).scalar_one()
    compte = await session.get(SocialAccount, equipe.comptes["facebook"])
    assert compte is not None
    compte.id_social_account_statuses_current = debranche.id_social_account_statuses
    await session.flush()

    faux = FauxReseau()
    await envoyer(session, pid, {"facebook": faux}, stockage_de_test)
    assert faux.appels == []
    vue = await lire(client, equipe, pid)
    assert vue["status_code"] == "failed"
    assert "débranché" in cible(vue, "facebook")["events"][-1]["error"]["message"]


@pytest.mark.parametrize(
    ("cause", "etat"), [("token_expired", "to_reconnect"), ("unknown", "active"), (None, "active")]
)
async def test_un_refus_met_le_compte_en_cause_seulement_si_ses_cles_le_sont(
    client: AsyncClient,
    equipe: Equipe,
    session: AsyncSession,
    stockage_de_test: Any,
    cause: str | None,
    etat: str,
) -> None:
    from app.modules.social_accounts.models import SocialAccount, SocialAccountStatus

    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    faux = FauxReseau(erreur=EnvoiError("Facebook a refusé la publication : x", cause_code=cause))

    await envoyer(session, pid, {"facebook": faux}, stockage_de_test)

    assert (await lire(client, equipe, pid))["status_code"] == "failed"
    compte = await session.get(SocialAccount, equipe.comptes["facebook"], populate_existing=True)
    assert compte is not None
    statut = await session.get(SocialAccountStatus, compte.id_social_account_statuses_current)
    assert statut is not None and statut.code == etat
    recues = (await client.get("/api/v1/notifications", headers=equipe.h_zoe)).json()["items"]
    alertes = [n for n in recues if n["notification_type"] == "COMPTE_A_RECONNECTER"]
    assert len(alertes) == (1 if etat == "to_reconnect" else 0)


async def test_un_refus_tardif_ne_touche_pas_un_compte_reconnecte_entre_temps(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    from app.modules.social_accounts.models import (
        SocialAccount,
        SocialAccountStatus,
        SocialAccountToken,
    )

    pub = await programmee(client, equipe)
    pid = pub["id_publications"]

    class ReconnecteEntreTemps(FauxReseau):
        async def publier(self, *args: Any) -> ResultatEnvoi:
            ancienne = (
                await session.execute(
                    select(SocialAccountToken).where(
                        SocialAccountToken.id_social_accounts == equipe.comptes["facebook"]
                    )
                )
            ).scalar_one()
            ancienne.superseded_at = datetime.now(UTC)
            await session.flush()
            return await super().publier(*args)

    faux = ReconnecteEntreTemps(erreur=EnvoiError("refus", cause_code="token_expired"))

    await envoyer(session, pid, {"facebook": faux}, stockage_de_test)

    compte = await session.get(SocialAccount, equipe.comptes["facebook"], populate_existing=True)
    assert compte is not None
    statut = await session.get(SocialAccountStatus, compte.id_social_account_statuses_current)
    assert statut is not None and statut.code == "active"


async def test_le_connecteur_facebook_nomme_la_cause_du_refus() -> None:
    def repondre(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 190, "message": "expiré"}})

    connecteur = ConnecteurFacebook(
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(repondre))
    )
    with pytest.raises(EnvoiError) as refus:
        await connecteur.publier(
            SimpleNamespace(api_base_url="https://graph.test", api_version="v1"),  # type: ignore[arg-type]
            SimpleNamespace(account_external_id="FB1"),  # type: ignore[arg-type]
            "jeton",
            DemandeEnvoi(texte="t", medias=()),
        )
    assert refus.value.cause_code == "token_expired"


async def test_modifier_pendant_l_envoi_est_refuse(
    client: AsyncClient, equipe: Equipe, session: AsyncSession
) -> None:
    pub = await programmee(client, equipe)
    pid = pub["id_publications"]
    await cycle_envoi.preparer_envoi(session, pid, maintenant=plus_tard())
    id_cible = cible(await lire(client, equipe, pid), "facebook")["id_publication_targets"]
    modif = await client.patch(
        f"{BASE}/{pid}/targets/{id_cible}", headers=equipe.h_paul, json={"description": "x"}
    )
    assert modif.status_code == 409
    assert (await client.post(f"{BASE}/{pid}/cancel", headers=equipe.h_paul)).status_code == 409


async def test_le_planificateur_traite_toutes_les_echues_et_s_arrete_sur_demande(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    premiere = await programmee(client, equipe, title="Première")
    seconde = await programmee(client, equipe, title="Seconde")
    faux = FauxReseau()
    arret = asyncio.Event()
    arret.set()
    sans_effet = await cycle_envoi.envoyer_les_dues(
        _Fabrique(session),  # type: ignore[arg-type]
        connecteur_de=lambda code: faux,
        stockage=stockage_de_test,
        maintenant=plus_tard(),
        arret=arret,
    )
    assert sans_effet == 0

    nombre = await cycle_envoi.envoyer_les_dues(
        _Fabrique(session),  # type: ignore[arg-type]
        connecteur_de=lambda code: faux,
        stockage=stockage_de_test,
        maintenant=plus_tard(),
    )
    assert nombre == 2
    for pub in (premiere, seconde):
        assert (await lire(client, equipe, pub["id_publications"]))["status_code"] == "published"
    cibles = (await session.execute(select(PublicationTarget))).scalars().all()
    assert all(c.id_social_posts is not None for c in cibles)


async def test_un_post_deja_importe_est_reutilise(
    client: AsyncClient, equipe: Equipe, session: AsyncSession, stockage_de_test: Any
) -> None:
    pub = await programmee(client, equipe)
    existant = SocialPost(
        id_social_accounts=equipe.comptes["facebook"], post_external_id="post_FB1"
    )
    session.add(existant)
    await session.flush()
    await envoyer(session, pub["id_publications"], {"facebook": FauxReseau()}, stockage_de_test)
    vue = await lire(client, equipe, pub["id_publications"])
    assert cible(vue, "facebook")["id_social_posts"] == existant.id_social_posts


async def test_le_connecteur_instagram_publie_une_image_avec_attente_et_permalink() -> None:
    assert connecteur_pour("instagram") is not None
    etapes: list[tuple[str, str]] = []
    checks = 0

    def repondre(requete: httpx.Request) -> httpx.Response:
        nonlocal checks
        etapes.append((requete.method, requete.url.path))
        if requete.method == "POST" and requete.url.path.endswith("/IG1/media"):
            return httpx.Response(200, json={"id": "creation_1"})
        if requete.method == "GET" and requete.url.path.endswith("/creation_1"):
            checks += 1
            statut = "IN_PROGRESS" if checks == 1 else "FINISHED"
            return httpx.Response(200, json={"status_code": statut})
        if requete.method == "POST" and requete.url.path.endswith("/IG1/media_publish"):
            return httpx.Response(200, json={"id": "ig_post_42"})
        if requete.method == "GET" and requete.url.path.endswith("/ig_post_42"):
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/ABC123/"})
        return httpx.Response(404)

    connecteur = ConnecteurInstagram(
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(repondre)),
        delai_attente=0,
    )
    resultat = await connecteur.publier(
        SimpleNamespace(api_base_url="https://graph.test", api_version="v21.0"),  # type: ignore[arg-type]
        SimpleNamespace(account_external_id="IG1"),  # type: ignore[arg-type]
        "jeton",
        DemandeEnvoi(
            texte="Légende IG #IA",
            medias=(MediaAEnvoyer(url="https://medias.test/img.jpg", kind="image"),),
        ),
    )
    assert resultat.external_id == "ig_post_42"
    assert resultat.permalink == "https://www.instagram.com/p/ABC123/"
    assert checks == 2
    assert [m for m, _ in etapes] == ["POST", "GET", "GET", "POST", "GET"]


async def test_le_connecteur_instagram_refuse_texte_seul_et_traduit_les_erreurs_meta() -> None:
    def repondre(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 190, "message": "jeton expiré"}})

    connecteur = ConnecteurInstagram(
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(repondre)),
        delai_attente=0,
    )
    with pytest.raises(EnvoiError, match="au moins une image ou une vidéo"):
        await connecteur.publier(
            SimpleNamespace(api_base_url="https://graph.test", api_version="v21.0"),  # type: ignore[arg-type]
            SimpleNamespace(account_external_id="IG1"),  # type: ignore[arg-type]
            "jeton",
            DemandeEnvoi(texte="sans média", medias=()),
        )

    with pytest.raises(EnvoiError) as refus:
        await connecteur.publier(
            SimpleNamespace(api_base_url="https://graph.test", api_version="v21.0"),  # type: ignore[arg-type]
            SimpleNamespace(account_external_id="IG1"),  # type: ignore[arg-type]
            "jeton",
            DemandeEnvoi(
                texte="t",
                medias=(MediaAEnvoyer(url="https://medias.test/img.jpg", kind="image"),),
            ),
        )
    assert refus.value.cause_code == "token_expired"
