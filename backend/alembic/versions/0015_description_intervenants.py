"""Description d'un intervenant.

Une colonne, `meeting_speakers.description` : la présentation de la personne,
saisie à l'écran. Elle est distincte de `media_references.description`, qui décrit
la photo au modèle d'image et n'existe que pour qui en a une.

Révision : 0015
Révision précédente : 0014
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "meeting_speakers",
        sa.Column(
            "description",
            sa.Text,
            nullable=True,
            comment="Presentation de la personne, saisie a l'ecran. L'import ne l'ecrit pas.",
        ),
    )


def downgrade() -> None:
    op.drop_column("meeting_speakers", "description")
