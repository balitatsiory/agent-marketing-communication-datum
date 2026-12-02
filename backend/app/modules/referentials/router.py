"""Routes de lecture des référentiels communs."""

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import SessionDep
from app.modules.platforms.models import SocialPlatform
from app.modules.referentials import service
from app.modules.referentials.schemas import FormatRead, FormatsRead, PlatformFormatsRead
from app.modules.users.deps import CurrentUser

router = APIRouter(prefix="/referentials", tags=["referentials"])


@router.get(
    "/formats",
    response_model=FormatsRead,
    summary="Formats de publication, formats par réseau et limites de légende",
)
async def formats(_: CurrentUser, session: SessionDep) -> FormatsRead:
    formats_lus = await service.list_formats(session)
    par_reseau = await service.formats_par_reseau(session)
    reseaux = (
        (await session.execute(select(SocialPlatform).order_by(SocialPlatform.id_social_platforms)))
        .scalars()
        .all()
    )
    return FormatsRead(
        formats=[
            FormatRead(
                code=f.code,
                label=f.label,
                min_media_count=f.min_media_count,
                max_media_count=f.max_media_count,
                accepted_media_kinds=list(f.accepted_media_kinds_json),
                hint=f.hint,
                image_aspect_ratio=f.image_aspect_ratio,
                is_enabled=f.is_enabled,
            )
            for f in formats_lus
        ],
        platforms=[
            PlatformFormatsRead(
                code=r.code,
                label=r.label,
                format_codes=par_reseau.get(r.code, []),
                max_caption_length=r.max_description_length,
                is_enabled=r.is_enabled,
            )
            for r in reseaux
        ],
    )
