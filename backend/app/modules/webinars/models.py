"""Tables du module Webinaires.

Quatre référentiels (`webinar_statuses`, `webinar_types`, `webinar_categories`,
`webinar_publication_types`), la fiche (`webinars`) et ses rattachements :
catégories, intervenants, pages d'inscription, inscrits, publications liées.

Les contraintes, index et commentaires sont déclarés ici À L'IDENTIQUE des
migrations 0011 et 0014 (intervenants) : `alembic check` échoue sur le moindre
écart. Seuls les déclencheurs `updated_at` vivent uniquement dans la migration.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
    inspect,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.core.database import Base
from app.modules.webinars.constants import (
    LINK_MODES,
    ORIGINS,
    PAGE_KINDS,
    REGISTRATION_MODES,
)


def _liste_sql(valeurs: tuple[str, ...]) -> str:
    return "'" + "', '".join(valeurs) + "'"


def _horodatage(commentaire: str) -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), comment=commentaire)


class WebinarStatus(Base):
    """État d'un webinaire."""

    __tablename__ = "webinar_statuses"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_statuses_code"),
        {"comment": "Etats d'un webinaire : brouillon, a venir, passe, annule."},
    )

    id_webinar_statuses: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant de l'etat."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche dans l'interface.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarType(Base):
    """Type d'événement : réunion Zoom, ou webinaire publié sur le site."""

    __tablename__ = "webinar_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_types_code"),
        {"comment": "Types d'evenement : reunion Zoom, webinaire du site datumacademy.com."},
    )

    id_webinar_types: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant du type."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche dans l'interface.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    supports_video_link: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Ce type porte un lien de visioconference."
    )
    supports_recording: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Ce type porte un enregistrement."
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Propose a la saisie."
    )
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarCategory(Base):
    """Catégorie thématique."""

    __tablename__ = "webinar_categories"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_categories_code"),
        {"comment": "Categories thematiques des webinaires."},
    )

    id_webinar_categories: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant de la categorie."
    )
    code: Mapped[str] = mapped_column(
        String(60), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(120), comment="Libelle affiche dans l'interface.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Proposee a la saisie."
    )
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarPublicationType(Base):
    """Rôle d'une publication par rapport à un webinaire."""

    __tablename__ = "webinar_publication_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_publication_types_code"),
        {"comment": "Roles d'une publication liee : promotion, compte rendu, rediffusion, autre."},
    )

    id_webinar_publication_types: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant du role."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche dans l'interface.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class Webinar(Base):
    """Un webinaire : brouillon, réunion Zoom ou webinaire repris du site."""

    # Non enregistrés : qui change et pourquoi, lus par le journal au prochain flush.
    __allow_unmapped__ = True
    journal_par: int | None = None
    journal_commentaire: str | None = None

    __tablename__ = "webinars"
    __table_args__ = (
        CheckConstraint(f"origin IN ({_liste_sql(ORIGINS)})", name="origin"),
        CheckConstraint(f"link_mode IN ({_liste_sql(LINK_MODES)})", name="link_mode"),
        CheckConstraint(
            f"registration_mode IN ({_liste_sql(REGISTRATION_MODES)})",
            name="registration_mode",
        ),
        CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes > 0", name="duration_minutes"
        ),
        # Uniques archivés compris : une synchronisation ou un import ne doit pas
        # recréer une fiche qu'on a volontairement archivée.
        Index(
            "uq_webinars_external_zoom_meeting_id",
            "external_zoom_meeting_id",
            unique=True,
            postgresql_where=text("external_zoom_meeting_id IS NOT NULL"),
        ),
        Index(
            "uq_webinars_external_site_slug",
            "external_site_slug",
            unique=True,
            postgresql_where=text("external_site_slug IS NOT NULL"),
        ),
        Index("ix_webinars_starts_at", "starts_at"),
        Index("ix_webinars_id_zoom_accounts", "id_zoom_accounts"),
        Index("ix_webinars_id_webinar_statuses", "id_webinar_statuses"),
        {
            "comment": (
                "Webinaires : brouillons, reunions Zoom et webinaires repris du site "
                "datumacademy.com. « Passe » se deduit aussi de la date de fin."
            )
        },
    )

    id_webinars: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant du webinaire."
    )
    id_webinar_statuses: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_statuses.id_webinar_statuses",
            name="fk_webinars_id_webinar_statuses_webinar_statuses",
        ),
        comment="Etat enregistre.",
    )
    id_webinar_types: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_types.id_webinar_types", name="fk_webinars_id_webinar_types_webinar_types"
        ),
        comment="Type d'evenement.",
    )
    id_zoom_accounts: Mapped[int | None] = mapped_column(
        ForeignKey(
            "zoom_accounts.id_zoom_accounts", name="fk_webinars_id_zoom_accounts_zoom_accounts"
        ),
        comment="Compte Zoom porteur. Vide pour un webinaire du site ou un lien manuel.",
    )
    origin: Mapped[str] = mapped_column(
        String(20),
        server_default="manual",
        comment="manual (saisi) | zoom_sync (lu sur Zoom) | site_import (repris du site).",
    )
    title: Mapped[str] = mapped_column(String(255), comment="Titre (francais).")
    title_en: Mapped[str | None] = mapped_column(String(255), comment="Titre anglais.")
    description: Mapped[str | None] = mapped_column(Text, comment="Description (francais).")
    description_en: Mapped[str | None] = mapped_column(Text, comment="Description anglaise.")
    starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Debut (UTC). Vide tant que la date est inconnue."
    )
    is_date_confirmed: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.true(),
        comment="Faux quand la date est deduite d'un import et reste a valider.",
    )
    is_time_known: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux quand seul le jour est connu."
    )
    published_on: Mapped[date | None] = mapped_column(
        Date, comment="Date approximative de publication sur le site, a defaut de date."
    )
    duration_minutes: Mapped[int | None] = mapped_column(Integer, comment="Duree en minutes.")
    timezone: Mapped[str | None] = mapped_column(
        String(64), comment="Fuseau d'affichage transmis a Zoom."
    )
    link_mode: Mapped[str] = mapped_column(
        String(20),
        server_default="zoom_auto",
        comment="zoom_auto (reunion creee sur Zoom) | manual (lien fourni a la main).",
    )
    join_url: Mapped[str | None] = mapped_column(Text, comment="Lien pour rejoindre la seance.")
    external_zoom_meeting_id: Mapped[int | None] = mapped_column(
        BigInteger, comment="Numero de la reunion sur Zoom."
    )
    external_zoom_uuid: Mapped[str | None] = mapped_column(
        String(64), comment="UUID Zoom de la reunion."
    )
    zoom_meeting_type: Mapped[int | None] = mapped_column(
        SmallInteger, comment="Type Zoom : 2 programmee, 3 ou 8 recurrente."
    )
    meeting_settings_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Reglages demandes a la creation de la reunion."
    )
    zoom_snapshot_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Derniere fiche lue sur Zoom, sans lien d'animation ni secret."
    )
    zoom_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Derniere lecture sur Zoom (UTC)."
    )
    registration_mode: Mapped[str] = mapped_column(
        String(20),
        server_default="none",
        comment="none | zoom_page | iagora_form | external.",
    )
    registration_url: Mapped[str | None] = mapped_column(
        Text, comment="Page d'inscription Zoom ou externe. Vide pour un formulaire IAGORA."
    )
    external_site_slug: Mapped[str | None] = mapped_column(
        String(255), comment="Slug de la fiche sur datumacademy.com."
    )
    source_url: Mapped[str | None] = mapped_column(Text, comment="Fiche d'origine sur le site.")
    flyer_storage_key: Mapped[str | None] = mapped_column(
        String(512), comment="Cle du flyer dans le stockage. Jamais d'URL."
    )
    flyer_source_url: Mapped[str | None] = mapped_column(
        Text, comment="Adresse d'origine du flyer, a rapatrier."
    )
    flyer_sha256: Mapped[str | None] = mapped_column(String(64), comment="Empreinte du flyer.")
    flyer_byte_size: Mapped[int | None] = mapped_column(Integer, comment="Taille du flyer.")
    flyer_error: Mapped[str | None] = mapped_column(
        Text, comment="Echec du dernier rapatriement du flyer."
    )
    import_details_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, comment="Anomalies et indices de date releves par l'import."
    )
    id_users_created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_webinars_id_users_created_by_users"),
        comment="Utilisateur qui a cree ou importe la fiche.",
    )
    id_users_changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_webinars_id_users_changed_by_users"),
        comment="Utilisateur de la derniere modification manuelle.",
    )
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Archivage : la fiche disparait des listes."
    )

    # La rediffusion vit dans `webinar_recordings` (W2) ; `replay_url` reste la façon
    # de la lire et de l'écrire.
    recording: Mapped["WebinarRecording | None"] = relationship(
        lazy="selectin", cascade="all, delete-orphan"
    )

    @property
    def replay_url(self) -> str | None:
        return self.recording.replay_url if self.recording else None

    @replay_url.setter
    def replay_url(self, url: str | None) -> None:
        if url:
            if self.recording is None:
                self.recording = WebinarRecording(replay_url=url)
            else:
                self.recording.replay_url = url
        elif self.recording is not None:
            # Un compte rendu conserve l'enregistrement.
            if self.recording.summary_text:
                self.recording.replay_url = None
            else:
                self.recording = None


