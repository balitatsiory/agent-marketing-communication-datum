"""Formes d'entrée et de sortie du module Messagerie."""

from datetime import datetime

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
    last_message_at: datetime
    window_expires_at: datetime | None
    viewed: bool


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
