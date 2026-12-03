"""Relevé quotidien (RES-1) et alerte « compte à reconnecter » (RES-3). Meta est simulé."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.modules.notifications.models import Notification
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts import collecte, service
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountStatus,
    SocialAccountSync,
    SocialAccountToken,
)
from app.modules.social_accounts.stats_collector import (
    PostMetaExterne,
    ResultatCollecteStats,
    ResultatImportPosts,
)
from app.modules.social_accounts.verifier import ResultatVerification
from tests.conftest import entete

pytestmark = pytest.mark.asyncio

BASE = "/api/v1/social-accounts"


@dataclass
class FauxMeta:
    """Ce que Meta répond pendant l'essai, et ce qu'on lui a demandé."""

    stats: ResultatCollecteStats = field(
        default_factory=lambda: ResultatCollecteStats(
            ok=True, valeurs_par_jour={date.today(): {"followers": 12}}
        )
    )
    posts: ResultatImportPosts = field(
        default_factory=lambda: ResultatImportPosts(
            ok=True,
            posts=[
                PostMetaExterne(
                    post_external_id="p1", permalink=None, published_at=datetime.now(UTC)
                )
            ],
        )
    )
    verification: ResultatVerification = field(
        default_factory=lambda: ResultatVerification(valide=True)
    )
    appels: list[tuple[str, str]] = field(default_factory=list)
    jours: list[int] = field(default_factory=list)


@pytest.fixture
def meta(monkeypatch: pytest.MonkeyPatch) -> FauxMeta:
    faux = FauxMeta()

    async def stats(_: Any, externe: str, __: str, jours: int = 30) -> ResultatCollecteStats:
        faux.appels.append(("statistics", externe))
        faux.jours.append(jours)
        return faux.stats

    async def posts(_: Any, externe: str, __: str) -> ResultatImportPosts:
        faux.appels.append(("posts", externe))
        return faux.posts

    async def verifier(_: Any, externe: str, __: str) -> ResultatVerification:
        faux.appels.append(("token_check", externe))
        return faux.verification

    monkeypatch.setattr(service, "collecter_statistiques_meta", stats)
    monkeypatch.setattr(service, "importer_posts_meta", posts)
    monkeypatch.setattr(service, "verifier_compte_meta", verifier)
    return faux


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


async def _statut(session: AsyncSession, code: str) -> int:
    return (
        await session.execute(
            select(SocialAccountStatus.id_social_account_statuses).where(
                SocialAccountStatus.code == code
            )
        )
    ).scalar_one()


async def _compte(
    session: AsyncSession,
    reseau: str,
    externe: str,
    *,
    statut: str = "active",
    parent: int | None = None,
) -> int:
    plateforme = (
        await session.execute(select(SocialPlatform).where(SocialPlatform.code == reseau))
    ).scalar_one()
    # La base de test peut ne pas porter les capacités posées par la migration 0004.
    plateforme.supports_account_metrics = reseau != "tiktok"
    compte = SocialAccount(
        id_social_platforms=plateforme.id_social_platforms,
        id_social_account_statuses_current=await _statut(session, statut),
        id_social_accounts_parent=parent,
        account_external_id=externe,
        account_display_name=f"{reseau} {externe}",
        credential_mode="inherited" if parent else "own",
    )
    session.add(compte)
    await session.flush()
    if parent is None:
        session.add(
            SocialAccountToken(
                id_social_accounts=compte.id_social_accounts,
                access_token_encrypted=encrypt_token("jeton"),
            )
        )
        await session.flush()
    return int(compte.id_social_accounts)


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


async def _passages(session: AsyncSession, id_compte: int) -> list[SocialAccountSync]:
    return list(
        (
            await session.execute(
                select(SocialAccountSync)
                .where(SocialAccountSync.id_social_accounts == id_compte)
                .order_by(SocialAccountSync.id_social_account_syncs)
            )
        )
        .scalars()
        .all()
    )


async def _alertes(session: AsyncSession, id_compte: int) -> list[Notification]:
    return list(
        (
            await session.execute(
                select(Notification)
                .where(
                    Notification.notification_type == "account_alert",
                    Notification.entity_id == id_compte,
                )
                .order_by(Notification.id_notifications)
                .execution_options(populate_existing=True)
            )
        )
        .scalars()
        .all()
    )


async def _passer(session: AsyncSession, quand: datetime | None = None) -> int:
    return await collecte.passer(
        _Fabrique(session),  # type: ignore[arg-type]
        maintenant=quand,
    )


async def _dus(session: AsyncSession, ids: set[int], quand: datetime) -> set[tuple[int, str]]:
    return {
        (r.id_social_accounts, r.sorte)
        for r in await collecte.releves_dus(session, quand)
        if r.id_social_accounts in ids
    }


def _expire() -> ResultatCollecteStats:
    return ResultatCollecteStats(ok=False, cause_code="token_expired", message_brut="Meta 190")


@dataclass
class Gestion:
    h: dict[str, str]
    gestionnaire: Any
    collegue: Any
    suspendu: Any


@pytest.fixture
async def gestion(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Gestion:
    gestionnaire = await fabrique_utilisateur(droits=["manage_social_accounts"])
    collegue = await fabrique_utilisateur()
    suspendu = await fabrique_utilisateur(is_active=False)
    return Gestion(entete(await connexion(gestionnaire.email)), gestionnaire, collegue, suspendu)


async def test_seuls_les_comptes_actifs_des_reseaux_lisibles_sont_releves(
    session: AsyncSession, meta: FauxMeta
) -> None:
    page = await _compte(session, "facebook", "REL-FB")
    insta = await _compte(session, "instagram", "REL-IG", parent=page)
    en_panne = await _compte(session, "facebook", "REL-KO", statut="to_reconnect")
    linkedin = await _compte(session, "linkedin", "REL-LI")

    dus = await _dus(session, {page, insta, en_panne, linkedin}, datetime.now(UTC))

    assert dus == {(page, "statistics"), (page, "posts"), (insta, "statistics"), (insta, "posts")}


async def test_un_seul_releve_par_jour_inscrit_comme_automatique(
    session: AsyncSession, meta: FauxMeta
) -> None:
    page = await _compte(session, "facebook", "JOUR-FB")

    await _passer(session)
    passages = await _passages(session, page)
    assert [(p.sync_kind, p.sync_outcome, p.id_users_triggered_by) for p in passages] == [
        ("statistics", "succeeded", None),
        ("posts", "succeeded", None),
    ]
    assert meta.jours == [30]  # première collecte : tout l'historique offert

    await _passer(session)
    assert meta.appels.count(("statistics", "JOUR-FB")) == 1

    # Le lendemain, on ne relit que les derniers jours.
    await _passer(session, datetime.now(UTC) + timedelta(days=1))
    assert meta.appels.count(("statistics", "JOUR-FB")) == 2
    assert meta.appels.count(("posts", "JOUR-FB")) == 2
    assert meta.jours[-1] == 7


async def test_une_actualisation_a_la_main_compte_pour_la_journee(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "MAIN-FB")
    reponse = await client.post(f"{BASE}/{page}/sync-statistics", headers=gestion.h)
    assert reponse.status_code == 200, reponse.text

    assert await _dus(session, {page}, datetime.now(UTC)) == {(page, "posts")}


async def test_une_panne_passagere_fait_revenir_une_heure_plus_tard(
    session: AsyncSession, meta: FauxMeta
) -> None:
    page = await _compte(session, "facebook", "QUOTA-FB")
    meta.stats = ResultatCollecteStats(ok=False, cause_code="rate_limited")

    await _passer(session)

    maintenant = datetime.now(UTC)
    assert (page, "statistics") not in await _dus(session, {page}, maintenant)
    assert await _etat(session, page) == "active"
    assert await _alertes(session, page) == []
    passage = (await _passages(session, page))[0]
    assert passage.retry_after is not None
    assert (page, "statistics") in await _dus(session, {page}, passage.retry_after)


async def test_un_jeton_expire_arrete_les_releves_et_previent_tout_le_monde_une_fois(
    session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "EXP-FB")
    meta.stats = _expire()

    await _passer(session)

    assert await _etat(session, page) == "to_reconnect"
    # Les publications ne sont pas demandées avec des clés qui viennent d'être refusées.
    assert ("posts", "EXP-FB") not in meta.appels
    alertes = await _alertes(session, page)
    destinataires = {a.id_users_recipient for a in alertes}
    assert {gestion.gestionnaire.id_users, gestion.collegue.id_users} <= destinataires
    assert gestion.suspendu.id_users not in destinataires
    assert len(alertes) == len(destinataires)
    premiere = alertes[0]
    assert premiere.title.startswith("Compte à reconnecter — facebook EXP-FB")
    assert premiere.requires_action and premiere.action_url == f"/reseaux/{page}"
    assert premiere.platform_code == "facebook"

    await _passer(session, datetime.now(UTC) + timedelta(days=1))
    assert len(await _alertes(session, page)) == len(alertes)


async def test_reconnecter_la_page_relance_son_instagram_et_solde_les_alertes(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "REC-FB")
    insta = await _compte(session, "instagram", "REC-IG", parent=page)
    meta.stats = _expire()
    await _passer(session)
    assert await _etat(session, insta) == "to_reconnect"
    assert "emprunte les clés de « facebook REC-FB »" in (await _alertes(session, insta))[0].body

    reponse = await client.post(
        f"{BASE}/{page}/reconnect", headers=gestion.h, json={"access_token": "nouveau-jeton-1234"}
    )

    assert reponse.status_code == 200, reponse.text
    assert await _etat(session, page) == "active"
    assert await _etat(session, insta) == "active"
    for compte in (page, insta):
        assert all(a.is_read for a in await _alertes(session, compte))


async def test_une_verification_reussie_solde_les_alertes(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "VER-FB")
    meta.verification = ResultatVerification(valide=False, cause_code="permission_missing")
    await client.post(f"{BASE}/{page}/verify", headers=gestion.h)
    assert await _etat(session, page) == "authorization_incomplete"
    assert (await _alertes(session, page))[0].title.startswith("Autorisation incomplète")

    meta.verification = ResultatVerification(valide=True)
    await client.post(f"{BASE}/{page}/verify", headers=gestion.h)

    assert await _etat(session, page) == "active"
    assert all(a.is_read for a in await _alertes(session, page))


async def test_un_refus_a_l_import_des_publications_met_le_compte_a_reconnecter(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "IMP-FB")
    meta.posts = ResultatImportPosts(ok=False, cause_code="token_revoked", message_brut="190")

    await client.post(f"{BASE}/{page}/sync-posts", headers=gestion.h)

    assert await _etat(session, page) == "to_reconnect"
    assert await _alertes(session, page)


async def test_un_second_passage_est_refuse_tant_que_le_premier_dure(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "DEUX-FB")
    ouvert = SocialAccountSync(
        id_social_accounts=page, sync_kind="statistics", started_at=datetime.now(UTC)
    )
    session.add(ouvert)
    await session.flush()

    reponse = await client.post(f"{BASE}/{page}/sync-statistics", headers=gestion.h)
    assert reponse.status_code == 409, reponse.text
    assert meta.appels == []

    # Resté ouvert trop longtemps : abandonné, le passage suivant part.
    ouvert.started_at = datetime.now(UTC) - timedelta(hours=1)
    await session.flush()
    reponse = await client.post(f"{BASE}/{page}/sync-statistics", headers=gestion.h)
    assert reponse.status_code == 200, reponse.text
    assert ouvert.sync_outcome == "failed"


async def test_un_releve_incomplet_n_efface_pas_les_abonnes_d_un_jour_passe(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "instagram", "HIST-IG")
    hier = date.today() - timedelta(days=1)
    meta.stats = ResultatCollecteStats(ok=True, valeurs_par_jour={hier: {"followers": 40}})
    await client.post(f"{BASE}/{page}/sync-statistics", headers=gestion.h)
    meta.stats = ResultatCollecteStats(
        ok=True, valeurs_par_jour={hier: {"reach": 9}, date.today(): {"followers": 41}}
    )
    await client.post(f"{BASE}/{page}/sync-statistics", headers=gestion.h)

    series = (await client.get(f"{BASE}/{page}/statistics", headers=gestion.h)).json()["series"]

    assert [p["value"] for p in series["followers"]] == [40, 41]
    assert [p["value"] for p in series["reach"]] == [9]
    fiche = (await client.get(f"{BASE}/{page}", headers=gestion.h)).json()
    assert (fiche["metrics"]["followers"], fiche["metrics"]["reach"]) == (41, 9)
