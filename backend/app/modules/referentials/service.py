"""Lecture des tables de référence communes."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.modules.platforms.models import SocialPlatform
from app.modules.referentials.models import (
    Format,
    Language,
    PublicationType,
    SocialPlatformFormat,
)

__all__ = [
    "DEFAULT_LANGUAGE_CODE",
    "Format",
    "Language",
    "PublicationType",
    "exiger_format",
    "find_language",
    "formats_par_reseau",
    "list_formats",
    "list_languages",
    "list_publication_types",
    "verifier_formats_acceptes",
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


async def list_formats(session: AsyncSession) -> list[Format]:
    """Tous les formats, désactivés compris : d'anciennes publications les citent."""
    stmt = select(Format).order_by(Format.sort_order, Format.id_formats)
    return list((await session.execute(stmt)).scalars().all())


async def formats_par_reseau(session: AsyncSession) -> dict[str, list[str]]:
    """Codes des formats que chaque réseau accepte, par code de réseau."""
    rows = (
        await session.execute(
            select(SocialPlatform.code, Format.code)
            .join(
                SocialPlatformFormat,
                SocialPlatformFormat.id_social_platforms == SocialPlatform.id_social_platforms,
            )
            .join(Format, Format.id_formats == SocialPlatformFormat.id_formats)
            .order_by(Format.sort_order)
        )
    ).all()
    accepted: dict[str, list[str]] = {}
    for reseau, format_code in rows:
        accepted.setdefault(reseau, []).append(format_code)
    return accepted


async def exiger_format(session: AsyncSession, code: str) -> Format:
    """Le format `code`, ou une erreur 422 s'il n'existe pas ou n'est plus proposé."""
    found = (await session.execute(select(Format).where(Format.code == code))).scalar_one_or_none()
    if found is None or not found.is_enabled:
        raise ApiError(
            "invalid_format", f"Le format « {code} » n'est pas proposé.", status_code=422
        )
    return found


async def verifier_formats_acceptes(
    session: AsyncSession, format_code: str, platform_codes: list[str]
) -> None:
    """422 si un des réseaux choisis n'accepte pas ce format.

    Un réseau sans aucune ligne dans `social_platform_formats` n'est pas contrôlé :
    ses formats ne sont simplement pas encore décrits.
    """
    accepted = await formats_par_reseau(session)
    for code in platform_codes:
        formats = accepted.get(code)
        if formats is not None and format_code not in formats:
            raise ApiError(
                "invalid_format",
                f"Le réseau « {code} » n'accepte pas le format « {format_code} ».",
                status_code=422,
            )
