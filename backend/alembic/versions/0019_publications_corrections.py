"""Publications : droits, lien avec un webinaire, résultat d'envoi par réseau.

- les cinq droits de publication (`read_`, `create_`, `review_`, `publish_` et
  `validate_own_publications`) : aucune migration précédente ne les crée, alors que
  les routes les exigent. Insertion sans effet si le droit existe déjà ;
- `publication_workflows` : deux colonnes (`id_webinars`, `id_webinar_publication_types`)
  pour garder le webinaire lié et le rôle de la publication (promotion, compte rendu,
  rediffusion) ;
- `publication_workflow_deliveries` : une ligne par réseau visé, avec le résultat de
  l'envoi (publiée, en échec, annulée), l'identifiant et l'adresse de la publication sur
  le réseau, l'erreur éventuelle.

`set_updated_at()` vient de la migration 0001.

Révision : 0019
Révision précédente : 0018
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUTS_ENVOI = ("pending", "sending", "published", "failed", "unknown", "cancelled")

DROITS = (
    (
        "read_publications",
        "Consulter les publications",
        "Voir les publications, leur détail et leur historique.",
        800,
    ),
    (
        "create_publications",
        "Rédiger les publications",
        "Écrire, soumettre et corriger ses publications.",
        810,
    ),
    (
        "review_publications",
        "Relire les publications",
        "Relire, approuver ou demander une correction.",
        820,
    ),
    (
        "publish_publications",
        "Programmer et publier",
        "Programmer, reprogrammer, relancer, annuler avant l'envoi et corriger une légende "
        "sur le réseau.",
        830,
    ),
    (
        "validate_own_publications",
        "Valider ses propres publications",
        "Approuver une publication dont on est l'auteur.",
        840,
    ),
)


def upgrade() -> None:
    for code, label, description, ordre in DROITS:
        op.execute(
            sa.text(
                "INSERT INTO permissions (code, label, description, sort_order) "
                "VALUES (:code, :label, :description, :ordre) "
                "ON CONFLICT (code) DO NOTHING"
            ).bindparams(code=code, label=label, description=description, ordre=ordre)
        )

    op.add_column(
        "publication_workflows",
        sa.Column(
            "id_webinars",
            sa.Integer,
            sa.ForeignKey(
                "webinars.id_webinars",
                name="fk_publication_workflows_id_webinars_webinars",
                ondelete="SET NULL",
            ),
            nullable=True,
            comment="Webinaire auquel la publication est liee, le cas echeant.",
        ),
    )
    op.add_column(
        "publication_workflows",
        sa.Column(
            "id_webinar_publication_types",
            sa.Integer,
            sa.ForeignKey(
                "webinar_publication_types.id_webinar_publication_types",
                name="fk_publication_workflows_webinar_type",
            ),
            nullable=True,
            comment="Role de la publication pour le webinaire lie : promotion, compte rendu...",
        ),
    )
    op.create_check_constraint(
        "ck_publication_workflows_webinar_avec_role",
        "publication_workflows",
        "id_webinars IS NULL OR id_webinar_publication_types IS NOT NULL",
    )
    op.create_index(
        "ix_publication_workflows_id_webinars",
        "publication_workflows",
        ["id_webinars"],
    )

    op.create_table(
        "publication_workflow_deliveries",
        sa.Column(
            "id_publication_deliveries",
            sa.Integer,
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant de l'envoi.",
        ),
        sa.Column(
            "id_publications",
            sa.Integer,
            nullable=False,
            comment="Publication envoyee.",
        ),
        sa.Column(
            "platform_code",
            sa.String(40),
            nullable=False,
            comment="Reseau vise (code de social_platforms).",
        ),
        sa.Column(
            "status_code",
            sa.String(20),
            nullable=False,
            server_default="pending",
            comment=(
                "pending (pas encore envoyee), sending (envoi en cours), published, failed, "
                "unknown (resultat inconnu : a verifier sur le reseau) ou cancelled."
            ),
        ),
        sa.Column(
            "id_social_accounts",
            sa.Integer,
            nullable=True,
            comment="Compte utilise pour l'envoi.",
        ),
        sa.Column(
            "external_post_id",
            sa.String(255),
            nullable=True,
            comment="Identifiant de la publication sur le reseau.",
        ),
        sa.Column(
            "permalink",
            sa.Text,
            nullable=True,
            comment="Adresse de la publication sur le reseau.",
        ),
        sa.Column(
            "error_message",
            sa.Text,
            nullable=True,
            comment="Raison du dernier echec, en francais.",
        ),
        sa.Column(
            "attempts",
            sa.SmallInteger,
            nullable=False,
            server_default="0",
            comment="Nombre de tentatives d'envoi.",
        ),
        sa.Column(
            "last_attempt_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Date de la derniere tentative (UTC).",
        ),
        sa.Column(
            "published_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Date de parution sur le reseau (UTC).",
        ),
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
        sa.PrimaryKeyConstraint(
            "id_publication_deliveries", name="pk_publication_workflow_deliveries"
        ),
        sa.ForeignKeyConstraint(
            ["id_publications"],
            ["publication_workflows.id_publications"],
            name="fk_publication_workflow_deliveries_publication",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["id_social_accounts"],
            ["social_accounts.id_social_accounts"],
            name="fk_publication_workflow_deliveries_account",
        ),
        sa.UniqueConstraint(
            "id_publications",
            "platform_code",
            name="uq_publication_workflow_deliveries_publication_platform",
        ),
        sa.CheckConstraint(
            "status_code IN ('" + "', '".join(STATUTS_ENVOI) + "')",
            name="status_code_valide",
        ),
        comment=(
            "Resultat de l'envoi d'une publication sur chaque reseau vise : "
            "une ligne par publication et par reseau."
        ),
    )
    op.execute(
        "CREATE TRIGGER trg_publication_workflow_deliveries_updated_at "
        "BEFORE UPDATE ON publication_workflow_deliveries "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_publication_workflow_deliveries_updated_at "
        "ON publication_workflow_deliveries"
    )
    op.drop_table("publication_workflow_deliveries")
    op.drop_index("ix_publication_workflows_id_webinars", table_name="publication_workflows")
    op.drop_constraint(
        "ck_publication_workflows_webinar_avec_role", "publication_workflows", type_="check"
    )
    op.drop_column("publication_workflows", "id_webinar_publication_types")
    op.drop_column("publication_workflows", "id_webinars")
    # Les droits de publication ne sont pas retirés : ils existaient peut-être avant
    # cette révision, et des utilisateurs les portent.
