"""Reprend les intervenants des webinaires depuis un fichier JSON.

    python -m scripts.import_intervenants personnes.json [--dry-run]

La base est celle de la configuration : le script l'annonce avant d'écrire.
Rejouable sans doublon. Les webinaires doivent déjà être en base ; ceux du
fichier qui n'y sont pas sont listés, et rattachés à un passage ultérieur.
Aucune photo n'est reprise : elle se saisit à l'écran « Médias de référence ».
"""

import argparse
import asyncio
import sys
from pathlib import Path

from pydantic import ValidationError

from app.core.config import get_settings
from app.core.database import SessionFactory
from app.modules.meeting_speakers.import_schemas import PeopleExport
from app.modules.meeting_speakers.importer import SpeakerImportReport, import_people
from app.modules.meeting_speakers.service import SaveOutcome


def _arguments() -> argparse.Namespace:
    analyseur = argparse.ArgumentParser(description="Importer les intervenants.")
    analyseur.add_argument("fichier", type=Path, help="personnes.json")
    analyseur.add_argument(
        "--dry-run", action="store_true", help="Afficher le bilan sans rien enregistrer."
    )
    return analyseur.parse_args()


def _print_report(report: SpeakerImportReport) -> None:
    print(
        f"Personnes : {report.outcomes[SaveOutcome.CREATED]} créée(s), "
        f"{report.outcomes[SaveOutcome.UPDATED]} mise(s) à jour, "
        f"{report.outcomes[SaveOutcome.UNCHANGED]} inchangée(s).\n"
        f"Rattachements aux webinaires : {report.links_created} créé(s), "
        f"{report.links_already_handled} déjà traité(s)."
    )
    if report.missing_webinars:
        print(f"Webinaires introuvables en base ({len(report.missing_webinars)}) :")
        for slug, codes in sorted(report.missing_webinars.items()):
            print(f"  - {slug} (cité par {', '.join(codes)})")
    else:
        print("Webinaires introuvables en base : aucun.")
    if report.people_without_webinar:
        print(
            f"Personnes sans webinaire ({len(report.people_without_webinar)}) : "
            f"{', '.join(report.people_without_webinar)}."
        )
    for warning in report.warnings:
        print(f"Attention : {warning}")


async def importer_fichier(arguments: argparse.Namespace) -> int:
    try:
        export = PeopleExport.model_validate_json(arguments.fichier.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValidationError) as erreur:
        print(f"Refus : {erreur}", file=sys.stderr)
        return 1

    print(f"Base : {(get_settings().DATABASE_URL.path or '').lstrip('/')}")
    async with SessionFactory() as session:
        report = await import_people(session, export)
        if arguments.dry_run:
            await session.rollback()
        else:
            await session.commit()
    _print_report(report)
    if arguments.dry_run:
        print("Essai : rien n'a été enregistré.")
    return 0


if __name__ == "__main__":
    # La console Windows n'est pas toujours en UTF-8 : un nom accentué ne doit rien casser.
    for flux in (sys.stdout, sys.stderr):
        if hasattr(flux, "reconfigure"):
            flux.reconfigure(errors="replace")
    sys.exit(asyncio.run(importer_fichier(_arguments())))
