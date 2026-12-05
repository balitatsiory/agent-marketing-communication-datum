"""Webhook Meta : vérification, signature, enregistrement, purge, abonnement (lot M1)."""

import hashlib
import hmac
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import encrypt_token
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import SocialAccount, SocialAccountToken
from app.modules.webhooks import service
from app.modules.webhooks.models import WebhookEvent
from app.outils import abonner_page_meta
from tests.modules.publications.test_cycle_p2 import _compte

pytestmark = pytest.mark.asyncio

URL = "/api/v1/webhooks/meta"
SECRET = "secret-d-application-d-essai"
JETON = "jeton-de-verification-d-essai"


@pytest.fixture(autouse=True)
def reglages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les essais ne dépendent pas du `.env` du poste."""
    monkeypatch.setattr(get_settings(), "META_APP_SECRET", SecretStr(SECRET))
    monkeypatch.setattr(get_settings(), "META_WEBHOOK_VERIFY_TOKEN", SecretStr(JETON))


def message(mid: str, texte: str = "Bonjour") -> dict[str, Any]:
    return {
        "sender": {"id": "111"},
        "recipient": {"id": "999"},
        "timestamp": 1_790_000_000_000,
        "message": {"mid": mid, "text": texte},
    }


def appel(*messages: dict[str, Any], heure: int = 1) -> dict[str, Any]:
    return {"object": "page", "entry": [{"id": "999", "time": heure, "messaging": list(messages)}]}


async def poster(
    client: AsyncClient,
    charge: Any,
    *,
    secret: str = SECRET,
    corps: bytes | None = None,
    signature: str | None = None,
) -> httpx.Response:
    octets = corps if corps is not None else json.dumps(charge).encode()
    if signature is None:
        signature = "sha256=" + hmac.new(secret.encode(), octets, hashlib.sha256).hexdigest()
    return await client.post(
        URL,
        content=octets,
        headers={"X-Hub-Signature-256": signature, "Content-Type": "application/json"},
    )


async def enregistres(session: AsyncSession) -> list[WebhookEvent]:
    lignes = await session.execute(select(WebhookEvent).order_by(WebhookEvent.id_webhook_events))
    return list(lignes.scalars().all())


async def test_la_verification_demande_le_bon_jeton(client: AsyncClient) -> None:
    bons = {"hub.mode": "subscribe", "hub.verify_token": JETON, "hub.challenge": "12345"}
    reponse = await client.get(URL, params=bons)
    assert (reponse.status_code, reponse.text) == (200, "12345")

    for faux in (
        {**bons, "hub.verify_token": "autre"},
        {**bons, "hub.mode": "unsubscribe"},
        {"hub.mode": "subscribe", "hub.challenge": "1"},
    ):
        assert (await client.get(URL, params=faux)).status_code == 403, faux


async def test_sans_configuration_rien_n_est_accepte(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "META_APP_SECRET", None)
    monkeypatch.setattr(get_settings(), "META_WEBHOOK_VERIFY_TOKEN", None)
    verification = await client.get(
        URL, params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "1"}
    )
    assert verification.status_code == 503
    assert (await poster(client, appel(message("m1")))).status_code == 503


async def test_un_appel_non_signe_ou_mal_signe_n_ecrit_rien(
    client: AsyncClient, session: AsyncSession
) -> None:
    charge = appel(message("m1"))
    octets = json.dumps(charge).encode()
    bonne = "sha256=" + hmac.new(SECRET.encode(), octets, hashlib.sha256).hexdigest()

    refus = [
        await client.post(URL, content=octets),
        await poster(client, charge, secret="mauvais"),
        await poster(client, charge, signature=bonne.removeprefix("sha256=")),
        # Le corps a changé depuis la signature.
        await poster(client, charge, corps=octets + b" ", signature=bonne),
    ]

    assert [r.status_code for r in refus] == [403, 403, 403, 403]
    assert await enregistres(session) == []


async def test_les_evenements_sont_gardes_une_seule_fois(
    client: AsyncClient, session: AsyncSession
) -> None:
    charge = appel(message("m1"), message("m2", "Les tarifs ?"))
    assert (await poster(client, charge)).status_code == 200
    # Meta réessaie, avec une autre heure d'enveloppe et un message de plus.
    suite = appel(message("m1"), message("m3"), heure=2)
    assert (await poster(client, suite)).status_code == 200

    lignes = await enregistres(session)

    assert [x.payload_json["data"]["message"]["mid"] for x in lignes] == ["m1", "m2", "m3"]
    assert {(x.source, x.object_type, x.account_external_id) for x in lignes} == {
        ("meta", "page", "999")
    }
    # Traités aussitôt : ce compte n'est pas raccordé.
    assert all(x.processed_at is not None and x.attempts == 0 for x in lignes)
    assert {x.processing_error for x in lignes} == {"compte non raccordé"}


async def test_un_commentaire_instagram_et_un_contenu_illisible(
    client: AsyncClient, session: AsyncSession
) -> None:
    commentaire = {
        "object": "instagram",
        "entry": [
            {"id": "42", "time": 1, "changes": [{"field": "comments", "value": {"id": "c"}}]}
        ],
    }
    assert (await poster(client, commentaire)).status_code == 200
    [ligne] = await enregistres(session)
    assert (ligne.object_type, ligne.payload_json["kind"]) == ("instagram", "changes")

    assert (await poster(client, None, corps=b"pas du json")).status_code == 400
    assert (await poster(client, [1, 2])).status_code == 400
    assert (await poster(client, {"object": "page", "entry": "?"})).status_code == 200
    trop = b" " * (2 * 1024 * 1024 + 1)
    assert (await poster(client, None, corps=trop)).status_code == 413
    assert len(await enregistres(session)) == 1


async def test_les_vieux_evenements_sont_purges(session: AsyncSession) -> None:
    await service.enregistrer(session, appel(message("vieux"), message("recent")))
    vieux, _ = await enregistres(session)
    vieux.received_at = datetime.now(UTC) - timedelta(days=91)
    await session.flush()

    assert await service.purger(session, 90) == 1

    [reste] = await enregistres(session)
    assert reste.payload_json["data"]["message"]["mid"] == "recent"


async def test_l_abonnement_n_ecrit_le_jeton_ni_dans_l_adresse(session: AsyncSession) -> None:
    id_compte = await _compte(session, "facebook", "PAGE-WH")
    jeton_actif = (
        await session.execute(
            select(SocialAccountToken).where(SocialAccountToken.id_social_accounts == id_compte)
        )
    ).scalar_one_or_none()
    if jeton_actif is None:
        session.add(
            SocialAccountToken(
                id_social_accounts=id_compte, access_token_encrypted=encrypt_token("jeton-page")
            )
        )
    else:
        jeton_actif.access_token_encrypted = encrypt_token("jeton-page")
    await session.flush()
    vues: list[httpx.Request] = []

    def meta(requete: httpx.Request) -> httpx.Response:
        vues.append(requete)
        if requete.url.params.get("fields") == "access_token":
            return httpx.Response(200, json={"access_token": "jeton-de-la-page"})
        return httpx.Response(200, json={"success": True})

    trouvees = [
        x for x in await abonner_page_meta.pages(session) if x[0].id_social_accounts == id_compte
    ]
    [(compte, reseau, jeton)] = trouvees
    async with httpx.AsyncClient(transport=httpx.MockTransport(meta)) as client_meta:
        reussi, _ = await abonner_page_meta.abonnement(
            client_meta, compte, reseau, jeton, abonner=True
        )

    assert reussi is True
    derivation, requete = vues
    assert derivation.headers["Authorization"] == "Bearer jeton-page"
    assert requete.method == "POST" and requete.url.path.endswith("/subscribed_apps")
    assert not any("jeton" in str(vue.url) for vue in vues)
    # Le jeton utilisateur enregistré a servi à obtenir celui de la Page.
    assert requete.headers["Authorization"] == "Bearer jeton-de-la-page"
    assert b"subscribed_fields=messages" in requete.content


async def test_un_corps_sans_longueur_annoncee_est_coupe_a_la_limite(client: AsyncClient) -> None:
    lus = 0

    async def morceaux() -> AsyncIterator[bytes]:
        nonlocal lus
        for _ in range(100):  # 6,4 Mo, trois fois la limite
            lus += 1
            yield b" " * 65536

    reponse = await client.post(URL, content=morceaux())

    assert reponse.status_code == 413
    assert lus < 40


async def test_une_page_injoignable_n_arrete_pas_les_suivantes(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def page(nom: str) -> tuple[SocialAccount, SocialPlatform, str]:
        compte = SocialAccount(account_external_id=nom, account_display_name=nom)
        return compte, SocialPlatform(code="facebook"), f"jeton-{nom}"

    def meta(requete: httpx.Request) -> httpx.Response:
        if "/A/" in requete.url.path:
            raise httpx.ConnectTimeout("délai dépassé", request=requete)
        return httpx.Response(200, json={"success": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(meta)) as client_meta:
        reussi = await abonner_page_meta.traiter(client_meta, [page("A"), page("B")], abonner=True)

    sortie = capsys.readouterr().out
    assert reussi is False
    assert "A : ÉCHEC" in sortie and "B : ok" in sortie
    assert "jeton-" not in sortie
