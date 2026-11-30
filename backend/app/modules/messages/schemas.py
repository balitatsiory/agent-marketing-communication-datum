"""Schémas Pydantic du module Messagerie unifiée & Réponse assistée (module 12)."""

from datetime import datetime

from pydantic import BaseModel, Field


class AiSourceRead(BaseModel):
    """Source documentaire DATUM Academy citée par l'assistant IA."""

    title: str
    section: str


class AiDraftRead(BaseModel):
    """Brouillon IA persisté en base sur une conversation."""

    model_used: str
    generated_at: datetime
    confidence: int
    tokens_used: int
    cost_usd: float
    sources: list[AiSourceRead] = Field(default_factory=list)
    draft: str


class ConversationMessageRead(BaseModel):
    """Message individuel d'un fil de discussion."""

    id_conversation_messages: int
    sender_type: str
    sender_name: str | None = None
    body: str
    is_comment: bool = False
    sent_via_meta: bool = False
    meta_error: str | None = None
    created_at: datetime


class ConversationRead(BaseModel):
    """Conversation unifiée complète avec ses messages et son brouillon IA."""

    id_message_conversations: int
    external_thread_id: str | None = None
    platform: str
    channel: str
    status: str
    contact_name: str
    contact_handle: str | None = None
    contact_initials: str
    avatar_tone: str
    internal_viewed: bool
    assigned_agent_name: str | None = None
    origin_code: str
    origin_label: str
    window_duration_seconds: int
    window_expires_at: datetime
    ai_state: str
    ai_data: AiDraftRead | None = None
    first_replied_at: datetime | None = None
    last_message_at: datetime
    created_at: datetime
    messages: list[ConversationMessageRead] = Field(default_factory=list)


class InboxCountsRead(BaseModel):
    """Compteurs globaux pour la barre latérale des filtres."""

    total: int
    pending: int
    replied: int
    dm: int
    comment: int
    mention: int
    instagram: int
    facebook: int


class InboxResponse(BaseModel):
    """Réponse complète de la boîte de réception."""

    items: list[ConversationRead]
    counts: InboxCountsRead
    synced_at: datetime


class ReplyCreate(BaseModel):
    """Payload d'envoi d'une réponse humaine validée (E-02)."""

    body: str = Field(..., min_length=1, max_length=4000)


class AiDraftGenerateRequest(BaseModel):
    """Requête de génération IA à la demande."""

    model_id: str | None = Field(default=None, max_length=180)


class SyncResultRead(BaseModel):
    """Résultat d'une synchronisation avec Meta Graph API."""

    synced_at: datetime
    accounts_checked: int
    imported_count: int
    message: str


class AnalyticsModelOptionRead(BaseModel):
    """Modèle IA sélectionnable dans le tableau de bord et l'assistant."""

    model_id: str
    label: str
    rate_per_million: float


class DailySeriesRead(BaseModel):
    """Série quotidienne Reçus vs Répondus."""

    labels: list[str]
    received: list[int]
    replied: list[int]


class PlatformBreakdownRead(BaseModel):
    """Répartition des échanges Instagram vs Facebook."""

    instagram_count: int
    instagram_pct: int
    facebook_count: int
    facebook_pct: int


class OriginBreakdownRead(BaseModel):
    """Répartition par origine de conversation (fenêtres E-03)."""

    organic_24h: int
    click_to_direct_7d: int
    comment_private_reply_7d: int


class MessagesAnalyticsRead(BaseModel):
    """Statistiques & Analyse omnicanale."""

    date_start: str
    date_end: str
    selected_model_id: str
    received_count: int
    replied_count: int
    pending_count: int
    reply_rate_pct: float
    total_tokens: int
    avg_tokens_per_gen: int
    noise_skipped_count: int
    saved_tokens_pct: int
    total_cost_usd: float
    avg_cost_usd: float
    avg_first_reply_minutes: int
    meta_compliance_pct: float
    meta_error_10_count: int
    daily_series: DailySeriesRead
    platform_breakdown: PlatformBreakdownRead
    origin_breakdown: OriginBreakdownRead
    available_models: list[AnalyticsModelOptionRead]


class ConversationHistoryItemRead(BaseModel):
    """Ligne du tableau paginé d'historique des conversations."""

    id_message_conversations: int
    contact_name: str
    platform: str
    channel: str
    status: str
    assigned_agent_name: str | None = None
    first_user_message: str
    last_agent_message: str | None = None
    last_message_at: datetime
