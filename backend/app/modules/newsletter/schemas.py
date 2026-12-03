"""Schémas Pydantic du module Newsletter."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

TemplateStatus = Literal["draft", "published"]


# ---------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------


class MailCategoryRead(BaseModel):
    """Une catégorie de courriel, telle que l'écran la montre."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str
    note: str
    sort_order: int


class SendStatusRead(BaseModel):
    """Un état d'envoi."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    label: str
    sort_order: int


# ---------------------------------------------------------------------------
# Modèles de mail
# ---------------------------------------------------------------------------


class MailTemplateCreate(BaseModel):
    """Création d'un modèle. Le corps n'est que le CORPS : pas de bannière."""

    category_code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=160)
    subject: str = Field(..., min_length=1, max_length=200)
    preheader: str | None = Field(default=None, max_length=255)
    body_html: str = Field(..., min_length=1)
    status: TemplateStatus = "draft"


class MailTemplateUpdate(BaseModel):
    """Modification d'un modèle. Un texte changé crée une version hors service (N1)."""

    category_code: str | None = Field(default=None, min_length=1, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=160)
    subject: str | None = Field(default=None, min_length=1, max_length=200)
    preheader: str | None = Field(default=None, max_length=255)
    body_html: str | None = Field(default=None, min_length=1)
    status: TemplateStatus | None = None
    change_note: str | None = Field(default=None, max_length=500)
    language_code: str = Field(default="fr", max_length=10, description="Langue du texte donné.")


class MailTemplateRead(BaseModel):
    """Fiche d'un modèle."""

    model_config = ConfigDict(from_attributes=True)

    id_mail_templates: int
    category_code: str
    category_label: str
    category_note: str
    name: str
    subject: str
    preheader: str | None
    body_html: str
    variables: list[str]
    uses_first_name: bool = Field(
        default=False, description="La version qui partirait s'adresse à chacun par son prénom."
    )
    variables_to_fill: list[str] = Field(
        default_factory=list,
        description=(
            "Variables à renseigner pour envoyer ce modèle : celles du texte, sans les variables "
            "de la coquille ni le prénom de chaque destinataire."
        ),
    )
    status: TemplateStatus = Field(description="« published » : une version est en service.")
    version_label: str = Field(description="Version en service, sinon la dernière.")
    latest_version: int
    in_service_version: int | None
    language: str
    languages: list[str]
    reminder_minutes: list[int] = Field(default_factory=list)
    is_standard: bool
    usage_count: int
    created_by_name: str | None = None
    created_at: datetime
    updated_at: datetime


class MailTemplateVersionRead(BaseModel):
    """Une version enregistrée d'un modèle."""

    model_config = ConfigDict(from_attributes=True)

    id_mail_template_versions: int
    version_number: int
    label: str
    is_in_service: bool
    languages: list[str]
    subject: str
    change_note: str | None
    author_name: str | None = None
    created_at: datetime


class MailTemplatePreviewRead(BaseModel):
    """Le message tel qu'il partira, variables substituées."""

    subject: str
    preheader: str
    html: str
    text: str
    variables: list[str]
    missing_variables: list[str] = Field(
        default_factory=list,
        description=(
            "Variables du modèle qu'aucune valeur ne renseigne : elles partiraient telles quelles."
        ),
    )


class MailTemplatePreviewRequest(BaseModel):
    """Valeurs à injecter dans l'aperçu. Vide = valeurs d'exemple."""

    variables: dict[str, str] = Field(default_factory=dict)
    version: int | None = Field(default=None, description="Vide : la dernière.")
    language: str | None = Field(default=None, max_length=10)


class ReminderSchedulesWrite(BaseModel):
    """Délais de rappel d'un modèle, en minutes avant la séance."""

    minutes: list[Annotated[int, Field(ge=1, le=43200)]] = Field(..., max_length=6)


class NewsletterSettingsRead(BaseModel):
    simulation: bool = Field(description="Les messages s'écrivent dans un dossier.")
    automatic_sending: bool = Field(description="Programmés, rappels et confirmations partent.")
    simulation_folder: str | None = None


# ---------------------------------------------------------------------------
# Envois
# ---------------------------------------------------------------------------


