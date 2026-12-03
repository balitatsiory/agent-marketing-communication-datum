"""Schémas de la liste générale, des statistiques, de l'import et des options."""

from datetime import datetime

from pydantic import BaseModel, Field


class PublicationSummaryRead(BaseModel):
    id_publications: int
    source: str = "cycle"
    social_post_id: int | None = None
    social_account_id: int | None = None
    account_display_name: str | None = None
    permalink: str | None = None
    media_url: str | None = None
    thumbnail_url: str | None = None
    media_storage_key: str | None = Field(default=None, exclude=True)
    title: str
    caption: str
    format_code: str
    status_code: str
    platform_codes: list[str]
    hashtags: list[str]
    scheduled_at: datetime | None
    published_at: datetime | None
    id_users_author: int
    author_name: str
    author_initials: str
    id_users_validator: int | None
    validator_name: str | None
    view_count: int = 0
    reaction_count: int = 0
    comment_count: int
    share_count: int = 0
    last_synced_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AccountOptionRead(BaseModel):
    id_social_accounts: int
    name: str


class PlatformOptionRead(BaseModel):
    """Un réseau sur lequel au moins un compte est raccordé."""

    code: str
    label: str
    accounts: list[AccountOptionRead]


class WebinarOptionRead(BaseModel):
    id_webinars: int
    title: str
    status_code: str
    starts_at: datetime | None


class WebinarRoleOptionRead(BaseModel):
    code: str
    label: str


class PublicationOptionsRead(BaseModel):
    """Ce que l'écran de rédaction propose : réseaux raccordés, webinaires, rôles."""

    sending_enabled: bool
    platforms: list[PlatformOptionRead]
    webinars: list[WebinarOptionRead]
    webinar_roles: list[WebinarRoleOptionRead]


class PublicationStatsRead(BaseModel):
    total_publications: int
    total_deliveries: int
    total_views: int
    total_reactions: int
    total_comments: int
    total_shares: int
    withdrawn_count: int
    by_network: dict[str, int] = Field(default_factory=dict)
    by_status: dict[str, int] = Field(default_factory=dict)
    by_format: dict[str, int] = Field(default_factory=dict)
    by_source: dict[str, int] = Field(default_factory=dict)
    authors: list[str] = Field(default_factory=list)
    last_import_at: datetime | None = None
    connected_accounts_count: int = 0


class AccountImportItemRead(BaseModel):
    id_social_accounts: int
    platform_code: str
    platform_label: str
    account_display_name: str
    ok: bool
    imported_count: int
    total_fetched: int
    message: str


class PublicationImportResultRead(BaseModel):
    ok: bool
    imported_count: int
    total_fetched: int
    accounts_processed: int
    last_import_at: datetime | None = None
    message: str
    results: list[AccountImportItemRead] = Field(default_factory=list)
