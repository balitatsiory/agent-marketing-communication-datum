"""Webinaires, lot W4 : relevés statistiques.

- `webinar_statistic_types` : les indicateurs (inscrits, participants, durée moyenne). La
  conception les laisse « à confirmer » : en ajouter est une ligne de plus ;
- `webinar_statistics` : un relevé daté, avec la réponse reçue sans donnée personnelle ;
- `webinar_statistic_values` : les valeurs d'un relevé.

La colonne `id_tools_platforms` de la conception (facultative) n'est pas créée : la table
`tools_platforms` n'est pas encore validée. Zoom est la seule source aujourd'hui.

Révision : 0029
Révision précédente : 0028
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# code, libellé, description, nature, additionnable, ordre
TYPES = (
    ("registrants", "Inscrits sur Zoom", "Inscriptions approuvées.", "count", True, 10),
    ("participants", "Participants", "Personnes distinctes connectées.", "count", True, 20),
    (
        "average_duration_minutes",
        "Durée moyenne de présence",
        "Minutes passées par participant.",
        "duration",
        False,
        30,
    ),
)


def _identifiant(table: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        f"id_{table}",
        sa.Integer,
        sa.Identity(always=False),
        primary_key=True,
        comment="Identifiant.",
    )


def _horodatage(nom: str, commentaire: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        nom,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
        comment=commentaire,
    )


def upgrade() -> None:
    op.create_table(
        "webinar_statistic_types",
        _identifiant("webinar_statistic_types"),
        sa.Column("code", sa.String(40), nullable=False, comment="Code lu par le code Python."),
        sa.Column("label", sa.String(80), nullable=False, comment="Libelle affiche."),
        sa.Column("description", sa.String(255), comment="Ce que mesure l'indicateur."),
        sa.Column("nature", sa.String(20), nullable=False, comment="count | duration."),
        sa.Column("is_summable", sa.Boolean, nullable=False, comment="Peut s'additionner."),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        _horodatage("created_at", "Date de creation (UTC)."),
        _horodatage("updated_at", "Date de derniere modification (UTC)."),
        sa.UniqueConstraint("code", name=op.f("uq_webinar_statistic_types_code")),
        comment="Indicateurs mesurables d'un webinaire.",
    )
    op.execute(
        "CREATE TRIGGER trg_webinar_statistic_types_updated_at BEFORE UPDATE "
        "ON webinar_statistic_types FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    for code, label, description, nature, additionnable, ordre in TYPES:
        op.execute(
            sa.text(
                "INSERT INTO webinar_statistic_types "
                "(code, label, description, nature, is_summable, sort_order) "
                "VALUES (:code, :label, :description, :nature, :additionnable, :ordre)"
            ).bindparams(
                code=code,
                label=label,
                description=description,
                nature=nature,
                additionnable=additionnable,
                ordre=ordre,
            )
        )

    op.create_table(
        "webinar_statistics",
        _identifiant("webinar_statistics"),
        sa.Column("id_webinars", sa.Integer, nullable=False, comment="Webinaire."),
        _horodatage("collected_at", "Date de la collecte (UTC)."),
        sa.Column(
            "raw_response_json",
            postgresql.JSONB,
            nullable=False,
            comment="Reponse recue, sans donnee personnelle.",
        ),
        sa.ForeignKeyConstraint(
            ["id_webinars"], ["webinars.id_webinars"], name=op.f("fk_webinar_statistics_webinar")
        ),
        comment="Releves statistiques d'un webinaire : un par collecte.",
    )
    op.create_index("ix_webinar_statistics_webinaire", "webinar_statistics", ["id_webinars"])

    op.create_table(
        "webinar_statistic_values",
        _identifiant("webinar_statistic_values"),
        sa.Column("id_webinar_statistics", sa.Integer, nullable=False, comment="Releve."),
        sa.Column("id_webinar_statistic_types", sa.Integer, nullable=False, comment="Indicateur."),
        sa.Column("value", sa.Numeric(14, 2), nullable=False, comment="Valeur mesuree."),
        sa.ForeignKeyConstraint(
            ["id_webinar_statistics"],
            ["webinar_statistics.id_webinar_statistics"],
            name=op.f("fk_webinar_statistic_values_releve"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["id_webinar_statistic_types"],
            ["webinar_statistic_types.id_webinar_statistic_types"],
            name=op.f("fk_webinar_statistic_values_type"),
        ),
        sa.UniqueConstraint(
            "id_webinar_statistics",
            "id_webinar_statistic_types",
            name=op.f("uq_webinar_statistic_values_releve_type"),
        ),
        comment="Valeurs d'un releve.",
    )


def downgrade() -> None:
    op.drop_table("webinar_statistic_values")
    op.drop_table("webinar_statistics")
    op.drop_table("webinar_statistic_types")
