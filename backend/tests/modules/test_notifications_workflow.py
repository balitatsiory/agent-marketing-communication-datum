"""Notifications du cycle complet : A soumet, B demande une correction puis approuve."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.media.models import Media
from tests.conftest import entete
from tests.modules.publications.test_cycle_p2 import _compte

BASE = "/api/v1/publications-v2"


async def test_cycle_validation_et_notifications(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur,  # type: ignore[no-untyped-def]
    connexion,  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Le test vérifie le chemin « envoi désactivé » : il ne doit pas dépendre du `.env` local.
    monkeypatch.setattr(get_settings(), "PUBLICATION_SENDING_ENABLED", False)
    user_a = await fabrique_utilisateur(
        email="alice@iagora.example.com",
        droits=["read_publications", "create_publications"],
    )
    user_b = await fabrique_utilisateur(
        email="bob@iagora.example.com",
        droits=["read_publications", "review_publications"],
    )
    demain = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    headers_a = entete(await connexion(user_a.email))
    headers_b = entete(await connexion(user_b.email))

    image = Media(
        storage_key="essai/notif.png",
        file_type="image/png",
        source="upload",
        display_name="notif.png",
        size_bytes=2048,
        width=10,
        height=10,
    )
    session.add(image)
    await session.flush()
    cibles = [
        {
            "id_social_accounts": await _compte(session, reseau, f"NOTIF-{reseau}"),
            "description": "Rejoignez-nous jeudi pour notre masterclass ! #IA",
            "scheduled_at": demain,
        }
        for reseau in ("instagram", "linkedin")
    ]

    # 1. Utilisateur A crée une publication et l'envoie à la validation.
    res_create = await client.post(
        BASE,
        headers=headers_a,
        json={
            "title": "Lancement Masterclass IA",
            "format_code": "image",
            "media_ids": [image.id_media],
            "targets": cibles,
            "submit": True,
        },
    )
    assert res_create.status_code == 201, res_create.text
    pub = res_create.json()
    pub_id = pub["id_publications"]
    assert pub["status_code"] == "pending_review"
    fiche = f"/publications/cycle/{pub_id}"

    # 2. Utilisateur B reçoit la notification interne pointant vers /publications/{id}.
    res_stats_b = await client.get("/api/v1/notifications/stats", headers=headers_b)
    assert res_stats_b.status_code == 200
    stats_b = res_stats_b.json()
    assert stats_b["total"] == 1
    assert stats_b["unread"] == 1
    assert stats_b["action_required"] == 1
    assert stats_b["internal_count"] == 1
    assert stats_b["platform_count"] == 0
    assert stats_b["by_type"]["PUBLICATION_A_VALIDER"] == 1
    assert stats_b["by_platform"]["internal"] == 1

    res_list_b = await client.get(
        "/api/v1/notifications",
        headers=headers_b,
        params={"source": "internal", "type": "PUBLICATION_A_VALIDER"},
    )
    assert res_list_b.status_code == 200
    items_b = res_list_b.json()["items"]
    assert len(items_b) == 1
    notif_b = items_b[0]
    assert notif_b["action_url"] == fiche
    assert notif_b["requires_action"] is True

    # Filtrer sur platform ne renvoie rien pour le moment.
    res_plat_b = await client.get(
        "/api/v1/notifications",
        headers=headers_b,
        params={"source": "platform"},
    )
    assert res_plat_b.json()["total"] == 0

    # 3. Utilisateur B suggère une correction en commentaire.
    res_changes = await client.post(
        f"{BASE}/{pub_id}/request-changes",
        headers=headers_b,
        json={"comment": "Merci de préciser l'heure en GMT et ajouter le lien d'inscription."},
    )
    assert res_changes.status_code == 200, res_changes.text
    pub_changes = res_changes.json()
    assert pub_changes["status_code"] == "needs_correction"
    assert "GMT" in pub_changes["events"][-1]["comment"]

    # La notification de validation de B a été marquée lue automatiquement.
    stats_b_after = (await client.get("/api/v1/notifications/stats", headers=headers_b)).json()
    assert stats_b_after["unread"] == 0
    assert stats_b_after["action_required"] == 0

    # 4. Utilisateur A reçoit la notification de correction suggérée.
    res_list_a = await client.get("/api/v1/notifications", headers=headers_a)
    assert res_list_a.status_code == 200
    items_a = res_list_a.json()["items"]
    assert len(items_a) == 1
    assert items_a[0]["notification_type"] == "PUBLICATION_A_CORRIGER"
    assert items_a[0]["action_url"] == fiche
    assert "GMT" in items_a[0]["body"]

    # 5. Utilisateur A corrige la publication et renvoie à validation.
    res_patch = await client.patch(
        f"{BASE}/{pub_id}/targets/{pub['targets'][0]['id_publication_targets']}",
        headers=headers_a,
        json={"description": "Rejoignez-nous jeudi à 15h30 GMT ! #IA"},
    )
    assert res_patch.status_code == 200, res_patch.text

    res_resubmit = await client.post(f"{BASE}/{pub_id}/submit", headers=headers_a)
    assert res_resubmit.status_code == 200, res_resubmit.text
    assert res_resubmit.json()["status_code"] == "pending_review"

    # B reçoit la nouvelle demande de validation.
    stats_b_resubmit = (await client.get("/api/v1/notifications/stats", headers=headers_b)).json()
    assert stats_b_resubmit["unread"] == 1
    assert stats_b_resubmit["total"] == 2

    # 6. Utilisateur B approuve. L'envoi n'est pas activé : la publication est
    # programmée, jamais « publiée », et la notification le dit.
    version = (await client.get(f"{BASE}/{pub_id}", headers=headers_b)).json()["version"]
    res_approve = await client.post(
        f"{BASE}/{pub_id}/approve",
        headers=headers_b,
        json={"version": version, "comment": "Parfait, on programme."},
    )
    assert res_approve.status_code == 200, res_approve.text
    pub_done = res_approve.json()
    assert pub_done["status_code"] == "scheduled"
    assert pub_done["sending_enabled"] is False
    assert [c["status_code"] for c in pub_done["targets"]] == ["scheduled", "scheduled"]

    # Utilisateur A reçoit une notification d'approbation, pas de publication.
    stats_a_final = (await client.get("/api/v1/notifications/stats", headers=headers_a)).json()
    assert stats_a_final["total"] == 2
    assert stats_a_final["internal_count"] == 2
    assert stats_a_final["by_type"]["PUBLICATION_APPROUVEE"] == 1
    assert "PUBLICATION_CONFIRMEE" not in stats_a_final["by_type"]
    notifications_a = (await client.get("/api/v1/notifications", headers=headers_a)).json()
    approbation = next(
        n for n in notifications_a["items"] if n["notification_type"] == "PUBLICATION_APPROUVEE"
    )
    assert "n'est pas activé" in approbation["body"]

    # 7. Tout marquer comme lu pour A.
    res_read_all = await client.post("/api/v1/notifications/read-all", headers=headers_a)
    assert res_read_all.status_code == 200
    assert res_read_all.json()["updated"] >= 1
    stats_a_read = (await client.get("/api/v1/notifications/stats", headers=headers_a)).json()
    assert stats_a_read["unread"] == 0
