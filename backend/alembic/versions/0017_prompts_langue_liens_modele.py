"""Prompts : langue par version, prompt système lié, type de publication, modèle.

Correction IA-5 du plan par modules.

- `languages` et `publication_types` : deux tables de référence nouvelles.
- `ai_prompts` reçoit la langue de la version et, pour les gabarits seulement,
  le prompt système lié, le type de publication et le modèle par défaut.
- La version « en service » devient unique par (nature, tâche, langue) au lieu
  de (nature, tâche).

Les prompts existants sont tous en français : ils reçoivent cette langue.

`set_updated_at()` vient de la migration 0001.

Révision : 0017
Révision précédente : 0016
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LANGUAGES = (
    ("fr", "Français", 10),
    ("en", "Anglais", 20),
)

PUBLICATION_TYPES = (
    ("campaign", "Campagne", 10),
    ("event_promotion", "Promotion d'événement", 20),
    ("webinar_registration", "Inscription webinaire", 30),
    ("training_highlight", "Mise en avant formation", 40),
    ("other", "Autre", 50),
)


def _horodatages() -> tuple[sa.Column, sa.Column]:
    return (
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            comment="Date de derniere modification (UTC).",
        ),
    )


def upgrade() -> None:
    op.create_table(
        "languages",
        sa.Column(
            "id_languages",
            sa.Integer,
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column("code", sa.String(10), nullable=False, comment="Code ISO : fr, en."),
        sa.Column("label", sa.String(80), nullable=False, comment="Libelle affiche."),
        sa.Column(
            "is_enabled",
            sa.Boolean,
            nullable=False,
            server_default=sa.true(),
            comment="Faux : la langue n'est plus proposee.",
        ),
        sa.Column("sort_order", sa.Integer, nullable=False, comment="Ordre d'affichage."),
        *_horodatages(),
        sa.PrimaryKeyConstraint("id_languages", name="pk_languages"),
        sa.UniqueConstraint("code", name="uq_languages_code"),
        comment="Langues proposees pour un contenu. Referentiel commun a plusieurs modules.",
    )

    op.create_table(
        "publication_types",
        sa.Column(
            "id_publication_types",
            sa.Integer,
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(120), nullable=False, comment="Libelle affiche."),
        sa.Column("description", sa.String(300), nullable=True, comment="Aide contextuelle."),
        sa.Column(
            "requires_event_dates",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="Vrai : ce type demande une date et des horaires.",
        ),
        sa.Column(
            "requires_registration_url",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="Vrai : ce type demande un lien d'inscription.",
        ),
        sa.Column(
            "expected_fields_json",
            postgresql.JSONB,
            nullable=True,
            comment="Champs supplementaires attendus pour ce type.",
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean,
            nullable=False,
            server_default=sa.true(),
            comment="Faux : le type n'est plus propose.",
        ),
        sa.Column("sort_order", sa.Integer, nullable=False, comment="Ordre d'affichage."),
        *_horodatages(),
        sa.PrimaryKeyConstraint("id_publication_types", name="pk_publication_types"),
        sa.UniqueConstraint("code", name="uq_publication_types_code"),
        comment="Nature d'une publication a generer.",
    )

    for table in ("languages", "publication_types"):
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    for table, lignes in (
        ("languages", LANGUAGES),
        ("publication_types", PUBLICATION_TYPES),
    ):
        op.bulk_insert(
            sa.table(
                table,
                sa.column("code", sa.String),
                sa.column("label", sa.String),
                sa.column("sort_order", sa.Integer),
            ),
            [{"code": code, "label": label, "sort_order": ordre} for code, label, ordre in lignes],
        )

    # --- ai_prompts -------------------------------------------------------
    op.add_column(
        "ai_prompts",
        sa.Column(
            "id_languages", sa.Integer, nullable=True, comment="Langue du texte de cette version."
        ),
    )
    op.add_column(
        "ai_prompts",
        sa.Column(
            "id_ai_prompts_system",
            sa.Integer,
            nullable=True,
            comment="Gabarit seulement : version de prompt systeme a employer avec lui.",
        ),
    )
    op.add_column(
        "ai_prompts",
        sa.Column(
            "id_publication_types",
            sa.Integer,
            nullable=True,
            comment="Gabarit seulement : type de publication vise.",
        ),
    )
    op.add_column(
        "ai_prompts",
        sa.Column(
            "id_ai_models_default",
            sa.Integer,
            nullable=True,
            comment="Gabarit seulement : modele a employer a la place de celui de la tache.",
        ),
    )

    # Reprise : le déclencheur d'horodatage est suspendu, ajouter une langue ne
    # « modifie » pas un prompt aux yeux de celui qui l'a écrit.
    op.execute("ALTER TABLE ai_prompts DISABLE TRIGGER trg_ai_prompts_updated_at")
    op.execute(
        "UPDATE ai_prompts SET id_languages = "
        "(SELECT id_languages FROM languages WHERE code = 'fr')"
    )
    op.execute("ALTER TABLE ai_prompts ENABLE TRIGGER trg_ai_prompts_updated_at")
    op.alter_column("ai_prompts", "id_languages", existing_type=sa.Integer, nullable=False)

    op.create_foreign_key(
        "fk_ai_prompts_id_languages_languages",
        "ai_prompts",
        "languages",
        ["id_languages"],
        ["id_languages"],
    )
    op.create_foreign_key(
        "fk_ai_prompts_id_ai_prompts_system_ai_prompts",
        "ai_prompts",
        "ai_prompts",
        ["id_ai_prompts_system"],
        ["id_ai_prompts"],
    )
    op.create_foreign_key(
        "fk_ai_prompts_id_publication_types_publication_types",
        "ai_prompts",
        "publication_types",
        ["id_publication_types"],
        ["id_publication_types"],
    )
    op.create_foreign_key(
        "fk_ai_prompts_id_ai_models_default_ai_models",
        "ai_prompts",
        "ai_models",
        ["id_ai_models_default"],
        ["id_ai_models"],
        ondelete="SET NULL",
    )
    op.create_check_constraint(
        "liens_reserves_aux_gabarits",
        "ai_prompts",
        "prompt_kind = 'template' OR (id_ai_prompts_system IS NULL "
        "AND id_publication_types IS NULL AND id_ai_models_default IS NULL)",
    )

    op.drop_index("uq_ai_prompts_defaut_actif", table_name="ai_prompts")
    op.create_index(
        "uq_ai_prompts_defaut_actif",
        "ai_prompts",
        ["prompt_kind", "task_code", "id_languages"],
        unique=True,
        postgresql_where=sa.text("is_default IS TRUE AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    # L'ancien index n'admet qu'une version en service par (nature, tâche) : on
    # garde la française, à défaut la plus récente.
    op.drop_index("uq_ai_prompts_defaut_actif", table_name="ai_prompts")
    op.execute(
        """
        UPDATE ai_prompts SET is_default = FALSE
        WHERE is_default AND deleted_at IS NULL AND id_ai_prompts NOT IN (
            SELECT DISTINCT ON (p.prompt_kind, p.task_code) p.id_ai_prompts
            FROM ai_prompts p
            JOIN languages l ON l.id_languages = p.id_languages
            WHERE p.is_default AND p.deleted_at IS NULL
            ORDER BY p.prompt_kind, p.task_code, (l.code = 'fr') DESC, p.version_number DESC
        )
        """
    )
    op.create_index(
        "uq_ai_prompts_defaut_actif",
        "ai_prompts",
        ["prompt_kind", "task_code"],
        unique=True,
        postgresql_where=sa.text("is_default IS TRUE AND deleted_at IS NULL"),
    )

    op.drop_constraint("liens_reserves_aux_gabarits", "ai_prompts", type_="check")
    for colonne in (
        "id_ai_models_default",
        "id_publication_types",
        "id_ai_prompts_system",
        "id_languages",
    ):
        # La suppression d'une colonne emporte sa clé étrangère.
        op.drop_column("ai_prompts", colonne)

    for table in ("publication_types", "languages"):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table}_updated_at ON {table}")
        op.drop_table(table)
