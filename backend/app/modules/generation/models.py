"""Tables du module Génération de contenu.

Une **demande** (`generation_requests`) est une session de l'écran « Générer une
publication » : son brief, ses réseaux, ses médias de référence, ses essais
(`generation_runs`), les textes proposés (`generation_proposals`) et les visuels
(`generation_visuals`). Tout est écrit au fil des étapes : recharger la page, ou
revenir plus tard par l'historique, ne perd rien.

Quatre tables de référence : `generation_object_types`, `tones`,
`generation_text_angles` et `generation_run_statuses`.

Les contraintes et commentaires sont déclarés ici À L'IDENTIQUE de la migration
0018 : `alembic check` échoue sur le moindre écart. Les noms de clés étrangères
sont donnés à la main : la convention dépasse 63 caractères sur plusieurs tables.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.modules.generation.constants import (
    REQUEST_STATUSES,
    RUN_KINDS,
    SCHEDULE_MODES,
    VISUAL_ORIGINS,
)
from app.modules.referentials import models as _referentiels  # noqa: F401  (table `formats`)

REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh")


def _in(values: tuple[str, ...]) -> str:
    return "', '".join(values)


def _created() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="Date de creation (UTC)."
    )


def _updated() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        comment="Date de derniere modification (UTC).",
    )


# ---------------------------------------------------------------------------
# Référentiels
# ---------------------------------------------------------------------------


class GenerationObjectType(Base):
    """Ce que la génération produit : publication, message, newsletter."""

    __tablename__ = "generation_object_types"
    __table_args__ = (
        UniqueConstraint("code", name="uq_generation_object_types_code"),
        CheckConstraint("default_proposal_count >= 1", name="propositions_positives"),
        {"comment": "Ce que la generation produit : publication, message, newsletter."},
    )

    id_generation_object_types: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche.")
    default_proposal_count: Mapped[int] = mapped_column(
        SmallInteger, comment="Nombre de propositions de texte par reseau."
    )
    allows_media: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Vrai : on peut joindre un visuel a cet objet.",
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux : ce type n'est pas encore propose."
    )
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class Tone(Base):
    """Ton d'un texte généré."""

    __tablename__ = "tones"
    __table_args__ = (
        UniqueConstraint("code", name="uq_tones_code"),
        {"comment": "Tons proposes pour un texte genere. Un seul ton par generation."},
    )

    id_tones: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche.")
    prompt_fragment: Mapped[str] = mapped_column(
        String(300), comment="Consigne inseree dans le prompt pour obtenir ce ton."
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux : le ton n'est plus propose."
    )
    sort_order: Mapped[int] = mapped_column(Integer, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class TextAngle(Base):
    """Angle d'un texte : ce qui varie d'une proposition à l'autre."""

    __tablename__ = "generation_text_angles"
    __table_args__ = (
        UniqueConstraint("code", name="uq_generation_text_angles_code"),
        {
            "comment": (
                "Angles proposes pour un texte genere : une proposition par angle et par reseau."
            )
        },
    )

    id_generation_text_angles: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(40), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche.")
    prompt_fragment: Mapped[str] = mapped_column(
        String(300), comment="Consigne inseree dans le prompt pour obtenir cet angle."
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, server_default=func.true(), comment="Faux : l'angle n'est plus propose."
    )
    sort_order: Mapped[int] = mapped_column(Integer, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class RunStatus(Base):
    """État d'un essai de génération."""

    __tablename__ = "generation_run_statuses"
    __table_args__ = (
        UniqueConstraint("code", name="uq_generation_run_statuses_code"),
        {"comment": "Etats d'un essai de generation : en cours, termine, echec."},
    )

    id_generation_run_statuses: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    code: Mapped[str] = mapped_column(
        String(30), comment="Code technique lu par le code Python. Ne change jamais."
    )
    label: Mapped[str] = mapped_column(String(80), comment="Libelle affiche.")
    sort_order: Mapped[int] = mapped_column(Integer, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


# ---------------------------------------------------------------------------
# Demandes
# ---------------------------------------------------------------------------


class GenerationRequest(Base):
    """Une session de génération : le brief et l'état d'avancement."""

    __tablename__ = "generation_requests"
    __table_args__ = (
        CheckConstraint("status IN ('" + _in(REQUEST_STATUSES) + "')", name="status"),
        CheckConstraint("current_step BETWEEN 1 AND 5", name="current_step"),
        CheckConstraint("schedule_mode IN ('" + _in(SCHEDULE_MODES) + "')", name="schedule_mode"),
        CheckConstraint("hashtags_min >= 0 AND hashtags_max >= hashtags_min", name="hashtags"),
        CheckConstraint(
            "text_reasoning_effort IS NULL OR text_reasoning_effort IN ('"
            + _in(REASONING_EFFORTS)
            + "')",
            name="text_reasoning_effort",
        ),
        CheckConstraint(
            "image_reasoning_effort IS NULL OR image_reasoning_effort IN ('"
            + _in(REASONING_EFFORTS)
            + "')",
            name="image_reasoning_effort",
        ),
        Index("ix_generation_requests_author", "id_users_created_by", "updated_at"),
        Index("ix_generation_requests_status", "status", "updated_at"),
        {
            "comment": (
                "Session de l'ecran Generer une publication : brief, etape atteinte et "
                "publication creee. Elle s'ecrit au fil des etapes, pour pouvoir etre reprise."
            )
        },
    )

    id_generation_requests: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_users_created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id_users", name="fk_generation_requests_author"),
        comment="Auteur de la demande.",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        server_default="in_progress",
        comment="in_progress (a reprendre) | completed (publication creee).",
    )
    current_step: Mapped[int] = mapped_column(
        SmallInteger, server_default=text("1"), comment="Derniere etape atteinte, de 1 a 5."
    )
    id_generation_object_types: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_object_types.id_generation_object_types",
            name="fk_generation_requests_object_type",
        ),
        comment="Ce que la demande produit (une publication, pour l'instant).",
    )
    format_code: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("formats.code", name="fk_generation_requests_format_code_formats"),
        server_default="image",
        comment="Format de la publication.",
    )
    id_publication_types: Mapped[int | None] = mapped_column(
        ForeignKey("publication_types.id_publication_types", name="fk_generation_requests_type"),
        comment="Type de publication.",
    )
    id_tones: Mapped[int | None] = mapped_column(
        ForeignKey("tones.id_tones", name="fk_generation_requests_tone"), comment="Ton retenu."
    )
    id_languages: Mapped[int | None] = mapped_column(
        ForeignKey("languages.id_languages", name="fk_generation_requests_language"),
        comment="Langue du contenu.",
    )
    id_webinars: Mapped[int | None] = mapped_column(
        ForeignKey(
            "webinars.id_webinars", name="fk_generation_requests_webinar", ondelete="SET NULL"
        ),
        comment="Webinaire annonce, s'il y en a un.",
    )
    subject: Mapped[str] = mapped_column(
        String(2000), server_default="", comment="Titre ou sujet de la publication."
    )
    visual_description: Mapped[str] = mapped_column(
        Text,
        server_default="",
        comment="Ce a quoi le visuel doit ressembler. N'entre pas dans le texte.",
    )
    hashtags_min: Mapped[int] = mapped_column(
        SmallInteger, server_default=text("3"), comment="Nombre minimal de hashtags."
    )
    hashtags_max: Mapped[int] = mapped_column(
        SmallInteger, server_default=text("6"), comment="Nombre maximal de hashtags."
    )
    event_name: Mapped[str | None] = mapped_column(
        String(255), comment="Nom de la formation ou de l'evenement annonce."
    )
    event_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Date et heure de l'evenement."
    )
    registration_url: Mapped[str | None] = mapped_column(
        String(500), comment="Lien d'inscription a faire figurer."
    )
    target_audience: Mapped[str | None] = mapped_column(String(255), comment="Public vise.")
    duration_text: Mapped[str | None] = mapped_column(
        String(80), comment="Duree, telle qu'on l'ecrit : 2 jours, 3 heures."
    )
    schedule_mode: Mapped[str] = mapped_column(
        String(10), server_default="later", comment="now (des l'approbation) | later (programmee)."
    )
    scheduled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Date de publication choisie, si programmee."
    )
    text_model_id: Mapped[str | None] = mapped_column(
        String(180),
        comment=(
            "Modele de texte choisi a la main (identifiant OpenRouter). Vide : celui de la tache."
        ),
    )
    text_reasoning_effort: Mapped[str | None] = mapped_column(
        String(20), comment="Effort de raisonnement choisi pour le texte."
    )
    image_model_id: Mapped[str | None] = mapped_column(
        String(180),
        comment=(
            "Modele d'image choisi a la main (identifiant OpenRouter). Vide : celui de la tache."
        ),
    )
    image_reasoning_effort: Mapped[str | None] = mapped_column(
        String(20), comment="Effort de raisonnement choisi pour l'image."
    )
    id_publications: Mapped[int | None] = mapped_column(
        ForeignKey("publications.id_publications", name="fk_generation_requests_publication"),
        comment="Publication creee a partir de cette demande.",
    )
    id_publication_workflows: Mapped[int | None] = mapped_column(
        ForeignKey(
            "publication_workflows.id_publications", name="fk_generation_requests_workflow"
        ),
        comment=(
            "Ancienne publication creee a partir de cette demande (avant le nouveau cycle). "
            "Retiree avec publication_workflows."
        ),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Date de creation de la publication."
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Date d'archivage : la demande sort de l'historique."
    )


