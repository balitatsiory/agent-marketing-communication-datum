"""Schémas Pydantic du module Webinaires."""

import re
from datetime import date, datetime
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    model_validator,
)

from app.modules.meeting_speakers.constants import WEBINAR_SPEAKERS_MAX
from app.modules.meeting_speakers.schemas import SpeakerCard
from app.modules.webinars.constants import ZOOM_PASSCODE_PATTERN, ZOOM_TOPIC_MAX

LinkMode = Literal["zoom_auto", "manual"]
RegistrationMode = Literal["none", "zoom_page", "iagora_form", "external"]
Origin = Literal["manual", "zoom_sync", "site_import"]
SortKey = Literal["date", "title", "registrations", "created"]
SortDirection = Literal["asc", "desc"]


def _adresse_web(valeur: str) -> str:
    """Seules les adresses http(s) sont admises : elles finissent dans des liens."""
    morceaux = urlsplit(valeur)
    if morceaux.scheme not in ("http", "https") or not morceaux.netloc:
        raise ValueError("L'adresse doit commencer par http:// ou https://.")
    return valeur


def _numero_de_reunion(valeur: str) -> str:
    """Les espaces de saisie retirés, il doit rester un numéro."""
    chiffres = valeur.replace(" ", "")
    if not re.fullmatch(r"[0-9]{9,15}", chiffres):
        raise ValueError("Un numéro de réunion compte de 9 à 15 chiffres.")
    return chiffres


WebUrl = Annotated[str, Field(max_length=1024), AfterValidator(_adresse_web)]
# Un nom de personne : ni balise ni retour à la ligne, il finit dans des courriels.
PersonName = Annotated[str, Field(min_length=1, max_length=120, pattern=r"^[^<>\x00-\x1f]+$")]


# ---------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------


class RefItem(BaseModel):
    code: str
    label: str


class WebinarCategoryCreate(BaseModel):
    label: str = Field(min_length=1, max_length=120)


class CountItem(BaseModel):
    code: str
    label: str
    count: int


class WebinarReferenceRead(BaseModel):
    """Listes de valeurs des écrans Webinaires."""

    statuses: list[RefItem]
    types: list[RefItem]
    categories: list[RefItem]
    publication_types: list[RefItem]
    platforms: list[RefItem]


# ---------------------------------------------------------------------------
# Publications liées et pages d'inscription
# ---------------------------------------------------------------------------


class PublicationLinkCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    type_code: str = Field(..., max_length=40)
    url: WebUrl | None = None
    id_publications: int | None = Field(
        default=None, description="Publication IAGORA à lier, à la place d'une adresse."
    )
    platform_code: str | None = Field(default=None, max_length=40)
    label: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _une_seule_cible(self) -> "PublicationLinkCreate":
        if (self.url is None) == (self.id_publications is None):
            raise ValueError("Donnez une publication IAGORA ou une adresse, pas les deux.")
        return self


class PublicationLinkRead(BaseModel):
    id_webinar_publication_links: int
    type_code: str
    type_label: str
    platform_code: str | None
    platform_label: str | None
    url: str | None = Field(
        description="Adresse externe, ou adresse sur le réseau d'une publication parue."
    )
    id_publications: int | None = None
    publication_status_label: str | None = None
    label: str | None
    created_by_name: str | None
    created_at: datetime


class RegistrationPageRead(BaseModel):
    id_webinar_registration_pages: int
    kind: str
    slug: str
    url: str | None
    is_active: bool
    id_webinars: int | None
    webinar_title: str | None
    id_webinars_candidate: int | None
    candidate_title: str | None
    candidate_score: float | None
    event_starts_at: datetime | None
    event_ends_at: datetime | None
    note: str | None


class RegistrationPageLink(BaseModel):
    """Rattache une page à un webinaire, ou la détache (`null`)."""

    id_webinars: int | None


# ---------------------------------------------------------------------------
# Webinaires
# ---------------------------------------------------------------------------


class MeetingSettings(BaseModel):
    """Réglages d'une réunion créée sur Zoom."""

    passcode: str | None = Field(default=None, pattern=ZOOM_PASSCODE_PATTERN)
    waiting_room: bool = True
    join_before_host: bool = False
    mute_upon_entry: bool = True
    host_video: bool = True
    participant_video: bool = False
    auto_recording: Literal["none", "local", "cloud"] = "none"
    email_notification: bool = Field(
        default=True, description="Zoom envoie la confirmation à chaque inscrit."
    )


