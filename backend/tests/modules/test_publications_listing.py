"""Tests de la liste unifiée des publications, filtres, pagination, stats et import."""

from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
    SocialPost,
)
from tests.conftest import entete


async def test_publications_filtres_pagination_stats_et_import(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur,  # type: ignore[no-untyped-def]
    connexion,  # type: ignore[no-untyped-def]
) -> None:
    user = await fabrique_utilisateur(
        email="publist@iagora.example.com",
        droits=["read_publications", "create_publications", "review_publications"],
    )
    headers = entete(await connexion(user.email))

    # 2. Ajouter un compte Facebook et un compte Instagram avec des posts importés.
    fb_plat = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "facebook"))
    ).scalar_one()
    ig_plat = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "instagram"))
    ).scalar_one()
    statut_actif = (
        await session.execute(
            select(SocialAccountStatus).where(SocialAccountStatus.code == "active")
        )
    ).scalar_one()

    fb_account = SocialAccount(
        id_social_platforms=fb_plat.id_social_platforms,
        id_social_account_statuses_current=statut_actif.id_social_account_statuses,
        account_external_id="fb_page_123",
        account_display_name="Datum Academy FB",
        credential_mode="own",
    )
    ig_account = SocialAccount(
        id_social_platforms=ig_plat.id_social_platforms,
        id_social_account_statuses_current=statut_actif.id_social_account_statuses,
        account_external_id="ig_user_456",
        account_display_name="Datum Academy IG",
        credential_mode="own",
    )
    session.add_all([fb_account, ig_account])
    await session.flush()

    # 1 bis. Une publication IAGORA (brouillon), sur un compte LinkedIn.
    li_plat = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == "linkedin"))
    ).scalar_one()
    li_account = SocialAccount(
        id_social_platforms=li_plat.id_social_platforms,
        id_social_account_statuses_current=statut_actif.id_social_account_statuses,
        account_external_id="li_page_789",
        account_display_name="Datum Academy LinkedIn",
        credential_mode="own",
    )
    session.add(li_account)
    await session.flush()
    res_wf = await client.post(
        "/api/v1/publications-v2",
        headers=headers,
        json={
            "title": "Annonce Webinaire IA",
            "format_code": "text",
            "targets": [
                {
                    "id_social_accounts": li_account.id_social_accounts,
                    "description": "Inscrivez-vous au webinaire ! #Datum #IA",
                }
            ],
            "submit": False,
        },
    )
    assert res_wf.status_code == 201, res_wf.text

    now = datetime.now(UTC)
    post_fb = SocialPost(
        id_social_accounts=fb_account.id_social_accounts,
        post_external_id="fb_post_1",
        permalink="https://facebook.com/post/1",
        published_at=now - timedelta(days=2),
        title="Post Facebook récent",
        caption="Retour sur notre bootcamp #Bootcamp",
        format_code="image",
        hashtags=["#Bootcamp"],
        view_count=500,
        reaction_count=42,
        comment_count=7,
        share_count=3,
        last_synced_at=now - timedelta(hours=1),
    )
    post_ig = SocialPost(
        id_social_accounts=ig_account.id_social_accounts,
        post_external_id="ig_post_1",
        permalink="https://instagram.com/p/abc",
        published_at=now - timedelta(days=40),
        title="Reel Instagram ancien",
        caption="Découvrez nos formations #Reels",
        format_code="reel",
        hashtags=["#Reels"],
        view_count=1200,
        reaction_count=110,
        comment_count=15,
        share_count=0,
        last_synced_at=now - timedelta(hours=1),
    )
    post_archived = SocialPost(
        id_social_accounts=fb_account.id_social_accounts,
        post_external_id="fb_post_archived",
        permalink="https://facebook.com/post/2",
        published_at=now - timedelta(days=5),
        title="Post retiré",
        caption="Ancienne annonce",
        format_code="text",
        archived_on_platform_at=now - timedelta(days=1),
    )
    sync_entry = SocialAccountSync(
        id_social_accounts=fb_account.id_social_accounts,
        sync_kind="posts",
        started_at=now - timedelta(minutes=10),
        finished_at=now - timedelta(minutes=9),
        sync_outcome="succeeded",
    )
    session.add_all([post_fb, post_ig, post_archived, sync_entry])
    await session.flush()

    # 3. Stats globales & date de dernière importation.
    res_stats = await client.get("/api/v1/publications/stats", headers=headers)
    assert res_stats.status_code == 200, res_stats.text
    stats = res_stats.json()
    assert stats["total_publications"] == 4
    assert stats["withdrawn_count"] == 1
    assert stats["total_views"] == 1700
    assert stats["total_reactions"] == 152
    assert stats["total_comments"] == 22
    assert stats["by_network"]["facebook"] == 2
    assert stats["by_network"]["instagram"] == 1
    assert stats["by_network"]["linkedin"] == 1
    assert stats["by_source"]["platform"] == 3
    assert stats["by_source"]["cycle"] == 1
    assert stats["last_import_at"] is not None
    assert stats["connected_accounts_count"] == 2

    # 4. Liste par défaut (masque les retirées) + pagination.
    res_list = await client.get(
        "/api/v1/publications",
        headers=headers,
        params={"page": 1, "size": 2},
    )
    assert res_list.status_code == 200, res_list.text
    body = res_list.json()
    assert body["total"] == 3
    assert body["pages"] == 2
    assert len(body["items"]) == 2

    # 5. Inclure les retirées.
    res_withdrawn = await client.get(
        "/api/v1/publications",
        headers=headers,
        params={"include_withdrawn": "true"},
    )
    assert res_withdrawn.json()["total"] == 4

    # 6. Filtrer par réseau + tri par vues.
    res_ig = await client.get(
        "/api/v1/publications",
        headers=headers,
        params={"network": "instagram", "sort": "views"},
    )
    ig_items = res_ig.json()["items"]
    assert len(ig_items) == 1
    assert ig_items[0]["title"] == "Reel Instagram ancien"
    assert ig_items[0]["format_code"] == "reel"

    # 7. Filtrer par période 7d (doit exclure le post IG vieux de 40 jours).
    res_7d = await client.get(
        "/api/v1/publications",
        headers=headers,
        params={"period": "7d", "source": "platform"},
    )
    items_7d = res_7d.json()["items"]
    assert len(items_7d) == 1
    assert items_7d[0]["title"] == "Post Facebook récent"

    # 8. Recherche plein texte par hashtag.
    res_q = await client.get(
        "/api/v1/publications",
        headers=headers,
        params={"q": "#Bootcamp"},
    )
    assert res_q.json()["total"] == 1
    assert res_q.json()["items"][0]["title"] == "Post Facebook récent"