class RequestPlatform(Base):
    """Réseau visé par une demande."""

    __tablename__ = "generation_request_platforms"
    __table_args__ = (
        UniqueConstraint(
            "id_generation_requests", "id_social_platforms", name="uq_generation_request_platforms"
        ),
        {"comment": "Reseaux vises par une demande de generation."},
    )

    id_generation_request_platforms: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_generation_requests: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_requests.id_generation_requests",
            name="fk_gen_req_platforms_request",
            ondelete="CASCADE",
        ),
        comment="Demande.",
    )
    id_social_platforms: Mapped[int] = mapped_column(
        ForeignKey("social_platforms.id_social_platforms", name="fk_gen_req_platforms_platform"),
        comment="Reseau.",
    )
    created_at: Mapped[datetime] = _created()


class RequestMediaReference(Base):
    """Média de référence joint à une demande."""

    __tablename__ = "generation_request_media_references"
    __table_args__ = (
        UniqueConstraint(
            "id_generation_requests",
            "id_media_references",
            name="uq_generation_request_media_references",
        ),
        {"comment": "Medias de reference joints a une demande, dans l'ordre choisi."},
    )

    id_generation_request_media_references: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_generation_requests: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_requests.id_generation_requests",
            name="fk_gen_req_media_refs_request",
            ondelete="CASCADE",
        ),
        comment="Demande.",
    )
    id_media_references: Mapped[int] = mapped_column(
        ForeignKey("media_references.id_media_references", name="fk_gen_req_media_refs_reference"),
        comment="Media de reference.",
    )
    sort_order: Mapped[int] = mapped_column(SmallInteger, comment="Ordre d'affichage.")
    created_at: Mapped[datetime] = _created()


