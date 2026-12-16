"""La chaîne des migrations, rejouée depuis une base VIDE.

La base de test et les postes de développement avancent d'une migration à la
fois : ils ne rejouent jamais les anciennes. Or une installation neuve les
enchaîne toutes au démarrage (`deploy/docker-compose.yml`). Ce test crée une
base jetable sur le serveur de test, et la supprime ensuite.

Le rôle de `TEST_DATABASE_URL` doit avoir le droit CREATEDB.
"""

import asyncio
import os
import subprocess
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import NullPool, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from tests.conftest import url_base_de_test

RACINE_BACKEND = Path(__file__).resolve().parents[1]


def _sur_le_serveur(requete: str) -> None:
    """Exécute un ordre hors transaction : CREATE et DROP DATABASE l'exigent."""

    async def executer() -> None:
        moteur = create_async_engine(
            url_base_de_test(), isolation_level="AUTOCOMMIT", poolclass=NullPool
        )
        try:
            async with moteur.connect() as connexion:
                await connexion.execute(text(requete))
        finally:
            await moteur.dispose()

    asyncio.run(executer())


@pytest.fixture
def url_base_vide() -> Iterator[str]:
    nom = f"iagora_vierge_{uuid.uuid4().hex[:12]}"
    _sur_le_serveur(f'CREATE DATABASE "{nom}" TEMPLATE template0')
    try:
        yield make_url(url_base_de_test()).set(database=nom).render_as_string(hide_password=False)
    finally:
        _sur_le_serveur(f'DROP DATABASE "{nom}" WITH (FORCE)')


def _alembic(url: str, *arguments: str) -> None:
    """Lance Alembic comme au déploiement, dans un processus à part.

    Dans le processus de pytest, `alembic/env.py` reconfigurerait la journalisation
    et perturberait les autres tests.
    """
    resultat = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=RACINE_BACKEND,
        env={**os.environ, "DATABASE_URL": url, "PYTHONUTF8": "1"},
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    assert resultat.returncode == 0, resultat.stderr[-4000:]


def test_une_base_vide_monte_jusqu_a_head_et_redescend(url_base_vide: str) -> None:
    _alembic(url_base_vide, "upgrade", "head")
    _alembic(url_base_vide, "downgrade", "base")
    _alembic(url_base_vide, "upgrade", "head")
