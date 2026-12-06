"""Formes d'entrée et de sortie du module Messagerie."""

from datetime import date, datetime

from pydantic import BaseModel, Field

from app.modules.messages import constants as c


class ReponseSaisie(BaseModel):
    body: str = Field(min_length=1, max_length=c.LONGUEUR_MAX)


class PieceJointe(BaseModel):
    type: str


class MessageRead(BaseModel):
    id: int
    direction: str
    author_name: str | None
    body: str | None
    attachments: list[PieceJointe]
    send_status: str
    send_error: str | None
    simulated: bool
    occurred_at: datetime
    deleted: bool


class BrouillonRead(BaseModel):
    status: str
    draft: str | None
    error_message: str | None
    model_id: str | None
    total_tokens: int
    cost_usd: float
    created_at: datetime
    # La personne a écrit depuis : le brouillon ne répond plus au dernier message.
    outdated: bool


class ConversationResume(BaseModel):
    id: int
    platform: str
    channel: str
    status: str
    account_name: str
    contact_name: str | None
    preview: str | None
    # Qui a écrit le dernier message : « in » (le contact) ou « out » (nous).
    last_direction: str | None
    last_message_at: datetime
    window_expires_at: datetime | None
    viewed: bool
    # Un brouillon de l'IA a été rédigé pour ce fil, et ce qu'il a coûté en jetons.
    ai_draft_ready: bool
    ai_tokens: int


class ConversationRead(ConversationResume):
    messages: list[MessageRead]
    ai: BrouillonRead | None
    max_length: int
    # Pourquoi on ne peut pas répondre maintenant ; vide : on peut.
    reply_blocked_reason: str | None


class Compteurs(BaseModel):
    total: int
    pending: int
    replied: int
    dm: int
    comment: int
    mention: int
    facebook: int
    instagram: int


class ConversationsPage(BaseModel):
    items: list[ConversationResume]
    total: int
    page: int
    size: int
    counts: Compteurs
    # Les réponses ne partent pas vers Meta.
    simulation: bool


class AnalyticsModel(BaseModel):
    model_id: str
    count: int


class AnalyticsAi(BaseModel):
    generated_count: int
    failed_count: int
    total_tokens: int
    avg_tokens: int
    total_cost_usd: float
    avg_cost_usd: float
    models: list[AnalyticsModel]


class AnalyticsDaily(BaseModel):
    labels: list[str]
    received: list[int]
    sent: list[int]


class AnalyticsRead(BaseModel):
    date_start: date
    date_end: date
    received_count: int
    sent_count: int
    failed_count: int
    opened_count: int
    replied_count: int
    # Part des conversations ouvertes sur la période qui ont reçu une réponse.
    reply_rate_pct: float | None
    pending_count: int
    avg_first_reply_minutes: float | None
    # Messages privés restés sans réponse alors que leur fenêtre s'est fermée dans la période.
    expired_unanswered_count: int
    ai: AnalyticsAi
    daily: AnalyticsDaily
    by_platform: dict[str, int]
    by_channel: dict[str, int]


class HistoryRow(BaseModel):
    id: int
    platform: str
    channel: str
    status: str
    contact_name: str | None
    handled_by: str | None
    first_received: str | None
    last_sent: str | None
    last_message_at: datetime


class HistoryPage(BaseModel):
    items: list[HistoryRow]
    total: int
    page: int
    size: int


class WebhookPermissions(BaseModel):
    topic: str
    permissions: list[str]


class WebhookInfoRead(BaseModel):
    callback_url: str
    # Meta n'appelle qu'une adresse publique en HTTPS.
    is_public: bool
    verify_token_configured: bool
    # Rempli seulement pour qui gère les comptes réseaux.
    verify_token: str | None
    can_see_verify_token: bool
    app_secret_configured: bool
    fields_page: list[str]
    fields_instagram: list[str]
    permissions: list[WebhookPermissions]
    subscribe_command: str
    simulation: bool
    last_event_at: datetime | None
    events_24h: int
    events_unprocessed: int