# ---------------------------------------------------------------------------
# Essais, textes et visuels
# ---------------------------------------------------------------------------


class GenerationRun(Base):
    """Un appel au modèle : ce qui a été envoyé, ce qu'il a coûté."""

    __tablename__ = "generation_runs"
    __table_args__ = (
        CheckConstraint("run_kind IN ('" + _in(RUN_KINDS) + "')", name="run_kind"),
        UniqueConstraint(
            "id_generation_requests", "run_kind", "run_number", name="uq_generation_runs_number"
        ),
        Index("ix_generation_runs_request", "id_generation_requests", "created_at"),
        {
            "comment": (
                "Essai de generation : modele, prompts tels qu'envoyes, jetons, cout, duree "
                "et erreur eventuelle. Sert a l'historique et a la facturation."
            )
        },
    )

    id_generation_runs: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_generation_requests: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_requests.id_generation_requests",
            name="fk_generation_runs_request",
            ondelete="CASCADE",
        ),
        comment="Demande.",
    )
    id_generation_run_statuses: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_run_statuses.id_generation_run_statuses", name="fk_generation_runs_status"
        ),
        comment="Etat de l'essai.",
    )
    run_kind: Mapped[str] = mapped_column(String(10), comment="text | visual.")
    run_number: Mapped[int] = mapped_column(
        Integer, comment="Numero de l'essai pour cette demande et ce genre, a partir de 1."
    )
    id_users_created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id_users", name="fk_generation_runs_author"),
        comment="Utilisateur qui a lance l'essai.",
    )
    model_id: Mapped[str | None] = mapped_column(
        String(180), comment="Modele appele (identifiant OpenRouter)."
    )
    reasoning_effort: Mapped[str | None] = mapped_column(
        String(20), comment="Effort de raisonnement demande."
    )
    id_ai_prompts_system: Mapped[int | None] = mapped_column(
        ForeignKey("ai_prompts.id_ai_prompts", name="fk_generation_runs_system_prompt"),
        comment="Version du prompt systeme employee.",
    )
    id_ai_prompts_template: Mapped[int | None] = mapped_column(
        ForeignKey("ai_prompts.id_ai_prompts", name="fk_generation_runs_template_prompt"),
        comment="Version du gabarit employee.",
    )
    rendered_system_prompt: Mapped[str | None] = mapped_column(
        Text, comment="Message systeme tel qu'envoye, variables remplies."
    )
    rendered_user_prompt: Mapped[str | None] = mapped_column(
        Text, comment="Message utilisateur tel qu'envoye (le texte, sans les images)."
    )
    variables_values_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        comment="Entrees de l'essai : reseaux, angles, medias de reference, consigne de retouche.",
    )
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, comment="Jetons envoyes.")
    completion_tokens: Mapped[int | None] = mapped_column(Integer, comment="Jetons recus.")
    total_tokens: Mapped[int | None] = mapped_column(Integer, comment="Jetons au total.")
    cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 7), comment="Cout en dollars, tel que rapporte par OpenRouter ou estime."
    )
    latency_ms: Mapped[int | None] = mapped_column(
        Integer, comment="Duree de l'appel en millisecondes."
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, comment="Message d'erreur, si l'essai a echoue."
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), comment="Debut de l'essai (UTC)."
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), comment="Fin de l'essai (UTC)."
    )
    created_at: Mapped[datetime] = _created()


