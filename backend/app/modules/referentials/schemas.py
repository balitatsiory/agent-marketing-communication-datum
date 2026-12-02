"""Formats et limites, tels que les écrans les lisent."""

from pydantic import BaseModel, ConfigDict


class FormatRead(BaseModel):
    """Un format de publication et ses bornes de médias."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str
    min_media_count: int
    max_media_count: int
    accepted_media_kinds: list[str]
    hint: str | None
    image_aspect_ratio: str | None
    is_enabled: bool


class PlatformFormatsRead(BaseModel):
    """Ce qu'un réseau accepte : ses formats et la longueur de légende."""

    code: str
    label: str
    format_codes: list[str]
    max_caption_length: int | None
    is_enabled: bool


class FormatsRead(BaseModel):
    formats: list[FormatRead]
    platforms: list[PlatformFormatsRead]
