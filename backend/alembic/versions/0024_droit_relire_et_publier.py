"""Publications, lot P7 : `review_publications` réunit valider, refuser, publier et corriger.

Décision D18. Qui avait `publish_publications` reçoit `review_publications`, puis le droit de
publier disparaît du référentiel (« un droit se retire par migration : il ne s'archive pas »).
Les attributions actives sont reprises ; les autres lignes de l'ancien droit sont supprimées.

Le retour arrière recrée `publish_publications` et le donne à qui relit : on ne sait plus qui
avait l'un sans l'autre.

Révision : 0024
Révision précédente : 0023
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RELIRE = "review_publications"
PUBLIER = "publish_publications"

NOUVEAU_LIBELLE = "Relire et publier"
NOUVELLE_DESCRIPTION = (
    "Approuver, refuser, demander une correction, programmer, relancer, annuler avant l'envoi, "
    "corriger une légende sur le réseau et importer les publications."
)


def _id(code: str) -> int:
    return int(
        op.get_bind()
        .execute(
            sa.text("SELECT id_permissions FROM permissions WHERE code = :code"), {"code": code}
        )
        .scalar_one()
    )


def upgrade() -> None:
    relire, publier = _id(RELIRE), _id(PUBLIER)
    # Une attribution active du droit de publier devient une attribution de relecture, sauf si
    # la personne relit déjà.
    op.execute(
        sa.text(
            "UPDATE user_permissions AS cible SET id_permissions = :relire "
            "WHERE cible.id_permissions = :publier AND cible.deleted_at IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM user_permissions AS autre "
            "WHERE autre.id_users = cible.id_users AND autre.id_permissions = :relire "
            "AND autre.deleted_at IS NULL)"
        ).bindparams(relire=relire, publier=publier)
    )
    op.execute(
        sa.text("DELETE FROM user_permissions WHERE id_permissions = :publier").bindparams(
            publier=publier
        )
    )
    op.execute(sa.text("DELETE FROM permissions WHERE code = :code").bindparams(code=PUBLIER))
    op.execute(
        sa.text(
            "UPDATE permissions SET label = :label, description = :description, "
            "updated_at = now() WHERE code = :code"
        ).bindparams(label=NOUVEAU_LIBELLE, description=NOUVELLE_DESCRIPTION, code=RELIRE)
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "INSERT INTO permissions (code, label, description, sort_order) "
            "VALUES (:code, 'Programmer et publier', "
            "'Programmer, reprogrammer, relancer, annuler avant l''envoi et corriger une "
            "légende sur le réseau.', 830)"
        ).bindparams(code=PUBLIER)
    )
    op.execute(
        sa.text(
            "INSERT INTO user_permissions (id_users, id_permissions) "
            "SELECT id_users, :publier FROM user_permissions "
            "WHERE id_permissions = :relire AND deleted_at IS NULL"
        ).bindparams(publier=_id(PUBLIER), relire=_id(RELIRE))
    )
    op.execute(
        sa.text(
            "UPDATE permissions SET label = 'Relire les publications', "
            "description = 'Relire, approuver ou demander une correction.', updated_at = now() "
            "WHERE code = :code"
        ).bindparams(code=RELIRE)
    )