class GenerationProposal(Base):
    """Un texte proposé pour un réseau."""

    __tablename__ = "generation_proposals"
    __table_args__ = (
        Index(
            "uq_generation_proposals_selected",
            "id_generation_requests",
            "id_social_platforms",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
        Index("ix_generation_proposals_request", "id_generation_requests", "id_social_platforms"),
        {
            "comment": (
                "Textes proposes par reseau. initial_content ne change jamais : une correction "
                "s'ecrit dans edited_content."
            )
        },
    )

    id_generation_proposals: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_generation_requests: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_requests.id_generation_requests",
            name="fk_generation_proposals_request",
            ondelete="CASCADE",
        ),
        comment="Demande.",
    )
    id_social_platforms: Mapped[int] = mapped_column(
        ForeignKey("social_platforms.id_social_platforms", name="fk_generation_proposals_platform"),
        comment="Reseau auquel le texte est destine.",
    )
    id_generation_runs: Mapped[int | None] = mapped_column(
        ForeignKey("generation_runs.id_generation_runs", name="fk_generation_proposals_run"),
        comment="Essai qui a produit le texte.",
    )
    id_generation_text_angles: Mapped[int | None] = mapped_column(
        ForeignKey(
            "generation_text_angles.id_generation_text_angles", name="fk_generation_proposals_angle"
        ),
        comment="Angle du texte.",
    )
    id_generation_proposals_copied_from: Mapped[int | None] = mapped_column(
        ForeignKey(
            "generation_proposals.id_generation_proposals", name="fk_generation_proposals_copy"
        ),
        comment="Proposition copiee d'un autre reseau, le cas echeant.",
    )
    proposal_batch_number: Mapped[int] = mapped_column(
        Integer, comment="Lot de generation, a partir de 1."
    )
    slot_number: Mapped[int] = mapped_column(
        SmallInteger, comment="Rang dans le lot pour ce reseau."
    )
    title: Mapped[str] = mapped_column(String(255), comment="Titre court interne.")
    initial_content: Mapped[str] = mapped_column(
        Text, comment="Texte tel que produit, paragraphes separes par une ligne vide."
    )
    edited_content: Mapped[str | None] = mapped_column(
        Text, comment="Texte corrige par l'utilisateur. Vide : le texte initial est gardé."
    )
    hashtags_json: Mapped[list[str]] = mapped_column(
        JSONB,
        server_default=text("'[]'::jsonb"),
        comment="Hashtags du texte, apres correction eventuelle.",
    )
    is_selected: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Vrai : texte retenu pour ce reseau. Un seul par reseau et par demande.",
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class GenerationVisual(Base):
    """Un visuel de la demande, généré ou importé, et l'arbre de ses retouches."""

    __tablename__ = "generation_visuals"
    __table_args__ = (
        CheckConstraint("origin IN ('" + _in(VISUAL_ORIGINS) + "')", name="origin"),
        UniqueConstraint(
            "id_generation_requests", "version_number", name="uq_generation_visuals_version"
        ),
        Index(
            "uq_generation_visuals_selected",
            "id_generation_requests",
            unique=True,
            postgresql_where=text("is_selected"),
        ),
        {
            "comment": (
                "Visuels d'une demande : generes, importes ou issus d'une retouche. Le fichier "
                "est toujours dans media : sans fichier enregistre, il n'y a pas de visuel."
            )
        },
    )

    id_generation_visuals: Mapped[int] = mapped_column(
        Integer, Identity(always=False), primary_key=True, comment="Identifiant."
    )
    id_generation_requests: Mapped[int] = mapped_column(
        ForeignKey(
            "generation_requests.id_generation_requests",
            name="fk_generation_visuals_request",
            ondelete="CASCADE",
        ),
        comment="Demande.",
    )
    id_generation_runs: Mapped[int | None] = mapped_column(
        ForeignKey("generation_runs.id_generation_runs", name="fk_generation_visuals_run"),
        comment="Essai qui a produit le visuel. Vide pour un fichier importe.",
    )
    id_media: Mapped[int] = mapped_column(
        ForeignKey("media.id_media", name="fk_generation_visuals_media"),
        comment="Fichier du visuel dans la Mediatheque.",
    )
    id_generation_visuals_parent: Mapped[int | None] = mapped_column(
        ForeignKey("generation_visuals.id_generation_visuals", name="fk_generation_visuals_parent"),
        comment="Visuel retouche pour obtenir celui-ci.",
    )
    visual_batch_number: Mapped[int] = mapped_column(
        Integer, comment="Lot de generation, a partir de 1."
    )
    slot_number: Mapped[int] = mapped_column(SmallInteger, comment="Rang dans le lot.")
    version_number: Mapped[int] = mapped_column(
        Integer, comment="Numero de version pour la demande, a partir de 1 (v1, v2...)."
    )
    origin: Mapped[str] = mapped_column(String(10), comment="ai | imported.")
    retouch_prompt: Mapped[str | None] = mapped_column(
        Text, comment="Consigne de retouche qui a produit ce visuel."
    )
    is_selected: Mapped[bool] = mapped_column(
        Boolean,
        server_default=func.false(),
        comment="Vrai : visuel retenu pour la publication. Un seul par demande.",
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