class WebinarCategoryLink(Base):
    """Rattachement d'un webinaire à une catégorie."""

    __tablename__ = "webinar_category_links"
    __table_args__ = (
        UniqueConstraint(
            "id_webinars",
            "id_webinar_categories",
            name="uq_webinar_category_links_id_webinars",
        ),
        {"comment": "Categories portees par chaque webinaire."},
    )

    id_webinar_category_links: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant du rattachement."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey(
            "webinars.id_webinars",
            name="fk_webinar_category_links_id_webinars_webinars",
            ondelete="CASCADE",
        ),
        comment="Webinaire.",
    )
    id_webinar_categories: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_categories.id_webinar_categories",
            name="fk_webinar_category_links_category",
        ),
        comment="Categorie.",
    )
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarMeetingSpeaker(Base):
    """Intervention d'une personne dans un webinaire."""

    __tablename__ = "webinar_meeting_speakers"
    __table_args__ = (
        UniqueConstraint(
            "id_webinars",
            "id_meeting_speakers",
            name="uq_webinar_meeting_speakers_id_webinars",
        ),
        Index("ix_webinar_meeting_speakers_id_meeting_speakers", "id_meeting_speakers"),
        {"comment": "Intervenants de chaque webinaire."},
    )

    id_webinar_meeting_speakers: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant du rattachement."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey(
            "webinars.id_webinars",
            name="fk_webinar_meeting_speakers_id_webinars_webinars",
            ondelete="CASCADE",
        ),
        comment="Webinaire.",
    )
    id_meeting_speakers: Mapped[int] = mapped_column(
        ForeignKey(
            "meeting_speakers.id_meeting_speakers",
            name="fk_webinar_meeting_speakers_speaker",
            ondelete="CASCADE",
        ),
        comment="Intervenant.",
    )
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")
    topic: Mapped[str | None] = mapped_column(
        String(255), comment="Sujet traite par l'intervenant."
    )


