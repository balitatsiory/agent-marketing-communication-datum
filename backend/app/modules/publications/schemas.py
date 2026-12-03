"""Schémas Pydantic du module Publications et cycle de validation."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ValidatorOptionRead(BaseModel):
    id_users: int
    full_name: str
    initials: str
    email: str
    is_self: bool = False


class PublicationEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_publication_events: int
    id_publications: int
    kind: str
    label: str
    comment: str | None
    id_users_author: int | None
    author_name: str
    author_initials: str
    created_at: datetime


class PublicationCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    caption: str = Field(default="")
    captions_by_platform: dict[str, str] | None = None
    format_code: str = Field(default="image", max_length=40)
    platform_codes: list[str] = Field(min_length=1)
    hashtags: list[str] | None = None
    media_items: list[dict[str, Any]] | None = None
    scheduled_at: datetime | None = None
    id_users_validator: int | None = None
    id_webinars: int | None = None
    webinar_role_code: str | None = Field(
        default=None,
        max_length=40,
        description="Rôle de la publication pour le webinaire lié (promotion, compte rendu...).",
    )
    submit_for_validation: bool = False


class PublicationUpdate(BaseModel):
    """Champs modifiables. Un champ absent reste tel quel ; `id_webinars` et
    `webinar_role_code` présents (même à `null`) remplacent le lien."""

    title: str | None = Field(default=None, min_length=1, max_length=255)
    caption: str | None = None
    captions_by_platform: dict[str, str] | None = None
    format_code: str | None = Field(default=None, max_length=40)
    platform_codes: list[str] | None = None
    hashtags: list[str] | None = None
    media_items: list[dict[str, Any]] | None = None
    scheduled_at: datetime | None = None
    id_users_validator: int | None = None
    id_webinars: int | None = None
    webinar_role_code: str | None = Field(default=None, max_length=40)


class WithdrawInput(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class SubmitValidationInput(BaseModel):
    id_users_validator: int | None = None
    comment: str | None = None


class CommentInput(BaseModel):
    comment: str = Field(min_length=1, max_length=2000)


class ApprovePublicationInput(BaseModel):
    publish_now: bool = False
    comment: str | None = Field(default=None, max_length=2000)


class PublicationSummaryRead(BaseModel):
    id_publications: int
    source: str = "workflow"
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


class PublicationDeliveryRead(BaseModel):
    """Résultat de l'envoi sur un réseau."""

    model_config = ConfigDict(from_attributes=True)

    platform_code: str
    status_code: str
    external_post_id: str | None
    permalink: str | None
    error_message: str | None
    attempts: int
    last_attempt_at: datetime | None
    published_at: datetime | None


class PublicationDetailRead(PublicationSummaryRead):
    captions_by_platform: dict[str, str] | None
    media_items: list[dict[str, Any]] | None
    events: list[PublicationEventRead]
    id_webinars: int | None = None
    webinar_title: str | None = None
    webinar_role_code: str | None = None
    webinar_role_label: str | None = None
    deliveries: list[PublicationDeliveryRead] = Field(default_factory=list)
    sending_enabled: bool = False
    allowed_actions: list[str] = Field(default_factory=list)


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
