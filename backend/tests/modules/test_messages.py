"""Tests d'intégration du module 12 — Messagerie unifiée & Réponse assistée."""

from httpx import AsyncClient
import pytest


@pytest.mark.asyncio
async def test_inbox_list_view_ai_and_reply(client_connecte: AsyncClient) -> None:
    # 1. Chargement initial (amorce les 8 conversations DATUM Academy)
    rep = await client_connecte.get("/api/v1/messages/conversations")
    assert rep.status_code == 200
    body = rep.json()
    assert body["counts"]["total"] >= 8
    assert body["counts"]["pending"] >= 4

    # 2. Lecture discrète (sans mark_seen)
    miora = next(c for c in body["items"] if "Miora" in c["contact_name"])
    rep_view = await client_connecte.post(
        f"/api/v1/messages/conversations/{miora['id_message_conversations']}/view"
    )
    assert rep_view.status_code == 200
    assert rep_view.json()["internal_viewed"] is True

    # 3. Génération IA à la demande (persistée en base)
    rep_ai = await client_connecte.post(
        f"/api/v1/messages/conversations/{miora['id_message_conversations']}/ai-draft",
        json={"model_id": "gemini-2.5-flash"},
    )
    assert rep_ai.status_code == 200
    ai_conv = rep_ai.json()
    assert ai_conv["ai_state"] == "ready"
    assert ai_conv["ai_data"]["draft"]
    assert ai_conv["ai_data"]["tokens_used"] > 0

    # 4. Réponse humaine validée
    rep_reply = await client_connecte.post(
        f"/api/v1/messages/conversations/{miora['id_message_conversations']}/reply",
        json={"body": ai_conv["ai_data"]["draft"]},
    )
    assert rep_reply.status_code == 200
    replied_conv = rep_reply.json()
    assert replied_conv["status"] == "replied"
    assert len(replied_conv["messages"]) == 2

    # 5. Fenêtre expirée (Nadia) -> erreur 409 E-03
    nadia = next(c for c in body["items"] if "Nadia" in c["contact_name"])
    rep_expired = await client_connecte.post(
        f"/api/v1/messages/conversations/{nadia['id_message_conversations']}/reply",
        json={"body": "Tentative hors fenêtre"},
    )
    assert rep_expired.status_code == 409
    assert rep_expired.json()["error"]["code"] == "meta_window_expired"


@pytest.mark.asyncio
async def test_simulate_analytics_and_history(client_connecte: AsyncClient) -> None:
    rep_sim = await client_connecte.post("/api/v1/messages/simulate-incoming")
    assert rep_sim.status_code == 200
    sim_conv = rep_sim.json()
    assert sim_conv["ai_state"] == "none"
    assert sim_conv["status"] == "pending"

    rep_analytics = await client_connecte.get(
        "/api/v1/messages/analytics",
        params={"model_id": "claude-sonnet-4.6"},
    )
    assert rep_analytics.status_code == 200
    an = rep_analytics.json()
    assert an["selected_model_id"] == "claude-sonnet-4.6"
    assert an["received_count"] > 0
    assert an["meta_error_10_count"] == 0

    rep_history = await client_connecte.get("/api/v1/messages/history", params={"page": 1, "size": 5})
    assert rep_history.status_code == 200
    hist = rep_history.json()
    assert len(hist["items"]) <= 5
    assert hist["total"] >= 8