class WebinarRegistrationPage(Base):
    """Une page d'inscription : externe (site Datum) ou formulaire IAGORA."""

    __tablename__ = "webinar_registration_pages"
    __table_args__ = (
        CheckConstraint(f"kind IN ({_liste_sql(PAGE_KINDS)})", name="kind"),
        UniqueConstraint("kind", "slug", name="uq_webinar_registration_pages_kind"),
        Index("ix_webinar_registration_pages_id_webinars", "id_webinars"),
        {
            "comment": (
                "Pages d'inscription : celles du site datumacademy.com et les formulaires "
                "publics servis par IAGORA."
            )
        },
    )

    id_webinar_registration_pages: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant de la page."
    )
    id_webinars: Mapped[int | None] = mapped_column(
        ForeignKey(
            "webinars.id_webinars", name="fk_webinar_registration_pages_id_webinars_webinars"
        ),
        comment="Webinaire rattache. Vide tant que le rattachement n'est pas etabli.",
    )
    id_webinars_candidate: Mapped[int | None] = mapped_column(
        ForeignKey(
            "webinars.id_webinars",
            name="fk_webinar_registration_pages_id_webinars_candidate_webinars",
        ),
        comment="Rattachement propose par ressemblance, a valider.",
    )
    candidate_score: Mapped[Decimal | None] = mapped_column(
        Numeric(4, 3), comment="Ressemblance du rattachement propose, entre 0 et 1."
    )
    kind: Mapped[str] = mapped_column(String(20), comment="external | iagora_form.")
    slug: Mapped[str] = mapped_column(String(255), comment="Slug de la page.")
    url: Mapped[str | None] = mapped_column(
        Text, comment="Adresse d'une page externe. Vide pour un formulaire IAGORA."
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="La page accepte des inscriptions."
    )
    event_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Debut annonce par la page importee."
    )
    event_ends_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Fin annoncee par la page importee."
    )
    note: Mapped[str | None] = mapped_column(Text, comment="Remarque relevee a l'import.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarRegistrationSource(Base):
    """Origine d'une inscription."""

    __tablename__ = "webinar_registration_sources"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_registration_sources_code"),
        {"comment": "Origines d'une inscription a un webinaire."},
    )

    id_webinar_registration_sources: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(String(30), comment="Code lu par le code Python.")
    label: Mapped[str] = mapped_column(String(60), comment="Libelle affiche.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarRegistration(Base):
    """Un inscrit. Données personnelles : on anonymise, on n'archive pas."""

    __tablename__ = "webinar_registrations"
    __table_args__ = (
        Index(
            "uq_webinar_registrations_adresse",
            "id_webinars",
            "email",
            unique=True,
            postgresql_where=text("email IS NOT NULL"),
        ),
        {
            "comment": (
                "Inscrits aux webinaires. Les adresses consenties alimentent les "
                "newsletters. Sur demande d'effacement, nom et adresse sont vides."
            )
        },
    )

    id_webinar_registrations: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant de l'inscription."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey("webinars.id_webinars", name="fk_webinar_registrations_id_webinars_webinars"),
        comment="Webinaire.",
    )
    id_webinar_registration_pages: Mapped[int | None] = mapped_column(
        ForeignKey(
            "webinar_registration_pages.id_webinar_registration_pages",
            name="fk_webinar_registrations_page",
        ),
        comment="Formulaire utilise, le cas echeant.",
    )
    email: Mapped[str | None] = mapped_column(
        String(255), comment="Adresse, en minuscules. Vide apres anonymisation."
    )
    first_name: Mapped[str | None] = mapped_column(String(120), comment="Prenom.")
    last_name: Mapped[str | None] = mapped_column(String(120), comment="Nom de famille.")
    id_webinar_registration_sources: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_registration_sources.id_webinar_registration_sources",
            name="fk_webinar_registrations_source",
        ),
        comment="Origine de l'inscription.",
    )
    origine: Mapped[WebinarRegistrationSource] = relationship(lazy="joined")
    is_present: Mapped[bool | None] = mapped_column(
        Boolean, comment="Presence, renseignee apres la seance."
    )
    unsubscribed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Desabonnement (UTC)."
    )
    id_languages: Mapped[int | None] = mapped_column(
        ForeignKey("languages.id_languages", name="fk_webinar_registrations_language"),
        comment="Langue de l'inscrit, le cas echeant.",
    )

    @property
    def source(self) -> str:
        """Code de l'origine : iagora_form, manual ou zoom_sync."""
        return self.origine.code

    has_newsletter_consent: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Accord pour recevoir les newsletters. Sans lui, aucun envoi.",
    )
    consented_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Date de l'accord (UTC)."
    )
    external_zoom_registrant_id: Mapped[str | None] = mapped_column(
        String(128), comment="Identifiant de l'inscrit sur Zoom."
    )
    zoom_join_url: Mapped[str | None] = mapped_column(
        Text, comment="Lien personnel delivre par Zoom."
    )
    zoom_status: Mapped[str | None] = mapped_column(
        String(20), comment="Etat sur Zoom : approved, pending."
    )
    zoom_error: Mapped[str | None] = mapped_column(
        Text, comment="Echec de l'inscription sur Zoom, a retenter."
    )
    registered_at: Mapped[datetime] = _horodatage("Date de l'inscription (UTC).")
    anonymized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Date d'effacement des donnees personnelles."
    )
    erased_email_fingerprint: Mapped[str | None] = mapped_column(
        String(64),
        comment=(
            "Empreinte a cle de l'adresse effacee : empeche une reprise depuis Zoom "
            "de la recreer, sans la conserver."
        ),
    )
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarPublicationLink(Base):
    """Une publication associée à un webinaire : une publication IAGORA ou une adresse."""

    __tablename__ = "webinar_publication_links"
    __table_args__ = (
        UniqueConstraint("id_webinars", "url", name="uq_webinar_publication_links_id_webinars"),
        CheckConstraint("url IS NOT NULL OR id_publications IS NOT NULL", name="cible"),
        Index(
            "uq_webinar_publication_links_publication",
            "id_webinars",
            "id_publications",
            unique=True,
            postgresql_where=text("id_publications IS NOT NULL"),
        ),
        {
            "comment": (
                "Publications liees a un webinaire, par leur adresse. Une cle vers "
                "publications les remplacera quand ce module sera integre."
            )
        },
    )

    id_webinar_publication_links: Mapped[int] = mapped_column(
        Integer, primary_key=True, comment="Identifiant du lien."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey(
            "webinars.id_webinars",
            name="fk_webinar_publication_links_id_webinars_webinars",
            ondelete="CASCADE",
        ),
        comment="Webinaire.",
    )
    id_webinar_publication_types: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_publication_types.id_webinar_publication_types",
            name="fk_webinar_publication_links_type",
        ),
        comment="Role de la publication.",
    )
    id_social_platforms: Mapped[int | None] = mapped_column(
        ForeignKey(
            "social_platforms.id_social_platforms",
            name="fk_webinar_publication_links_platform",
        ),
        comment="Reseau ou la publication est parue.",
    )
    url: Mapped[str | None] = mapped_column(String(1024), comment="Adresse de la publication.")
    id_publications: Mapped[int | None] = mapped_column(
        ForeignKey(
            "publications.id_publications",
            name="fk_webinar_publication_links_publication",
            ondelete="CASCADE",
        ),
        comment="Publication IAGORA liee. Vide pour une adresse externe.",
    )
    label: Mapped[str | None] = mapped_column(String(200), comment="Intitule libre.")
    id_users_created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_webinar_publication_links_id_users_created_by_users"),
        comment="Utilisateur qui a pose le lien.",
    )
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarHistory(Base):
    """Journal d'un webinaire : un changement de statut ou un report par ligne. En ajout seul."""

    __tablename__ = "history_webinars"
    __table_args__ = (
        Index("ix_history_webinars_webinaire", "id_webinars"),
        {"comment": "Journal des webinaires : statuts et reports. En ajout seul."},
    )

    id_history_webinars: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey("webinars.id_webinars", name="fk_history_webinars_webinar"),
        comment="Webinaire.",
    )
    id_webinar_statuses: Mapped[int] = mapped_column(
        ForeignKey("webinar_statuses.id_webinar_statuses", name="fk_history_webinars_status"),
        comment="Statut du webinaire apres le changement.",
    )
    new_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        comment="Nouvelle date, pour un report. Vide : la date n'a pas change.",
    )
    created_at: Mapped[datetime] = _horodatage("Date du changement (UTC).")
    id_users_changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id_users", name="fk_history_webinars_user"),
        comment="Personne qui a agi. Vide : synchronisation ou import.",
    )
    commentaires_users: Mapped[str | None] = mapped_column(
        Text, comment="Motif saisi, le cas echeant."
    )
    webinaire: Mapped[Webinar] = relationship()