class WebinarCreate(BaseModel):
    """Création d'une fiche. Elle naît en brouillon : seul le titre est exigé."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(..., min_length=1, max_length=ZOOM_TOPIC_MAX)
    description: str | None = Field(default=None, max_length=10_000)
    category_codes: list[str] = Field(default_factory=list, max_length=20)
    speaker_ids: list[int] = Field(
        default_factory=list,
        max_length=WEBINAR_SPEAKERS_MAX,
        description="Intervenants, dans l'ordre d'affichage.",
    )
    starts_at: AwareDatetime | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    timezone: str | None = Field(default=None, max_length=64)
    link_mode: LinkMode = "zoom_auto"
    id_zoom_accounts: int | None = None
    join_url: WebUrl | None = None
    registration_mode: RegistrationMode = "none"
    registration_url: WebUrl | None = None
    replay_url: WebUrl | None = None
    meeting_settings: MeetingSettings = Field(default_factory=MeetingSettings)
    publication_links: list[PublicationLinkCreate] = Field(default_factory=list, max_length=30)


class ChangeNotice(BaseModel):
    """Le message validé à l'écran, envoyé aux inscrits à l'enregistrement (WEB-13)."""

    variables: dict[str, str] = Field(default_factory=dict, max_length=20)


class NoticeBlocker(BaseModel):
    code: str
    message: str


class ChangeNoticePreparation(BaseModel):
    """Ce qu'il faudra envoyer avant de pouvoir enregistrer un report ou une annulation."""

    required: bool
    recipient_count: int
    id_mail_templates: int | None
    template_name: str | None
    sender: str | None
    variables: dict[str, str]
    needs_default_name: bool
    blockers: list[NoticeBlocker]


class WebinarUpdate(BaseModel):
    """Modification partielle : seuls les champs envoyés changent."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=10_000)
    category_codes: list[str] | None = Field(default=None, max_length=20)
    speaker_ids: list[int] | None = Field(default=None, max_length=WEBINAR_SPEAKERS_MAX)
    starts_at: AwareDatetime | None = None
    is_date_confirmed: bool | None = None
    duration_minutes: int | None = Field(default=None, ge=1, le=1440)
    timezone: str | None = Field(default=None, max_length=64)
    link_mode: LinkMode | None = None
    id_zoom_accounts: int | None = None
    join_url: WebUrl | None = None
    registration_mode: RegistrationMode | None = None
    registration_url: WebUrl | None = None
    replay_url: WebUrl | None = None
    meeting_settings: MeetingSettings | None = None
    change_comment: str | None = Field(
        default=None, max_length=2000, description="Motif du report ou du changement."
    )
    notice: ChangeNotice | None = Field(
        default=None, description="Exigé pour reporter un webinaire qui a des inscrits."
    )


class WebinarListItem(BaseModel):
    id_webinars: int
    title: str
    status_code: str = Field(..., description="État effectif : « passé » se déduit de la date.")
    status_label: str
    type_code: str
    type_label: str
    origin: Origin
    categories: list[RefItem]
    speakers: list[SpeakerCard]
    id_zoom_accounts: int | None
    zoom_account_label: str | None
    external_zoom_meeting_id: int | None
    starts_at: datetime | None
    ends_at: datetime | None
    is_date_confirmed: bool
    is_time_known: bool
    published_on: date | None
    duration_minutes: int | None
    join_url: str | None
    registration_mode: RegistrationMode
    registration_url: str | None
    form_slug: str | None = Field(..., description="Slug du formulaire IAGORA, s'il y en a un.")
    replay_url: str | None
    flyer_url: str | None
    registration_count: int | None = Field(
        ..., description="`null` quand les inscriptions sont inconnues (reprise du site)."
    )
    excerpt: str | None


class DailyCount(BaseModel):
    day: date
    count: int


class ResourceCreate(BaseModel):
    """Un support : un fichier de la Médiathèque (`file`) ou une adresse (`link`)."""

    type_code: str = Field(..., max_length=30)
    label: str | None = Field(default=None, max_length=200)
    id_media: int | None = None
    external_resource_url: WebUrl | None = None


class ResourceRead(BaseModel):
    id_webinar_resources: int
    type_code: str
    type_label: str
    label: str | None
    url: str = Field(description="Adresse du fichier, ou adresse externe.")
    id_media: int | None
    file_name: str | None
    sort_order: int


class RecordingRead(BaseModel):
    replay_url: str | None
    summary_text: str | None
    fetched_at: datetime
    available_until: datetime | None


class StatisticValueRead(BaseModel):
    type_code: str
    label: str
    nature: str
    is_summable: bool
    value: float


class StatisticRead(BaseModel):
    """Un relevé daté."""

    id_webinar_statistics: int
    collected_at: datetime
    values: list[StatisticValueRead]
    warnings: list[str] = Field(
        default_factory=list, description="Lectures que Zoom a refusées pendant ce relevé."
    )


class WebinarHistoryRead(BaseModel):
    """Une ligne du journal : un changement de statut ou un report."""

    status_code: str
    status_label: str
    new_starts_at: datetime | None
    created_at: datetime
    author_name: str | None = Field(description="Vide : synchronisation ou import.")
    comment: str | None


class WebinarCancel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    comment: str | None = Field(default=None, max_length=2000)
    notice: ChangeNotice | None = Field(
        default=None, description="Exigé si le webinaire a des inscrits et reste à venir."
    )


class WebinarDetailRead(WebinarListItem):
    title_en: str | None
    description: str | None
    description_en: str | None
    timezone: str | None
    link_mode: LinkMode
    meeting_settings: MeetingSettings | None
    zoom_meeting: dict[str, Any] | None = Field(
        ..., description="Dernière fiche lue sur Zoom, sans lien d'animation ni mot de passe."
    )
    zoom_synced_at: datetime | None
    source_url: str | None
    flyer_source_url: str | None
    flyer_error: str | None
    anomalies: list[str]
    date_hint: str | None = Field(..., description="Origine d'une date restant à valider.")
    registration_pages: list[RegistrationPageRead]
    publication_links: list[PublicationLinkRead]
    consented_count: int
    registration_series: list[DailyCount]
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    history: list[WebinarHistoryRead] = Field(default_factory=list)
    resources: list[ResourceRead] = Field(default_factory=list)
    recording: RecordingRead | None = None


class MonthCount(BaseModel):
    month: str = Field(..., description="AAAA-MM.")
    count: int


class AccountStats(BaseModel):
    id_zoom_accounts: int | None
    label: str
    total: int
    scheduled: int
    past: int
    draft: int


class WebinarStatsRead(BaseModel):
    """Chiffres généraux, pour un compte ou cumulés."""

    total: int
    scheduled: int
    past: int
    draft: int
    cancelled: int
    by_type: list[CountItem]
    by_category: list[CountItem]
    by_month: list[MonthCount]
    accounts: list[AccountStats]
    registrations: int
    consented_registrations: int
    with_replay: int
    dates_to_confirm: int
    pending_flyers: int
    next_webinar: WebinarListItem | None


# ---------------------------------------------------------------------------
# Zoom
# ---------------------------------------------------------------------------


class ZoomSyncRequest(BaseModel):
    id_zoom_accounts: int | None = Field(default=None, description="Vide : tous les comptes.")


class ZoomSyncAccountResult(BaseModel):
    id_zoom_accounts: int
    label: str
    ok: bool
    message: str
    found: int = 0
    created: int = 0
    updated: int = 0


class ZoomSyncResult(BaseModel):
    accounts: list[ZoomSyncAccountResult]


class ZoomMeetingImport(BaseModel):
    """Lecture d'une réunion précise, par son numéro."""

    id_zoom_accounts: int
    meeting_id: Annotated[str, AfterValidator(_numero_de_reunion)] = Field(
        ..., max_length=20, description="Numéro, espaces admis."
    )


