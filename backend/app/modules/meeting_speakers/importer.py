"""Reprise des intervenants relevés sur le site, et de leurs webinaires.

Rejouable sans doublon : une personne est retrouvée par son code, un webinaire
par son slug du site. Chaque couple (personne, slug) n'est rattaché qu'une fois :
un intervenant retiré d'une fiche à l'écran n'y revient pas au passage suivant.
La photo n'est jamais lue ni écrite.
"""

from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.meeting_speakers import service
from app.modules.meeting_speakers.constants import SpeakerStatus
from app.modules.meeting_speakers.import_schemas import ImportedPerson, PeopleExport
from app.modules.meeting_speakers.service import SaveOutcome, SpeakerData
from app.modules.webinars import service as webinars_service

STATUS_BY_CONFIDENCE = {"sure": SpeakerStatus.CONFIRMED, "a_valider": SpeakerStatus.TO_REVIEW}
# Slugs déjà traités, rangés dans `meeting_speakers.import_details_json`.
LINKED_SLUGS = "linked_slugs"


@dataclass
class SpeakerImportReport:
    outcomes: Counter[SaveOutcome] = field(default_factory=Counter)
    links_created: int = 0
    links_already_handled: int = 0
    # Slug introuvable en base -> codes des personnes qui le citent.
    missing_webinars: dict[str, list[str]] = field(default_factory=dict)
    people_without_webinar: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _check_file(export: PeopleExport) -> list[str]:
    warnings = []
    if export.announced_count is not None and export.announced_count != len(export.people):
        warnings.append(
            f"le fichier annonce {export.announced_count} personnes "
            f"mais en contient {len(export.people)}."
        )
    counts = Counter(person.code for person in export.people)
    for code, count in counts.items():
        if count > 1:
            warnings.append(f"{code} : cité {count} fois, la dernière fiche l'emporte.")
    warnings.extend(
        f"{person.code} : la photo du fichier n'est pas reprise, la saisir à l'écran."
        for person in export.people
        if person.photo
    )
    return warnings


async def _link_webinars(
    session: AsyncSession,
    id_speaker: int,
    person: ImportedPerson,
    webinar_ids: dict[str, int],
    report: SpeakerImportReport,
) -> None:
    details = await service.get_import_details(session, id_speaker)
    handled: list[str] = list(details.get(LINKED_SLUGS) or [])
    for slug in dict.fromkeys(person.webinar_slugs):
        if slug in handled:
            report.links_already_handled += 1
            continue
        id_webinars = webinar_ids.get(slug)
        if id_webinars is None:
            report.missing_webinars.setdefault(slug, []).append(person.code)
            continue
        if await webinars_service.add_speaker(session, id_webinars, id_speaker):
            report.links_created += 1
        else:
            report.links_already_handled += 1
        handled.append(slug)
    await service.set_import_details(session, id_speaker, {**details, LINKED_SLUGS: handled})


async def import_people(session: AsyncSession, export: PeopleExport) -> SpeakerImportReport:
    """Reprend toutes les personnes du fichier, sans valider la transaction."""
    report = SpeakerImportReport(warnings=_check_file(export))
    webinar_ids = await webinars_service.find_ids_by_site_slugs(
        session, {slug for person in export.people for slug in person.webinar_slugs}
    )
    for person in export.people:
        id_speaker, outcome = await service.save_imported_speaker(
            session,
            SpeakerData(
                code=person.code,
                full_name=person.full_name,
                honorific=person.honorific or None,
                organizations=person.organizations,
                roles=person.roles,
                name_variants=person.name_variants,
                is_name_partial=person.is_name_partial,
                status_code=STATUS_BY_CONFIDENCE[person.confidence],
            ),
            {"sources": person.sources, "excerpt": person.excerpt},
        )
        report.outcomes[outcome] += 1
        if not person.webinar_slugs:
            report.people_without_webinar.append(person.code)
        await _link_webinars(session, id_speaker, person, webinar_ids, report)
    return report
