"""Sauvegarde puis retire les tables « pilotes » de publications.

Certaines bases locales contiennent onze tables (`formats`, `platform_formats`,
`publications`…) créées par une migration de travail qui n'a jamais été fusionnée dans
`main`. Les migrations `0020` (`formats`) et suivantes créent les tables définitives et
échouent si ces tables existent encore.

Par défaut, le script **ne supprime rien** : il liste les tables trouvées et leur nombre de
lignes. Avec `--confirmer`, il écrit d'abord une sauvegarde JSON de toutes les lignes, puis
supprime les tables.

    python -m scripts.retirer_tables_pilote_publications
    python -m scripts.retirer_tables_pilote_publications --confirmer

Il agit sur la base de `DATABASE_URL`. `publication_workflows` (les publications actuelles)
n'est jamais touchée.
"""

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.core.database import engine

# Du plus dépendant au moins dépendant : l'ordre de suppression.
TABLES_PILOTE = (
    "history_publication_targets",
    "history_publications",
    "publication_media",
    "publication_targets",
    "publications",
    "platform_formats",
    "formats",
    "delivery_event_types",
    "publication_event_types",
    "delivery_statuses",
    "publication_statuses",
)


async def _existantes(connexion: AsyncConnection) -> list[str]:
    rows = await connexion.execute(
        text(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = ANY(:noms)"
        ),
        {"noms": list(TABLES_PILOTE)},
    )
    presentes = {r[0] for r in rows}
    return [t for t in TABLES_PILOTE if t in presentes]


async def _contenu(connexion: AsyncConnection, table: str) -> list[dict[str, Any]]:
    # Les noms viennent de TABLES_PILOTE, jamais d'une saisie.
    rows = await connexion.execute(text(f"SELECT row_to_json(t) FROM {table} t"))
    return [r[0] for r in rows]


async def principal(confirmer: bool) -> int:
    async with engine.connect() as connexion:
        tables = await _existantes(connexion)
        if not tables:
            print("Aucune table pilote : rien à faire.")
            return 0
        contenus = {t: await _contenu(connexion, t) for t in tables}

    print("Tables pilotes trouvées :")
    for table in tables:
        print(f"  {table:32} {len(contenus[table]):>6} ligne(s)")
    if not confirmer:
        print(
            "\nSimulation : rien n'est supprimé. "
            "Relancez avec --confirmer pour sauvegarder puis retirer."
        )
        return 0

    sauvegarde = Path(
        f"sauvegarde_tables_pilote_publications_{datetime.now(UTC):%Y%m%d_%H%M%S}.json"
    )
    sauvegarde.write_text(
        json.dumps(contenus, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(f"\nSauvegarde écrite : {sauvegarde.resolve()}")

    async with engine.begin() as connexion:
        for table in tables:
            await connexion.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
            print(f"  supprimée : {table}")
    print("Terminé. Vous pouvez appliquer `alembic upgrade head`.")
    return 0


if __name__ == "__main__":
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument(
        "--confirmer", action="store_true", help="Sauvegarder puis supprimer les tables."
    )
    arguments = analyseur.parse_args()

    async def lancer() -> int:
        try:
            return await principal(arguments.confirmer)
        finally:
            await engine.dispose()

    sys.exit(asyncio.run(lancer()))
