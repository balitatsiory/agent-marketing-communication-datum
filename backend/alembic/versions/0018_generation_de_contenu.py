"""Génération de contenu : demandes, essais, textes proposés et visuels.

Neuf tables :
- référentiels : `tones`, `generation_text_angles`, `generation_run_statuses` ;
- `generation_requests` : une session de l'écran « Générer une publication », écrite
  au fil des étapes pour pouvoir être reprise ;
- `generation_request_platforms`, `generation_request_media_references` : réseaux et
  médias de référence d'une demande ;
- `generation_runs` : chaque appel au modèle, avec les prompts tels qu'envoyés, les
  jetons, le coût et l'erreur éventuelle ;
- `generation_proposals` : textes proposés, un par angle et par réseau ;
- `generation_visuals` : visuels générés, importés ou retouchés, toujours adossés à un
  fichier de la Médiathèque.

`set_updated_at()` vient de la migration 0001.

Révision : 0018
Révision précédente : 0017
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tables dont `updated_at` est tenu par déclencheur.
TABLES_HORODATEES = (
    "tones",
    "generation_text_angles",
    "generation_run_statuses",
    "generation_requests",
    "generation_proposals",
    "generation_visuals",
)

TONES = (
    ("professional", "Professionnel", "professionnel, accessible et concret", 10, True),
    ("inspiring", "Inspirant", "inspirant et motivant, qui donne envie d'agir", 20, True),
    ("direct", "Direct", "direct et percutant, avec des phrases courtes", 30, True),
    ("educational", "Pédagogique", "pédagogique : il explique simplement, avec des exemples", 40, True),
    ("playful", "Enjoué", "enjoué et un peu décalé, mais toujours maîtrisé", 50, True),
    ("troll", "Provocateur", "provocateur et ironique", 60, False),
)

ANGLES = (
    (
        "announcement",
        "Annonce",
        "présente l'offre ou l'événement clairement, avec les informations pratiques",
        10,
    ),
    (
        "benefit",
        "Bénéfice",
        "met en avant ce que la personne y gagne concrètement",
        20,
    ),
    (
        "question",
        "Question",
        "ouvre par une question qui interpelle, puis y répond",
        30,
    ),
)

RUN_STATUSES = (
    ("pending", "En attente", 10),
    ("running", "En cours", 20),
    ("done", "Terminé", 30),
    ("failed", "Échec", 40),
    ("cancelled", "Annulé", 50),
)


def upgrade() -> None:
    op.create_table('generation_run_statuses',
    sa.Column('id_generation_run_statuses', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('code', sa.String(length=30), nullable=False, comment='Code technique lu par le code Python. Ne change jamais.'),
    sa.Column('label', sa.String(length=80), nullable=False, comment='Libelle affiche.'),
    sa.Column('sort_order', sa.Integer(), nullable=False, comment="Ordre d'affichage."),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de derniere modification (UTC).'),
    sa.PrimaryKeyConstraint('id_generation_run_statuses', name=op.f('pk_generation_run_statuses')),
    sa.UniqueConstraint('code', name='uq_generation_run_statuses_code'),
    comment="Etats d'un essai de generation : en cours, termine, echec."
    )
    op.create_table('generation_text_angles',
    sa.Column('id_generation_text_angles', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('code', sa.String(length=40), nullable=False, comment='Code technique lu par le code Python. Ne change jamais.'),
    sa.Column('label', sa.String(length=80), nullable=False, comment='Libelle affiche.'),
    sa.Column('prompt_fragment', sa.String(length=300), nullable=False, comment='Consigne inseree dans le prompt pour obtenir cet angle.'),
    sa.Column('is_enabled', sa.Boolean(), server_default=sa.true(), nullable=False, comment="Faux : l'angle n'est plus propose."),
    sa.Column('sort_order', sa.Integer(), nullable=False, comment="Ordre d'affichage."),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de derniere modification (UTC).'),
    sa.PrimaryKeyConstraint('id_generation_text_angles', name=op.f('pk_generation_text_angles')),
    sa.UniqueConstraint('code', name='uq_generation_text_angles_code'),
    comment='Angles proposes pour un texte genere : une proposition par angle et par reseau.'
    )
    op.create_table('tones',
    sa.Column('id_tones', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('code', sa.String(length=40), nullable=False, comment='Code technique lu par le code Python. Ne change jamais.'),
    sa.Column('label', sa.String(length=80), nullable=False, comment='Libelle affiche.'),
    sa.Column('prompt_fragment', sa.String(length=300), nullable=False, comment='Consigne inseree dans le prompt pour obtenir ce ton.'),
    sa.Column('is_enabled', sa.Boolean(), server_default=sa.true(), nullable=False, comment="Faux : le ton n'est plus propose."),
    sa.Column('sort_order', sa.Integer(), nullable=False, comment="Ordre d'affichage."),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de derniere modification (UTC).'),
    sa.PrimaryKeyConstraint('id_tones', name=op.f('pk_tones')),
    sa.UniqueConstraint('code', name='uq_tones_code'),
    comment='Tons proposes pour un texte genere. Un seul ton par generation.'
    )
    op.create_table('generation_requests',
    sa.Column('id_generation_requests', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('id_users_created_by', sa.Integer(), nullable=False, comment='Auteur de la demande.'),
    sa.Column('status', sa.String(length=20), server_default='in_progress', nullable=False, comment='in_progress (a reprendre) | completed (publication creee).'),
    sa.Column('current_step', sa.SmallInteger(), server_default=sa.text('1'), nullable=False, comment='Derniere etape atteinte, de 1 a 5.'),
    sa.Column('format_code', sa.String(length=40), server_default='image', nullable=False, comment='Format de la publication.'),
    sa.Column('id_publication_types', sa.Integer(), nullable=True, comment='Type de publication.'),
    sa.Column('id_tones', sa.Integer(), nullable=True, comment='Ton retenu.'),
    sa.Column('id_languages', sa.Integer(), nullable=True, comment='Langue du contenu.'),
    sa.Column('id_webinars', sa.Integer(), nullable=True, comment="Webinaire annonce, s'il y en a un."),
    sa.Column('subject', sa.String(length=2000), server_default='', nullable=False, comment='Titre ou sujet de la publication.'),
    sa.Column('visual_description', sa.Text(), server_default='', nullable=False, comment="Ce a quoi le visuel doit ressembler. N'entre pas dans le texte."),
    sa.Column('hashtags_min', sa.SmallInteger(), server_default=sa.text('3'), nullable=False, comment='Nombre minimal de hashtags.'),
    sa.Column('hashtags_max', sa.SmallInteger(), server_default=sa.text('6'), nullable=False, comment='Nombre maximal de hashtags.'),
    sa.Column('event_name', sa.String(length=255), nullable=True, comment="Nom de la formation ou de l'evenement annonce."),
    sa.Column('event_starts_at', sa.DateTime(timezone=True), nullable=True, comment="Date et heure de l'evenement."),
    sa.Column('registration_url', sa.String(length=500), nullable=True, comment="Lien d'inscription a faire figurer."),
    sa.Column('target_audience', sa.String(length=255), nullable=True, comment='Public vise.'),
    sa.Column('duration_text', sa.String(length=80), nullable=True, comment="Duree, telle qu'on l'ecrit : 2 jours, 3 heures."),
    sa.Column('schedule_mode', sa.String(length=10), server_default='later', nullable=False, comment="now (des l'approbation) | later (programmee)."),
    sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=True, comment='Date de publication choisie, si programmee.'),
    sa.Column('text_model_id', sa.String(length=180), nullable=True, comment='Modele de texte choisi a la main (identifiant OpenRouter). Vide : celui de la tache.'),
    sa.Column('text_reasoning_effort', sa.String(length=20), nullable=True, comment='Effort de raisonnement choisi pour le texte.'),
    sa.Column('image_model_id', sa.String(length=180), nullable=True, comment="Modele d'image choisi a la main (identifiant OpenRouter). Vide : celui de la tache."),
    sa.Column('image_reasoning_effort', sa.String(length=20), nullable=True, comment="Effort de raisonnement choisi pour l'image."),
    sa.Column('id_publications', sa.Integer(), nullable=True, comment='Publication creee a partir de cette demande.'),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True, comment='Date de creation de la publication.'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de derniere modification (UTC).'),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True, comment="Date d'archivage : la demande sort de l'historique."),
    sa.CheckConstraint("format_code IN ('reel', 'video', 'image', 'carousel', 'story', 'document', 'text')", name=op.f('ck_generation_requests_format_code')),
    sa.CheckConstraint("image_reasoning_effort IS NULL OR image_reasoning_effort IN ('none', 'minimal', 'low', 'medium', 'high', 'xhigh')", name=op.f('ck_generation_requests_image_reasoning_effort')),
    sa.CheckConstraint("schedule_mode IN ('now', 'later')", name=op.f('ck_generation_requests_schedule_mode')),
    sa.CheckConstraint("status IN ('in_progress', 'completed')", name=op.f('ck_generation_requests_status')),
    sa.CheckConstraint("text_reasoning_effort IS NULL OR text_reasoning_effort IN ('none', 'minimal', 'low', 'medium', 'high', 'xhigh')", name=op.f('ck_generation_requests_text_reasoning_effort')),
    sa.CheckConstraint('current_step BETWEEN 1 AND 5', name=op.f('ck_generation_requests_current_step')),
    sa.CheckConstraint('hashtags_min >= 0 AND hashtags_max >= hashtags_min', name=op.f('ck_generation_requests_hashtags')),
    sa.ForeignKeyConstraint(['id_languages'], ['languages.id_languages'], name='fk_generation_requests_language'),
    sa.ForeignKeyConstraint(['id_publication_types'], ['publication_types.id_publication_types'], name='fk_generation_requests_type'),
    sa.ForeignKeyConstraint(['id_publications'], ['publication_workflows.id_publications'], name='fk_generation_requests_publication'),
    sa.ForeignKeyConstraint(['id_tones'], ['tones.id_tones'], name='fk_generation_requests_tone'),
    sa.ForeignKeyConstraint(['id_users_created_by'], ['users.id_users'], name='fk_generation_requests_author'),
    sa.ForeignKeyConstraint(['id_webinars'], ['webinars.id_webinars'], name='fk_generation_requests_webinar', ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id_generation_requests', name=op.f('pk_generation_requests')),
    comment="Session de l'ecran Generer une publication : brief, etape atteinte et publication creee. Elle s'ecrit au fil des etapes, pour pouvoir etre reprise."
    )
    op.create_index('ix_generation_requests_author', 'generation_requests', ['id_users_created_by', 'updated_at'], unique=False)
    op.create_index('ix_generation_requests_status', 'generation_requests', ['status', 'updated_at'], unique=False)
    op.create_table('generation_request_media_references',
    sa.Column('id_generation_request_media_references', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('id_generation_requests', sa.Integer(), nullable=False, comment='Demande.'),
    sa.Column('id_media_references', sa.Integer(), nullable=False, comment='Media de reference.'),
    sa.Column('sort_order', sa.SmallInteger(), nullable=False, comment="Ordre d'affichage."),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.ForeignKeyConstraint(['id_generation_requests'], ['generation_requests.id_generation_requests'], name='fk_gen_req_media_refs_request', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['id_media_references'], ['media_references.id_media_references'], name='fk_gen_req_media_refs_reference'),
    sa.PrimaryKeyConstraint('id_generation_request_media_references', name=op.f('pk_generation_request_media_references')),
    sa.UniqueConstraint('id_generation_requests', 'id_media_references', name='uq_generation_request_media_references'),
    comment="Medias de reference joints a une demande, dans l'ordre choisi."
    )
    op.create_table('generation_request_platforms',
    sa.Column('id_generation_request_platforms', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('id_generation_requests', sa.Integer(), nullable=False, comment='Demande.'),
    sa.Column('id_social_platforms', sa.Integer(), nullable=False, comment='Reseau.'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.ForeignKeyConstraint(['id_generation_requests'], ['generation_requests.id_generation_requests'], name='fk_gen_req_platforms_request', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['id_social_platforms'], ['social_platforms.id_social_platforms'], name='fk_gen_req_platforms_platform'),
    sa.PrimaryKeyConstraint('id_generation_request_platforms', name=op.f('pk_generation_request_platforms')),
    sa.UniqueConstraint('id_generation_requests', 'id_social_platforms', name='uq_generation_request_platforms'),
    comment='Reseaux vises par une demande de generation.'
    )
    op.create_table('generation_runs',
    sa.Column('id_generation_runs', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('id_generation_requests', sa.Integer(), nullable=False, comment='Demande.'),
    sa.Column('id_generation_run_statuses', sa.Integer(), nullable=False, comment="Etat de l'essai."),
    sa.Column('run_kind', sa.String(length=10), nullable=False, comment='text | visual.'),
    sa.Column('run_number', sa.Integer(), nullable=False, comment="Numero de l'essai pour cette demande et ce genre, a partir de 1."),
    sa.Column('id_users_created_by', sa.Integer(), nullable=False, comment="Utilisateur qui a lance l'essai."),
    sa.Column('model_id', sa.String(length=180), nullable=True, comment='Modele appele (identifiant OpenRouter).'),
    sa.Column('reasoning_effort', sa.String(length=20), nullable=True, comment='Effort de raisonnement demande.'),
    sa.Column('id_ai_prompts_system', sa.Integer(), nullable=True, comment='Version du prompt systeme employee.'),
    sa.Column('id_ai_prompts_template', sa.Integer(), nullable=True, comment='Version du gabarit employee.'),
    sa.Column('rendered_system_prompt', sa.Text(), nullable=True, comment="Message systeme tel qu'envoye, variables remplies."),
    sa.Column('rendered_user_prompt', sa.Text(), nullable=True, comment="Message utilisateur tel qu'envoye (le texte, sans les images)."),
    sa.Column('variables_values_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True, comment="Entrees de l'essai : reseaux, angles, medias de reference, consigne de retouche."),
    sa.Column('prompt_tokens', sa.Integer(), nullable=True, comment='Jetons envoyes.'),
    sa.Column('completion_tokens', sa.Integer(), nullable=True, comment='Jetons recus.'),
    sa.Column('total_tokens', sa.Integer(), nullable=True, comment='Jetons au total.'),
    sa.Column('cost_usd', sa.Numeric(precision=12, scale=7), nullable=True, comment='Cout en dollars, tel que rapporte par OpenRouter ou estime.'),
    sa.Column('latency_ms', sa.Integer(), nullable=True, comment="Duree de l'appel en millisecondes."),
    sa.Column('error_message', sa.Text(), nullable=True, comment="Message d'erreur, si l'essai a echoue."),
    sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment="Debut de l'essai (UTC)."),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True, comment="Fin de l'essai (UTC)."),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.CheckConstraint("run_kind IN ('text', 'visual')", name=op.f('ck_generation_runs_run_kind')),
    sa.ForeignKeyConstraint(['id_ai_prompts_system'], ['ai_prompts.id_ai_prompts'], name='fk_generation_runs_system_prompt'),
    sa.ForeignKeyConstraint(['id_ai_prompts_template'], ['ai_prompts.id_ai_prompts'], name='fk_generation_runs_template_prompt'),
    sa.ForeignKeyConstraint(['id_generation_requests'], ['generation_requests.id_generation_requests'], name='fk_generation_runs_request', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['id_generation_run_statuses'], ['generation_run_statuses.id_generation_run_statuses'], name='fk_generation_runs_status'),
    sa.ForeignKeyConstraint(['id_users_created_by'], ['users.id_users'], name='fk_generation_runs_author'),
    sa.PrimaryKeyConstraint('id_generation_runs', name=op.f('pk_generation_runs')),
    sa.UniqueConstraint('id_generation_requests', 'run_kind', 'run_number', name='uq_generation_runs_number'),
    comment="Essai de generation : modele, prompts tels qu'envoyes, jetons, cout, duree et erreur eventuelle. Sert a l'historique et a la facturation."
    )
    op.create_index('ix_generation_runs_request', 'generation_runs', ['id_generation_requests', 'created_at'], unique=False)
    op.create_table('generation_proposals',
    sa.Column('id_generation_proposals', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('id_generation_requests', sa.Integer(), nullable=False, comment='Demande.'),
    sa.Column('id_social_platforms', sa.Integer(), nullable=False, comment='Reseau auquel le texte est destine.'),
    sa.Column('id_generation_runs', sa.Integer(), nullable=True, comment='Essai qui a produit le texte.'),
    sa.Column('id_generation_text_angles', sa.Integer(), nullable=True, comment='Angle du texte.'),
    sa.Column('id_generation_proposals_copied_from', sa.Integer(), nullable=True, comment="Proposition copiee d'un autre reseau, le cas echeant."),
    sa.Column('proposal_batch_number', sa.Integer(), nullable=False, comment='Lot de generation, a partir de 1.'),
    sa.Column('slot_number', sa.SmallInteger(), nullable=False, comment='Rang dans le lot pour ce reseau.'),
    sa.Column('title', sa.String(length=255), nullable=False, comment='Titre court interne.'),
    sa.Column('initial_content', sa.Text(), nullable=False, comment='Texte tel que produit, paragraphes separes par une ligne vide.'),
    sa.Column('edited_content', sa.Text(), nullable=True, comment="Texte corrige par l'utilisateur. Vide : le texte initial est gardé."),
    sa.Column('hashtags_json', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False, comment='Hashtags du texte, apres correction eventuelle.'),
    sa.Column('is_selected', sa.Boolean(), server_default=sa.false(), nullable=False, comment='Vrai : texte retenu pour ce reseau. Un seul par reseau et par demande.'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de derniere modification (UTC).'),
    sa.ForeignKeyConstraint(['id_generation_proposals_copied_from'], ['generation_proposals.id_generation_proposals'], name='fk_generation_proposals_copy'),
    sa.ForeignKeyConstraint(['id_generation_requests'], ['generation_requests.id_generation_requests'], name='fk_generation_proposals_request', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['id_generation_runs'], ['generation_runs.id_generation_runs'], name='fk_generation_proposals_run'),
    sa.ForeignKeyConstraint(['id_generation_text_angles'], ['generation_text_angles.id_generation_text_angles'], name='fk_generation_proposals_angle'),
    sa.ForeignKeyConstraint(['id_social_platforms'], ['social_platforms.id_social_platforms'], name='fk_generation_proposals_platform'),
    sa.PrimaryKeyConstraint('id_generation_proposals', name=op.f('pk_generation_proposals')),
    comment="Textes proposes par reseau. initial_content ne change jamais : une correction s'ecrit dans edited_content."
    )
    op.create_index('ix_generation_proposals_request', 'generation_proposals', ['id_generation_requests', 'id_social_platforms'], unique=False)
    op.create_index('uq_generation_proposals_selected', 'generation_proposals', ['id_generation_requests', 'id_social_platforms'], unique=True, postgresql_where=sa.text('is_selected'))
    op.create_table('generation_visuals',
    sa.Column('id_generation_visuals', sa.Integer(), sa.Identity(always=False), nullable=False, comment='Identifiant.'),
    sa.Column('id_generation_requests', sa.Integer(), nullable=False, comment='Demande.'),
    sa.Column('id_generation_runs', sa.Integer(), nullable=True, comment='Essai qui a produit le visuel. Vide pour un fichier importe.'),
    sa.Column('id_media', sa.Integer(), nullable=False, comment='Fichier du visuel dans la Mediatheque.'),
    sa.Column('id_generation_visuals_parent', sa.Integer(), nullable=True, comment='Visuel retouche pour obtenir celui-ci.'),
    sa.Column('visual_batch_number', sa.Integer(), nullable=False, comment='Lot de generation, a partir de 1.'),
    sa.Column('slot_number', sa.SmallInteger(), nullable=False, comment='Rang dans le lot.'),
    sa.Column('version_number', sa.Integer(), nullable=False, comment='Numero de version pour la demande, a partir de 1 (v1, v2...).'),
    sa.Column('origin', sa.String(length=10), nullable=False, comment='ai | imported.'),
    sa.Column('retouch_prompt', sa.Text(), nullable=True, comment='Consigne de retouche qui a produit ce visuel.'),
    sa.Column('is_selected', sa.Boolean(), server_default=sa.false(), nullable=False, comment='Vrai : visuel retenu pour la publication. Un seul par demande.'),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de creation (UTC).'),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False, comment='Date de derniere modification (UTC).'),
    sa.CheckConstraint("origin IN ('ai', 'imported')", name=op.f('ck_generation_visuals_origin')),
    sa.ForeignKeyConstraint(['id_generation_requests'], ['generation_requests.id_generation_requests'], name='fk_generation_visuals_request', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['id_generation_runs'], ['generation_runs.id_generation_runs'], name='fk_generation_visuals_run'),
    sa.ForeignKeyConstraint(['id_generation_visuals_parent'], ['generation_visuals.id_generation_visuals'], name='fk_generation_visuals_parent'),
    sa.ForeignKeyConstraint(['id_media'], ['media.id_media'], name='fk_generation_visuals_media'),
    sa.PrimaryKeyConstraint('id_generation_visuals', name=op.f('pk_generation_visuals')),
    sa.UniqueConstraint('id_generation_requests', 'version_number', name='uq_generation_visuals_version'),
    comment="Visuels d'une demande : generes, importes ou issus d'une retouche. Le fichier est toujours dans media : sans fichier enregistre, il n'y a pas de visuel."
    )
    op.create_index('uq_generation_visuals_selected', 'generation_visuals', ['id_generation_requests'], unique=True, postgresql_where=sa.text('is_selected'))

    for table in TABLES_HORODATEES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    op.bulk_insert(
        sa.table(
            "tones",
            sa.column("code", sa.String),
            sa.column("label", sa.String),
            sa.column("prompt_fragment", sa.String),
            sa.column("sort_order", sa.Integer),
            sa.column("is_enabled", sa.Boolean),
        ),
        [
            {"code": c, "label": l, "prompt_fragment": f, "sort_order": o, "is_enabled": e}
            for c, l, f, o, e in TONES
        ],
    )
    op.bulk_insert(
        sa.table(
            "generation_text_angles",
            sa.column("code", sa.String),
            sa.column("label", sa.String),
            sa.column("prompt_fragment", sa.String),
            sa.column("sort_order", sa.Integer),
        ),
        [
            {"code": c, "label": l, "prompt_fragment": f, "sort_order": o}
            for c, l, f, o in ANGLES
        ],
    )
    op.bulk_insert(
        sa.table(
            "generation_run_statuses",
            sa.column("code", sa.String),
            sa.column("label", sa.String),
            sa.column("sort_order", sa.Integer),
        ),
        [{"code": c, "label": l, "sort_order": o} for c, l, o in RUN_STATUSES],
    )


def downgrade() -> None:
    for table in reversed(TABLES_HORODATEES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
    op.drop_index('uq_generation_visuals_selected', table_name='generation_visuals', postgresql_where=sa.text('is_selected'))
    op.drop_table('generation_visuals')
    op.drop_index('uq_generation_proposals_selected', table_name='generation_proposals', postgresql_where=sa.text('is_selected'))
    op.drop_index('ix_generation_proposals_request', table_name='generation_proposals')
    op.drop_table('generation_proposals')
    op.drop_index('ix_generation_runs_request', table_name='generation_runs')
    op.drop_table('generation_runs')
    op.drop_table('generation_request_platforms')
    op.drop_table('generation_request_media_references')
    op.drop_index('ix_generation_requests_status', table_name='generation_requests')
    op.drop_index('ix_generation_requests_author', table_name='generation_requests')
    op.drop_table('generation_requests')
    op.drop_table('tones')
    op.drop_table('generation_text_angles')
    op.drop_table('generation_run_statuses')
