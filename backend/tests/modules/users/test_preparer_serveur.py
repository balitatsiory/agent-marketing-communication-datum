"""Avant la mise en ligne : comptes d'essai fermés, administrateur réel créé (lot D0)."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.users.models import Permission, User, UserPermission
from app.modules.users.schemas import UserCreate
from app.outils import preparer_serveur

pytestmark = pytest.mark.asyncio

MOT_DE_PASSE = "Un-Mot-De-Passe-De-Serveur-1"


async def _droits_actifs(session: AsyncSession, id_users: int) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(UserPermission)
            .where(UserPermission.id_users == id_users, UserPermission.deleted_at.is_(None))
        )
        or 0
    )


async def test_les_comptes_d_essai_ne_peuvent_plus_rien(
    client: AsyncClient,
    session: AsyncSession,
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> None:
    essai = await fabrique_utilisateur(
        email="marie@iagora.example.com", droits=["read_publications"]
    )
    jetons = await connexion(essai.email)
    reel = await fabrique_utilisateur(email="quelquun@datum-essai.fr", droits=["manage_media"])

    fermes = await preparer_serveur.fermer_les_comptes_d_essai(session)

    assert fermes >= 1
    await session.refresh(essai)
    assert essai.is_active is False and essai.deleted_at is not None
    assert await _droits_actifs(session, essai.id_users) == 0
    refus = await client.post(
        "/api/v1/auth/login",
        json={"email": essai.email, "password": "Dev-Mot-De-Passe-2026"},
    )
    assert refus.status_code == 401
    renouvellement = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": jetons["refresh_token"]}
    )
    assert renouvellement.status_code == 401
    await session.refresh(reel)
    assert reel.is_active is True and await _droits_actifs(session, reel.id_users) == 1


async def test_l_administrateur_a_tous_les_droits_et_une_vraie_adresse(
    session: AsyncSession,
) -> None:
    def demande(email: str, mot_de_passe: str = MOT_DE_PASSE) -> UserCreate:
        return UserCreate(email=email, password=mot_de_passe, first_name="A", last_name="B")

    with pytest.raises(ValueError, match="essai"):
        await preparer_serveur.creer_administrateur(session, demande("admin@iagora.example.com"))
    # Onze caractères : acceptés par le schéma (10), refusés pour l'administrateur (12).
    trop_court = demande("chef@datum-essai.fr", "Court-12345")
    with pytest.raises(ValueError, match="12 caractères au moins"):
        await preparer_serveur.creer_administrateur(session, trop_court)

    admin = await preparer_serveur.creer_administrateur(session, demande("chef@datum-essai.fr"))

    total = await session.scalar(select(func.count()).select_from(Permission))
    assert await _droits_actifs(session, admin.id_users) == total
    assert (await session.get(User, admin.id_users)) is not None
    with pytest.raises(ValueError, match="déjà"):
        await preparer_serveur.creer_administrateur(session, demande("chef@datum-essai.fr"))


async def test_un_mot_de_passe_refuse_n_est_jamais_affiche(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    saisies = iter(["chef@datum-essai.fr", "A", "B"])
    monkeypatch.setattr("builtins.input", lambda _: next(saisies))
    monkeypatch.setattr(preparer_serveur.getpass, "getpass", lambda _: "Secret-99")

    assert await preparer_serveur._executer() == 1

    sortie = capsys.readouterr()
    assert "password" in sortie.err
    assert "Secret-99" not in sortie.err + sortie.out
