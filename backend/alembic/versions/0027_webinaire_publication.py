"""Webinaires, lot W3 : un lien vers une publication, avec son rôle.

`webinar_publication_links` (la `meeting_publications` de la conception) reçoit
`id_publications`. Un lien désigne désormais **soit** une publication IAGORA, **soit** une adresse
externe : au moins l'une des deux est exigée, et une publication ne se lie qu'une fois à un
webinaire.

Le retour arrière supprime les liens vers des publications qui n'ont pas d'adresse.

Révision : 0027
Révision précédente : 0026
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "webinar_publication_links"


def upgrade() -> None:
    op.add_column(
        TABLE,
        sa.Column(
            "id_publications",
            sa.Integer,
            comment="Publication IAGORA liee. Vide pour une adresse externe.",
        ),
    )
    op.create_foreign_key(
        op.f("fk_webinar_publication_links_publication"),
        TABLE,
        "publications",
        ["id_publications"],
        ["id_publications"],
        ondelete="CASCADE",
    )
    op.alter_column(TABLE, "url", existing_type=sa.String(1024), nullable=True)
    op.create_check_constraint(
        op.f("ck_webinar_publication_links_cible"),
        TABLE,
        "url IS NOT NULL OR id_publications IS NOT NULL",
    )
    op.create_index(
        "uq_webinar_publication_links_publication",
        TABLE,
        ["id_webinars", "id_publications"],
        unique=True,
        postgresql_where=sa.text("id_publications IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_webinar_publication_links_publication", TABLE)
    op.drop_constraint(op.f("ck_webinar_publication_links_cible"), TABLE, type_="check")
    op.execute(f"DELETE FROM {TABLE} WHERE url IS NULL")
    op.alter_column(TABLE, "url", existing_type=sa.String(1024), nullable=False)
    op.drop_constraint(op.f("fk_webinar_publication_links_publication"), TABLE, type_="foreignkey")
    op.drop_column(TABLE, "id_publications")
