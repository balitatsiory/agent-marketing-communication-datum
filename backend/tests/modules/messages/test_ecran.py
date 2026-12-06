"""Messagerie : statistiques, historique et webhook (écran « Statistiques & Analyse »)."""

from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.messages.models import MessageAiGeneration
from tests.modules.messages.test_messagerie import URL, commentaire, fils, message, recevoir

pytestmark = pytest.mark.asyncio

RACINE = "/api/v1/messages"


async def _ouvrir_et_repondre(
    client: AsyncClient, session: AsyncSession, jeton: dict[str, str]
) -> None:
    await recevoir(client, messages=(message("m1", "Les tarifs ?", il_y_a=1),))
    await recevoir(client, changements=(commentaire("c1", "Belle formation"),))
    prive = (await fils(session))[0]
    reponse = await client.post(
        f"{URL}/{prive.id_message_conversations}/reply", headers=jeton, json={"body": "Voici"}
    )
    assert reponse.status_code == 200, reponse.text


async def test_les_statistiques_viennent_des_vraies_conversations(
    client: AsyncClient,
    session: AsyncSession,
    comptes: None,
    personne: Callable[..., Awaitable[tuple[Any, dict[str, str]]]],
) -> None:
    _, jeton = await personne("read_messages", "reply_messages")
    _, sans = await personne("manage_media")
    await _ouvrir_et_repondre(client, session, jeton)

    assert (await client.get(f"{RACINE}/analytics", headers=sans)).status_code == 403
    reponse = await client.get(f"{RACINE}/analytics", headers=jeton)

    assert reponse.status_code == 200, reponse.text
    stats = reponse.json()
    assert (stats["received_count"], stats["sent_count"], stats["failed_count"]) == (2, 1, 0)
    assert (stats["opened_count"], stats["replied_count"], stats["pending_count"]) == (2, 1, 1)
    assert stats["reply_rate_pct"] == 50.0
    assert stats["by_platform"] == {"facebook": 2, "instagram": 0}
    assert stats["by_channel"] == {"dm": 1, "comment": 1, "mention": 0}
    assert len(stats["daily"]["labels"]) == 30
    assert (stats["daily"]["received"][-1], stats["daily"]["sent"][-1]) == (2, 1)
    assert stats["avg_first_reply_minutes"] is not None
    assert stats["ai"]["generated_count"] == 0


async def test_une_periode_invalide_est_refusee(
    client: AsyncClient,
    comptes: None,
    personne: Callable[..., Awaitable[tuple[Any, dict[str, str]]]],
) -> None:
    _, jeton = await personne("read_messages")

    inversee = await client.get(
        f"{RACINE}/analytics",
        headers=jeton,
        params={"date_start": "2026-12-05", "date_end": "2026-12-01"},
    )
    trop_longue = await client.get(
        f"{RACINE}/analytics",
        headers=jeton,
        params={"date_start": "2024-01-01", "date_end": "2026-01-01"},
    )
    une_semaine = await client.get(
        f"{RACINE}/analytics",
        headers=jeton,
        params={"date_start": "2026-12-01", "date_end": "2026-12-07"},
    )

    assert (inversee.status_code, trop_longue.status_code) == (422, 422)
    assert len(une_semaine.json()["daily"]["labels"]) == 7


async def test_le_cout_de_l_ia_est_compte_sur_la_periode(
    client: AsyncClient,
    session: AsyncSession,
    comptes: None,
    personne: Callable[..., Awaitable[tuple[Any, dict[str, str]]]],
) -> None:
    utilisateur, jeton = await personne("read_messages", "reply_messages")
    await recevoir(client, messages=(message("m1", il_y_a=1),))
    [fil] = await fils(session)
    for etat, modele in (("done", "essai/a"), ("done", "essai/a"), ("failed", None)):
        session.add(
            MessageAiGeneration(
                id_message_conversations=fil.id_message_conversations,
                id_users_requested=utilisateur.id_users,
                status=etat,
                model_id=modele,
                prompt_tokens=100 if modele else None,
                completion_tokens=20 if modele else None,
                cost_usd=Decimal("0.0002") if modele else None,
            )
        )
    await session.flush()

    ia = (await client.get(f"{RACINE}/analytics", headers=jeton)).json()["ai"]
    liste = (await client.get(URL, headers=jeton)).json()["items"][0]

    assert (ia["generated_count"], ia["failed_count"], ia["total_tokens"]) == (2, 1, 240)
    assert (ia["total_cost_usd"], ia["avg_cost_usd"]) == (0.0004, 0.0002)
    assert ia["models"] == [{"model_id": "essai/a", "count": 2}]
    # Le dernier brouillon demandé a échoué : la liste n'annonce pas de brouillon prêt.
    assert (liste["ai_draft_ready"], liste["ai_tokens"]) == (False, 0)