@event.listens_for(Session, "before_flush")
def _journaliser_les_webinaires(session: Session, *_: Any) -> None:
    """Écrit une ligne de journal quand le statut ou la date d'un webinaire change.

    Un seul point de passage pour la saisie, l'annulation, Zoom et l'import. La personne et le
    motif viennent de `journal_par` et `journal_commentaire`, posés par le service sur l'objet.
    """
    nouveaux = [o for o in session.new if isinstance(o, Webinar)]
    modifies = [o for o in session.dirty if isinstance(o, Webinar)]
    for webinaire in [*nouveaux, *modifies]:
        etat = inspect(webinaire)
        statuts = etat.attrs.id_webinar_statuses.history
        statut_change = webinaire in nouveaux or statuts.has_changes()
        date_change = etat.attrs.starts_at.history.has_changes()
        if not (statut_change or date_change):
            continue
        session.add(
            WebinarHistory(
                webinaire=webinaire,
                id_webinar_statuses=webinaire.id_webinar_statuses,
                new_starts_at=webinaire.starts_at if date_change else None,
                id_users_changed_by=webinaire.__dict__.pop("journal_par", None),
                commentaires_users=webinaire.__dict__.pop("journal_commentaire", None),
            )
        )


@event.listens_for(Webinar, "init")
def _sans_enregistrement(target: Webinar, args: Any, kwargs: dict[str, Any]) -> None:
    """Une fiche neuve n'a pas d'enregistrement : le dire évite une relecture après le flush."""
    if "replay_url" not in kwargs:
        kwargs.setdefault("recording", None)


