"""Lecture des tables de référence communes."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.referentials.models import Language, PublicationType

__all__ = [
    "DEFAULT_LANGUAGE_CODE",
    "Language",
    "PublicationType",
    "find_language",
    "list_languages",
    "list_publication_types",
]

DEFAULT_LANGUAGE_CODE = "fr"


async def list_languages(session: AsyncSession) -> list[Language]:
    """Toutes les langues, désactivées comprises : d'anciens contenus les citent."""
    stmt = select(Language).order_by(Language.sort_order, Language.id_languages)
    return list((await session.execute(stmt)).scalars().all())


async def list_publication_types(session: AsyncSession) -> list[PublicationType]:
    """Tous les types de publication, désactivés compris."""
    stmt = select(PublicationType).order_by(
        PublicationType.sort_order, PublicationType.id_publication_types
    )
    return list((await session.execute(stmt)).scalars().all())


def find_language(languages: list[Language], value: str | None) -> Language | None:
    """Retrouve une langue par son code (« en ») ou son libellé (« Anglais »)."""
    searched = (value or "").strip().casefold()
    if not searched:
        return None
    return next(
        (
            language
            for language in languages
            if searched in (language.code.casefold(), language.label.casefold())
        ),
        None,
    )
