"""Relevé quotidien (RES-1) et alerte « compte à reconnecter » (RES-3). Meta est simulé."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_token
from app.modules.notifications import service as notifications
from app.modules.notifications.models import Notification, NotificationEvent
from app.modules.notifications.schemas import NotificationRead
from app.modules.platforms.models import SocialPlatform
from app.modules.social_accounts import collecte, etats, service, stats_collector
from app.modules.social_accounts.models import (
    SocialAccount,
    SocialAccountErrorCause,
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
    # Ce qui se passe ailleurs pendant qu'une vérification attend la réponse.
    pendant_la_verification: Callable[[], Awaitable[None]] | None = None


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
        if faux.pendant_la_verification is not None:
            await faux.pendant_la_verification()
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


async def _alertes(session: AsyncSession, id_compte: int) -> list[NotificationRead]:
    """Les alertes de ce compte, chez chacun de leurs destinataires, dans l'ordre d'émission."""
    destinataires = (
        await session.execute(
            select(Notification.id_users)
            .join(
                NotificationEvent,
                NotificationEvent.id_notification_events == Notification.id_notification_events,
            )
            .where(NotificationEvent.id_social_accounts == id_compte)
            .distinct()
        )
    ).scalars()
    fiches = [
        lue.fiche
        for id_users in destinataires.all()
        for lue in await notifications._lire(session, id_users)
        if lue.fiche.entity_type == "social_account" and lue.fiche.entity_id == id_compte
    ]
    return sorted(fiches, key=lambda f: f.id_notifications)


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
    assert premiere.notification_type == "COMPTE_A_RECONNECTER"
    assert premiere.body.startswith("Le compte facebook EXP-FB (")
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
    assert (await _alertes(session, page))[0].notification_type == "AUTORISATION_INCOMPLETE"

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


async def test_les_causes_de_panne_sont_celles_de_la_conception(session: AsyncSession) -> None:
    lignes = (
        await session.execute(
            select(
                SocialAccountErrorCause.code,
                SocialAccountErrorCause.writes_on_account,
                SocialAccountStatus.code,
            ).outerjoin(
                SocialAccountStatus,
                SocialAccountStatus.id_social_account_statuses
                == SocialAccountErrorCause.id_social_account_statuses_target,
            )
        )
    ).all()

    assert {code: (ecrit, etat) for code, ecrit, etat in lignes} == {
        "token_expired": (True, "to_reconnect"),
        "authorization_removed": (True, "to_reconnect"),
        "permission_missing": (True, "authorization_incomplete"),
        "publishing_not_authorized": (True, "to_reconnect"),
        "rate_limited": (False, None),
        "platform_unavailable": (False, None),
        "unknown": (True, None),
    }


async def test_minuit_n_abrege_pas_l_attente_apres_une_panne() -> None:
    echec = datetime(2026, 12, 3, 23, 55, tzinfo=UTC)
    passage = SocialAccountSync(
        started_at=echec,
        finished_at=echec,
        sync_outcome="failed",
        retry_after=echec + timedelta(hours=1),
    )

    assert not collecte._du(passage, echec + timedelta(minutes=6))
    assert collecte._du(passage, echec + timedelta(hours=1))


async def test_une_actualisation_faite_pendant_la_tournee_n_est_pas_refaite(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "TOUR-FB")
    maintenant = datetime.now(UTC)
    prevu = next(
        r
        for r in await collecte.releves_dus(session, maintenant)
        if r.id_social_accounts == page and r.sorte == "statistics"
    )
    await client.post(f"{BASE}/{page}/sync-statistics", headers=gestion.h)

    assert await collecte.relever(session, prevu, maintenant) is False
    assert meta.appels.count(("statistics", "TOUR-FB")) == 1


async def test_une_verification_reussie_n_efface_pas_une_panne_constatee_entre_temps(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "TARD-FB")

    async def un_releve_echoue() -> None:
        compte = await session.get(SocialAccount, page)
        assert compte is not None
        cause = await etats.cause_par_code(session, "token_expired")
        await etats.appliquer_cause(session, compte, cause, "Meta 190", None)
        await session.flush()

    meta.pendant_la_verification = un_releve_echoue

    reponse = await client.post(f"{BASE}/{page}/verify", headers=gestion.h)

    assert reponse.status_code == 200, reponse.text
    assert await _etat(session, page) == "to_reconnect"
    assert not any(a.is_read for a in await _alertes(session, page))


async def test_une_autorisation_retiree_puis_reconnectee_relance_aussi_l_instagram(
    client: AsyncClient, session: AsyncSession, meta: FauxMeta, gestion: Gestion
) -> None:
    page = await _compte(session, "facebook", "REV-FB")
    insta = await _compte(session, "instagram", "REV-IG", parent=page)
    meta.stats = ResultatCollecteStats(ok=False, cause_code="token_revoked", message_brut="190")
    await _passer(session)
    assert await _etat(session, insta) == "to_reconnect"

    await client.post(
        f"{BASE}/{page}/reconnect", headers=gestion.h, json={"access_token": "nouveau-jeton-1234"}
    )

    assert await _etat(session, insta) == "active"


@pytest.mark.parametrize(
    ("statut_http", "corps", "cause"),
    [
        (429, {}, "rate_limited"),
        (503, {}, "platform_unavailable"),
        (400, {"error": {"code": 4, "message": "limit"}}, "rate_limited"),
        # Une mesure refusée n'empêche pas de garder les abonnés.
        (400, {"error": {"code": 100, "message": "invalid metric"}}, None),
    ],
)
async def test_un_incident_sur_les_mesures_fait_echouer_le_passage(
    monkeypatch: pytest.MonkeyPatch, statut_http: int, corps: dict[str, Any], cause: str | None
) -> None:
    def repondre(requete: httpx.Request) -> httpx.Response:
        if requete.url.path.endswith("/insights"):
            return httpx.Response(statut_http, json=corps)
        return httpx.Response(200, json={"id": "IG1", "followers_count": 5})

    vrai_client = httpx.AsyncClient
    monkeypatch.setattr(
        stats_collector.httpx,
        "AsyncClient",
        lambda **_: vrai_client(transport=httpx.MockTransport(repondre)),
    )

    resultat = await stats_collector.collecter_statistiques_meta(
        SocialPlatform(code="instagram", label="Instagram", api_base_url="https://graph.test"),
        "IG1",
        "jeton",
    )

    assert resultat.cause_code == cause
    assert resultat.ok is (cause is None)
    assert resultat.est_panne_passage is (cause is not None)