class WebinarResourceType(Base):
    """Nature d'un support : un fichier ou un lien."""

    __tablename__ = "webinar_resource_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_resource_types_code"),
        {"comment": "Natures d'un support de webinaire : fichier ou lien."},
    )

    id_webinar_resource_types: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(String(30), comment="Code lu par le code Python.")
    label: Mapped[str] = mapped_column(String(60), comment="Libelle affiche.")
    is_media_required: Mapped[bool] = mapped_column(Boolean, comment="Fichier exige.")
    is_external_url_required: Mapped[bool] = mapped_column(Boolean, comment="Adresse exigee.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarResource(Base):
    """Un support d'un webinaire : un fichier de la Médiathèque ou une adresse externe."""

    __tablename__ = "webinar_resources"
    __table_args__ = (
        CheckConstraint("(id_media IS NULL) <> (external_resource_url IS NULL)", name="cible"),
        Index("ix_webinar_resources_webinaire", "id_webinars"),
        {"comment": "Supports d'un webinaire : un fichier ou une adresse."},
    )

    id_webinar_resources: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey("webinars.id_webinars", name="fk_webinar_resources_webinar"),
        comment="Webinaire.",
    )
    id_webinar_resource_types: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_resource_types.id_webinar_resource_types", name="fk_webinar_resources_type"
        ),
        comment="Nature du support.",
    )
    id_media: Mapped[int | None] = mapped_column(
        ForeignKey("media.id_media", name="fk_webinar_resources_media", ondelete="CASCADE"),
        comment="Fichier de la Mediatheque.",
    )
    external_resource_url: Mapped[str | None] = mapped_column(
        String(1024), comment="Adresse externe."
    )
    label: Mapped[str | None] = mapped_column(String(200), comment="Libelle affiche.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")