# ---------------------------------------------------------------------------
# Inscriptions
# ---------------------------------------------------------------------------


class RegistrationCreate(BaseModel):
    """Inscription saisie par l'équipe."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    first_name: PersonName
    last_name: PersonName
    has_newsletter_consent: bool = False


class RegistrationUpdate(BaseModel):
    has_newsletter_consent: bool


class RegistrationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_webinar_registrations: int
    email: str | None
    first_name: str | None
    last_name: str | None
    source: str
    has_newsletter_consent: bool
    registered_at: datetime
    zoom_status: str | None
    zoom_join_url: str | None
    zoom_error: str | None
    anonymized_at: datetime | None


class RegistrantSyncResult(BaseModel):
    found: int
    created: int
    updated: int


class NewsletterAudienceItem(BaseModel):
    email: str
    display_name: str | None


class NewsletterAudienceRead(BaseModel):
    """Destinataires d'une newsletter : les seuls inscrits ayant consenti."""

    id_webinars: int
    title: str
    items: list[NewsletterAudienceItem]
    excluded_unsubscribed: int


class PublicPageRead(BaseModel):
    """Ce que voit un visiteur anonyme du formulaire."""

    title: str
    description: str | None
    starts_at: datetime | None
    is_time_known: bool
    duration_minutes: int | None
    flyer_url: str | None
    is_open: bool


class PublicRegistrationCreate(RegistrationCreate):
    # Champ leurre, invisible dans le formulaire : seul un robot le remplit.
    website: str | None = Field(default=None, max_length=200)
    resubscribe: bool = Field(
        default=False,
        description="Demande un lien de réabonnement, envoyé à l'adresse (D23).",
    )


class PublicRegistrationRead(BaseModel):
    message: str


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------


class ImportReport(BaseModel):
    webinars_created: int
    webinars_updated: int
    webinars_kept: int
    pages_created: int
    pages_updated: int
    dates_to_confirm: int
    pending_flyers: int
    warnings: list[str]


class FlyerError(BaseModel):
    id_webinars: int
    title: str
    message: str


class FlyerBatchResult(BaseModel):
    stored: int
    failed: int
    remaining: int
    errors: list[FlyerError]
