"""Schémas Pydantic du module Génération de contenu."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Le code d'un format est contrôlé contre la table `formats`, pas contre une liste écrite ici.
FormatCode = Annotated[str, Field(min_length=1, max_length=30)]
ScheduleMode = Literal["now", "later"]
ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh"]


# ---------------------------------------------------------------------------
# Listes de choix
# ---------------------------------------------------------------------------


class ToneRead(BaseModel):
    id_tones: int
    code: str
    label: str


class AngleRead(BaseModel):
    id_generation_text_angles: int
    code: str
    label: str


class LanguageChoiceRead(BaseModel):
    id_languages: int
    code: str
    label: str


class PublicationTypeChoiceRead(BaseModel):
    id_publication_types: int
    code: str
    label: str
    description: str | None = None
    requires_event_dates: bool = False
    requires_registration_url: bool = False


class PlatformChoiceRead(BaseModel):
    code: str
    label: str
    account_names: list[str] = Field(default_factory=list)


class WebinarChoiceRead(BaseModel):
    id_webinars: int
    title: str
    starts_at: datetime | None = None
    registration_url: str | None = None


class GenerationOptionsRead(BaseModel):
    """Tout ce que l'écran propose : tons, angles, langues, types, réseaux, webinaires."""

    tones: list[ToneRead]
    angles: list[AngleRead]
    languages: list[LanguageChoiceRead]
    publication_types: list[PublicationTypeChoiceRead]
    platforms: list[PlatformChoiceRead]
    webinars: list[WebinarChoiceRead]


# ---------------------------------------------------------------------------
# Demande
# ---------------------------------------------------------------------------


class GenerationRequestCreate(BaseModel):
    """Création d'une demande : tout est facultatif, le brief se complète ensuite."""

    model_config = ConfigDict(str_strip_whitespace=True)

    format_code: FormatCode = "image"
    platform_codes: list[str] = Field(default_factory=list, max_length=10)
    subject: str = Field(default="", max_length=2000)


class GenerationRequestUpdate(BaseModel):
    """Modification du brief. Un champ absent reste tel quel ; `null` efface un champ facultatif."""

    model_config = ConfigDict(str_strip_whitespace=True)

    current_step: int | None = Field(default=None, ge=1, le=5)
    format_code: FormatCode | None = None
    platform_codes: list[str] | None = Field(default=None, max_length=10)
    reference_media_ids: list[int] | None = Field(default=None, max_length=8)
    id_publication_types: int | None = None
    id_tones: int | None = None
    id_languages: int | None = None
    id_webinars: int | None = None
    subject: str | None = Field(default=None, max_length=2000)
    visual_description: str | None = Field(default=None, max_length=4000)
    hashtags_min: int | None = Field(default=None, ge=0, le=30)
    hashtags_max: int | None = Field(default=None, ge=0, le=30)
    event_name: str | None = Field(default=None, max_length=255)
    event_starts_at: datetime | None = None
    registration_url: str | None = Field(default=None, max_length=500)
    target_audience: str | None = Field(default=None, max_length=255)
    duration_text: str | None = Field(default=None, max_length=80)
    schedule_mode: ScheduleMode | None = None
    scheduled_at: datetime | None = None
    text_model_id: str | None = Field(default=None, max_length=180)
    text_reasoning_effort: ReasoningEffort | None = None
    image_model_id: str | None = Field(default=None, max_length=180)
    image_reasoning_effort: ReasoningEffort | None = None


class RunRead(BaseModel):
    """Un essai de génération, sans les prompts (voir `RunDetailRead`)."""

    model_config = ConfigDict(from_attributes=True)

    id_generation_runs: int
    run_kind: str
    run_number: int
    status_code: str
    status_label: str
    model_id: str | None = None
    reasoning_effort: str | None = None
    system_prompt_label: str | None = None
    template_prompt_label: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    cost_usd: Decimal | None = None
    latency_ms: int | None = None
    error_message: str | None = None
    created_by_name: str | None = None
    started_at: datetime
    finished_at: datetime | None = None


