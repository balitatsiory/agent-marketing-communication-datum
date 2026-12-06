"""Fixtures de la messagerie : réglages d'essai, comptes raccordés, personnes avec leurs droits."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from tests.conftest import entete
from tests.modules.publications.test_cycle_p2 import _compte

SECRET = "secret-d-application-d-essai"
PAGE = "PAGE-MSG"
INSTA = "INSTA-MSG"


@pytest.fixture(autouse=True)
def reglages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Les essais ne dépendent pas du `.env` du poste, et rien ne part."""
    monkeypatch.setattr(get_settings(), "META_APP_SECRET", SecretStr(SECRET))
    monkeypatch.setattr(get_settings(), "MESSAGING_SIMULATION", True)
    monkeypatch.setattr(get_settings(), "MESSAGING_WINDOW_WARNING_HOURS", 4)


@pytest.fixture
async def comptes(session: AsyncSession) -> None:
    await _compte(session, "facebook", PAGE)
    await _compte(session, "instagram", INSTA)


@pytest.fixture
def personne(
    fabrique_utilisateur: Callable[..., Awaitable[Any]],
    connexion: Callable[..., Awaitable[dict[str, str]]],
) -> Callable[..., Awaitable[tuple[Any, dict[str, str]]]]:
    async def creer(*droits: str) -> tuple[Any, dict[str, str]]:
        utilisateur = await fabrique_utilisateur(droits=list(droits))
        return utilisateur, entete(await connexion(utilisateur.email))

    return creer
