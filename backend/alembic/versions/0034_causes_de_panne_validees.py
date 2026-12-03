"""Causes de panne des comptes sociaux : remise à la conception du 27 octobre.

La 0003 a semé des causes provisoires (`token_revoked`, `account_restricted`) et la 0004 de
`main` n'a corrigé que les états. Une base installée par les migrations débranchait donc un
compte dont l'autorisation est retirée, au lieu de le placer « à reconnecter » et de prévenir
l'équipe. Les bases déjà corrigées à la main portent ces valeurs : la migration ne les change pas.

Une cause provisoire référencée par un compte ou un passage est détachée avant d'être
supprimée ; le message brut du réseau reste sur le compte.

Pas de retour arrière : les valeurs précédentes étaient fausses.

Revision ID: 0034
Revises: 0033
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_VALIDEES = (
    "'token_expired', 'authorization_removed', 'permission_missing', "
    "'publishing_not_authorized', 'rate_limited', 'platform_unavailable', 'unknown'"
)


def upgrade() -> None:
    # Une instruction par appel : asyncpg n'en accepte qu'une à la fois.
    for table, colonne in (
        ("social_accounts", "id_social_account_error_causes_current"),
        ("social_account_syncs", "id_social_account_error_causes"),
    ):
        op.execute(
            f"""
            UPDATE {table} SET {colonne} = NULL
             WHERE {colonne} IN (
                   SELECT id_social_account_error_causes FROM social_account_error_causes
                    WHERE code NOT IN ({_VALIDEES}))
            """
        )
    op.execute(f"DELETE FROM social_account_error_causes WHERE code NOT IN ({_VALIDEES})")
    op.execute(
        """
        INSERT INTO social_account_error_causes
            (code, label, recommended_action, writes_on_account,
             id_social_account_statuses_target, sort_order)
        SELECT v.code, v.label, v.action, v.ecrit,
               (SELECT s.id_social_account_statuses FROM social_account_statuses s
                 WHERE s.code = v.etat_vise),
               v.ordre
          FROM (VALUES
            ('token_expired', 'Jeton expiré',
             'Reconnectez le compte depuis l''écran Réseaux sociaux.',
             true, 'to_reconnect', 10),
            ('authorization_removed', 'Autorisation retirée',
             'La personne qui avait autorisé l''application l''a révoquée : '
             'refaites le raccordement.',
             true, 'to_reconnect', 20),
            ('permission_missing', 'Permission manquante',
             'Refaites le raccordement en acceptant toutes les permissions demandées.',
             true, 'authorization_incomplete', 30),
            ('publishing_not_authorized', 'Publication non autorisée sur la page',
             'Complétez l''autorisation de publication côté Facebook, puis réessayez.',
             true, 'to_reconnect', 40),
            ('rate_limited', 'Quota atteint',
             'Rien à faire : l''envoi sera relancé automatiquement à la fenêtre suivante.',
             false, NULL, 50),
            ('platform_unavailable', 'Réseau indisponible',
             'Panne côté plateforme : réessayez plus tard.',
             false, NULL, 60),
            ('unknown', 'Cause non identifiée',
             'Prévenez l''administrateur : le message d''origine est affiché '
             'dans le détail du compte.',
             true, NULL, 70)
          ) AS v(code, label, action, ecrit, etat_vise, ordre)
        ON CONFLICT (code) DO UPDATE SET
            label = EXCLUDED.label,
            recommended_action = EXCLUDED.recommended_action,
            writes_on_account = EXCLUDED.writes_on_account,
            id_social_account_statuses_target = EXCLUDED.id_social_account_statuses_target,
            sort_order = EXCLUDED.sort_order
        """
    )


def downgrade() -> None:
    """Correction de données : l'état précédent n'est pas rétabli."""
