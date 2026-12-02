"""Génération : la demande pointe vers une publication du nouveau cycle (lot P3b).

`generation_requests.id_publications` référençait `publication_workflows`. Il référence
désormais `publications` (les tables cibles du lot P1) : le bouton « Créer la publication »
du générateur crée une publication du nouveau cycle.

Les liens existants ne se perdent pas : ils passent dans `id_publication_workflows`, qui garde
l'ancienne clé étrangère jusqu'au lot P5 (retrait de `publication_workflows`).

Révision : 0022
Révision précédente : 0021
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "generation_requests",
        sa.Column(
            "id_publication_workflows",
            sa.Integer(),
            nullable=True,
            comment=(
                "Ancienne publication creee a partir de cette demande (avant le nouveau cycle). "
                "Retiree avec publication_workflows."
            ),
        ),
    )
    op.create_foreign_key(
        op.f("fk_generation_requests_workflow"),
        "generation_requests",
        "publication_workflows",
        ["id_publication_workflows"],
        ["id_publications"],
    )
    op.execute(
        "UPDATE generation_requests SET id_publication_workflows = id_publications, "
        "id_publications = NULL WHERE id_publications IS NOT NULL"
    )
    op.drop_constraint(
        op.f("fk_generation_requests_publication"), "generation_requests", type_="foreignkey"
    )
    op.create_foreign_key(
        op.f("fk_generation_requests_publication"),
        "generation_requests",
        "publications",
        ["id_publications"],
        ["id_publications"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_generation_requests_publication"), "generation_requests", type_="foreignkey"
    )
    # Une publication du nouveau cycle n'a pas d'équivalent dans l'ancienne table :
    # son lien s'efface.
    op.execute("UPDATE generation_requests SET id_publications = id_publication_workflows")
    op.create_foreign_key(
        op.f("fk_generation_requests_publication"),
        "generation_requests",
        "publication_workflows",
        ["id_publications"],
        ["id_publications"],
    )
    op.drop_constraint(
        op.f("fk_generation_requests_workflow"), "generation_requests", type_="foreignkey"
    )
    op.drop_column("generation_requests", "id_publication_workflows")