class NewsletterRecipientCreate(BaseModel):
    """Un destinataire d'un envoi."""

    email: EmailStr
    display_name: str | None = Field(default=None, max_length=120)


class NewsletterSendCreate(BaseModel):
    """Déclenchement d'un envoi depuis un modèle publié."""

    id_mail_templates: int
    id_email_accounts: int | None = Field(
        default=None, description="Compte expéditeur. Vide = le compte d'envoi actif."
    )
    event_title: str | None = Field(default=None, max_length=200)
    id_webinars: int | None = Field(
        default=None,
        description="Webinaire dont on tire titre, date, heure, durée et liens (modifiables).",
    )
    recipients: list[NewsletterRecipientCreate] = Field(default_factory=list)
    webinar_audience: bool = Field(
        default=False,
        description="Tous les inscrits du webinaire, pris au moment de l'envoi.",
    )
    scheduled_at: datetime | None = Field(default=None, description="Vide : tout de suite.")
    id_publications: int | None = None
    variables: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "Valeurs du message. Elles l'emportent sur celles du webinaire. `prenom` sert de "
            "valeur par défaut aux destinataires sans nom."
        ),
    )


class NewsletterSendRecipientRead(BaseModel):
    """Le sort d'un destinataire dans un envoi."""

    model_config = ConfigDict(from_attributes=True)

    email: str
    display_name: str | None
    is_delivered: bool
    error_message: str | None
    sent_at: datetime | None
    attempts: int = 0
    is_rejected: bool = False
    retry_after: datetime | None = None
    sending_until: datetime | None = Field(default=None, description="Départ en cours.")


class NewsletterSendRead(BaseModel):
    """Une ligne de la boîte d'envois."""

    model_config = ConfigDict(from_attributes=True)

    id_newsletter_sends: int
    category_code: str
    category_label: str
    status_code: str
    status_label: str
    subject: str
    event_title: str | None
    template_name: str
    template_version: str
    id_mail_templates: int | None
    id_email_accounts: int
    account_label: str
    account_from_email: str
    recipient_count: int
    delivered_count: int
    bounce_count: int
    delivery_rate: int
    failure_note: str | None
    scheduled_at: datetime | None
    sent_at: datetime | None
    created_by_name: str | None = None
    created_at: datetime
    id_webinars: int | None = None
    is_manual: bool = True
    is_registration_confirmation: bool = False
    is_webinar_audience: bool = False


class NewsletterSendHistoryRead(BaseModel):
    status_code: str
    status_label: str
    created_at: datetime
    author_name: str | None = None
    comment: str | None = None


class NewsletterSendCancel(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class NewsletterSendDetailRead(NewsletterSendRead):
    """La fiche d'un envoi, avec le détail par destinataire et le message parti."""

    recipients: list[NewsletterSendRecipientRead]
    html: str | None = None
    history: list[NewsletterSendHistoryRead] = Field(default_factory=list)
    can_cancel: bool = False
    can_retry: bool = False
    excluded_unsubscribed: int = Field(
        default=0, description="Adresses écartées parce que désabonnées."
    )


class WebinarVariablesRead(BaseModel):
    """Valeurs de message que le webinaire fournit : celles qu'il connaît, pas les autres."""

    variables: dict[str, str]


class WebinarNoticeRead(BaseModel):
    """Ce qu'il reste à annoncer aux inscrits : rien quand `kind` est vide."""

    kind: str | None = None
    recipient_count: int = 0
    id_mail_templates: int | None = None
    variables: dict[str, str] | None = None


class CompteRead(BaseModel):
    """Un décompte par code, pour les filtres de la boîte d'envois."""

    code: str
    label: str
    count: int


class UnsubscriptionRead(BaseModel):
    """État d'une adresse désignée par un lien de désinscription."""

    is_unsubscribed: bool


class NewsletterStatsRead(BaseModel):
    """Chiffres d'en-tête de la boîte d'envois.

    Les cumuls ne portent que sur les envois TENTÉS : mêler les envois
    programmés ferait chuter le taux de remise sans raison.
    """

    sends: int
    attempted: int
    targeted: int
    delivered: int
    bounced: int
    delivery_rate: int
    needing_attention: int
    by_category: list[CompteRead]
    by_status: list[CompteRead]
    computed_at: datetime