class WebinarRecording(Base):
    """La rediffusion d'un webinaire : au plus une."""

    __tablename__ = "webinar_recordings"
    __table_args__ = (
        UniqueConstraint("id_webinars", name="uq_webinar_recordings_webinaire"),
        {"comment": "Rediffusion d'un webinaire : au plus une par webinaire."},
    )
    # Les valeurs posées par la base reviennent avec l'insertion : pas de relecture tardive.
    __mapper_args__ = {"eager_defaults": True}

    id_webinar_recordings: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey("webinars.id_webinars", name="fk_webinar_recordings_webinar"),
        comment="Webinaire.",
    )
    replay_url: Mapped[str | None] = mapped_column(Text, comment="Adresse de la rediffusion.")
    summary_text: Mapped[str | None] = mapped_column(Text, comment="Compte rendu, le cas echeant.")
    fetched_at: Mapped[datetime] = _horodatage("Date de recuperation (UTC).")
    available_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Disponible jusqu'a (UTC)."
    )


class WebinarStatisticType(Base):
    """Un indicateur mesurable d'un webinaire."""

    __tablename__ = "webinar_statistic_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_webinar_statistic_types_code"),
        {"comment": "Indicateurs mesurables d'un webinaire."},
    )

    id_webinar_statistic_types: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(String(40), comment="Code lu par le code Python.")
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche.")
    description: Mapped[str | None] = mapped_column(
        String(255), comment="Ce que mesure l'indicateur."
    )
    nature: Mapped[str] = mapped_column(String(20), comment="count | duration.")
    is_summable: Mapped[bool] = mapped_column(Boolean, comment="Peut s'additionner.")
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _horodatage("Date de creation (UTC).")
    updated_at: Mapped[datetime] = _horodatage("Date de derniere modification (UTC).")