class RunDetailRead(RunRead):
    """Un essai avec ce qui a été envoyé au modèle."""

    rendered_system_prompt: str | None = None
    rendered_user_prompt: str | None = None
    variables_values: dict[str, object] | None = None


class ProposalRead(BaseModel):
    id_generation_proposals: int
    platform_code: str
    id_generation_runs: int | None = None
    angle_label: str | None = None
    proposal_batch_number: int
    slot_number: int
    title: str
    initial_content: str
    edited_content: str | None = None
    content: str = Field(description="Texte retenu : corrigé s'il l'a été, sinon initial.")
    hashtags: list[str]
    is_selected: bool
    is_copy: bool = False


class VisualRead(BaseModel):
    id_generation_visuals: int
    id_media: int
    url: str
    width: int | None = None
    height: int | None = None
    origin: str
    version_number: int
    visual_batch_number: int
    slot_number: int
    id_generation_visuals_parent: int | None = None
    id_generation_runs: int | None = None
    retouch_prompt: str | None = None
    is_selected: bool
    created_at: datetime


class GenerationRequestRead(BaseModel):
    """Une demande complète : brief, textes, visuels, essais."""

    id_generation_requests: int
    status: str
    current_step: int
    id_users_created_by: int
    created_by_name: str | None = None
    format_code: str
    platform_codes: list[str]
    reference_media_ids: list[int]
    id_publication_types: int | None = None
    id_tones: int | None = None
    id_languages: int | None = None
    id_webinars: int | None = None
    webinar_title: str | None = None
    subject: str
    visual_description: str
    hashtags_min: int
    hashtags_max: int
    event_name: str | None = None
    event_starts_at: datetime | None = None
    registration_url: str | None = None
    target_audience: str | None = None
    duration_text: str | None = None
    schedule_mode: str
    scheduled_at: datetime | None = None
    text_model_id: str | None = None
    text_reasoning_effort: str | None = None
    image_model_id: str | None = None
    image_reasoning_effort: str | None = None
    id_publications: int | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    can_edit: bool
    total_cost_usd: Decimal
    runs: list[RunRead]
    proposals: list[ProposalRead]
    visuals: list[VisualRead]


class GenerationRequestSummaryRead(BaseModel):
    """Une ligne de l'historique."""

    id_generation_requests: int
    status: str
    current_step: int
    subject: str
    format_code: str
    platform_codes: list[str]
    id_users_created_by: int
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime
    runs_count: int
    failed_runs_count: int
    total_cost_usd: Decimal
    models: list[str]
    has_texts: bool
    has_visual: bool
    id_publications: int | None = None
    can_resume: bool


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------


class ProposalUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    edited_content: str | None = Field(default=None, max_length=10000)
    hashtags: list[str] | None = Field(default=None, max_length=40)
    is_selected: bool | None = None


class VisualGenerationInput(BaseModel):
    """Génération de visuels, lancée depuis le bouton de l'étape 4."""

    model_config = ConfigDict(str_strip_whitespace=True)

    mode: Literal["create", "retouch"] = "create"
    count: int = Field(default=1, ge=1, le=3, description="Variantes à produire (création).")
    id_generation_visuals_parent: int | None = Field(
        default=None, description="Visuel à retoucher (retouche)."
    )
    retouch_prompt: str | None = Field(default=None, max_length=2000)


class VisualImportInput(BaseModel):
    id_media: int


class VisualPreviewRead(BaseModel):
    """Le prompt et le modèle d'une génération de visuel, avant de la lancer."""

    system_prompt_text: str
    user_prompt_text: str
    model_id: str | None = None
    model_name: str | None = None
    reasoning_effort: str | None = None
    system_prompt_label: str | None = None
    template_prompt_label: str | None = None
    reference_notes: list[str]
    image_count: int
    unfilled_variables: list[str]
    has_api_key: bool


class PublicationFromRequestInput(BaseModel):
    submit_for_validation: bool = False
    id_users_validator: int | None = None