async def test_l_historique_se_pagine_et_nomme_qui_a_repondu(
    client: AsyncClient,
    session: AsyncSession,
    comptes: None,
    personne: Callable[..., Awaitable[tuple[Any, dict[str, str]]]],
) -> None:
    repond, jeton = await personne("read_messages", "reply_messages")
    await _ouvrir_et_repondre(client, session, jeton)

    premiere = (await client.get(f"{RACINE}/history", headers=jeton, params={"size": 1})).json()
    toutes = (await client.get(f"{RACINE}/history", headers=jeton)).json()

    assert (premiere["total"], len(premiere["items"]), premiere["size"]) == (2, 1, 1)
    prive = next(x for x in toutes["items"] if x["channel"] == "dm")
    public = next(x for x in toutes["items"] if x["channel"] == "comment")
    assert prive["first_received"] == "Les tarifs ?" and prive["last_sent"] == "Voici"
    assert prive["handled_by"] == f"{repond.first_name} {repond.last_name}".strip()
    assert (public["last_sent"], public["handled_by"]) == (None, None)
    assert (
        await client.get(f"{RACINE}/history", headers=jeton, params={"size": 51})
    ).status_code == 422


async def test_le_webhook_a_donner_a_meta_ne_montre_son_jeton_qu_a_qui_gere_les_comptes(
    client: AsyncClient,
    comptes: None,
    personne: Callable[..., Awaitable[tuple[Any, dict[str, str]]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        get_settings(), "META_WEBHOOK_VERIFY_TOKEN", SecretStr("jeton-de-verification")
    )
    monkeypatch.setattr(get_settings(), "PUBLIC_APP_URL", "https://exemple.test/")
    _, lecteur = await personne("read_messages")
    _, gestionnaire = await personne("read_messages", "manage_social_accounts")
    await recevoir(client, messages=(message("m1"),))

    simple = (await client.get(f"{RACINE}/webhook", headers=lecteur)).json()
    complet = (await client.get(f"{RACINE}/webhook", headers=gestionnaire)).json()

    assert simple["callback_url"] == "https://exemple.test/api/v1/webhooks/meta"
    assert simple["is_public"] is True and simple["verify_token_configured"] is True
    assert (simple["verify_token"], simple["can_see_verify_token"]) == (None, False)
    assert (complet["verify_token"], complet["can_see_verify_token"]) == (
        "jeton-de-verification",
        True,
    )
    assert "feed" in complet["fields_page"] and "comments" in complet["fields_instagram"]
    assert complet["events_24h"] == 1 and complet["events_unprocessed"] == 0
    assert complet["last_event_at"] is not None
    assert simple["subscribe_command"].endswith("--abonner")


async def test_une_adresse_locale_n_est_pas_annoncee_publique(
    client: AsyncClient,
    comptes: None,
    personne: Callable[..., Awaitable[tuple[Any, dict[str, str]]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "PUBLIC_APP_URL", "http://localhost:4200")
    monkeypatch.setattr(get_settings(), "META_WEBHOOK_VERIFY_TOKEN", None)
    _, jeton = await personne("read_messages")

    info = (await client.get(f"{RACINE}/webhook", headers=jeton)).json()

    assert (info["is_public"], info["verify_token_configured"]) == (False, False)
    assert info["last_event_at"] is None