class WebinarStatistic(Base):
    """Un relevé daté : chaque collecte en ajoute un."""

    __tablename__ = "webinar_statistics"
    __table_args__ = (
        Index("ix_webinar_statistics_webinaire", "id_webinars"),
        {"comment": "Releves statistiques d'un webinaire : un par collecte."},
    )

    id_webinar_statistics: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_webinars: Mapped[int] = mapped_column(
        ForeignKey("webinars.id_webinars", name="fk_webinar_statistics_webinar"),
        comment="Webinaire.",
    )
    collected_at: Mapped[datetime] = _horodatage("Date de la collecte (UTC).")
    raw_response_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, comment="Reponse recue, sans donnee personnelle."
    )


class WebinarStatisticValue(Base):
    """La valeur d'un indicateur dans un relevé."""

    __tablename__ = "webinar_statistic_values"
    __table_args__ = (
        UniqueConstraint(
            "id_webinar_statistics",
            "id_webinar_statistic_types",
            name="uq_webinar_statistic_values_releve_type",
        ),
        {"comment": "Valeurs d'un releve."},
    )

    id_webinar_statistic_values: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_webinar_statistics: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_statistics.id_webinar_statistics",
            name="fk_webinar_statistic_values_releve",
            ondelete="CASCADE",
        ),
        comment="Releve.",
    )
    id_webinar_statistic_types: Mapped[int] = mapped_column(
        ForeignKey(
            "webinar_statistic_types.id_webinar_statistic_types",
            name="fk_webinar_statistic_values_type",
        ),
        comment="Indicateur.",
    )
    value: Mapped[Decimal] = mapped_column(Numeric(14, 2), comment="Valeur mesuree.")
