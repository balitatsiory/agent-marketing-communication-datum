"""Newsletters, lot N1 : versions mises en service, texte par langue, journal des envois.

- `mail_template_versions` reçoit `version_number` et `is_in_service` ; **une seule** version en
  service par modèle. Une version ne se modifie pas : seul `is_in_service` peut changer ;
- le texte (objet, pré-entête, corps) passe dans `mail_template_version_texts`, par langue ;
- `mail_templates` ne garde que le nom et la catégorie ;
- statuts d'envoi « en cours » et « annulé » ; journal `history_newsletter_sends` en ajout seul.

Reprise : les versions existantes deviennent le texte français ; pour un modèle publié, la
dernière version est mise en service. Si le contenu d'un modèle différait de sa dernière
version, une version est ajoutée pour ne rien perdre.

Le retour arrière ne garde que le français.

Révision : 0031
Révision précédente : 0030
"""

import json
import re
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Nom reel de la contrainte, doublement prefixe par la migration qui l'a creee.
CONTRAINTE_STATUT = "ck_mail_templates_ck_mail_templates_status"
STATUTS = (("in_progress", "En cours", 50), ("cancelled", "Annule", 60))
FRANCAIS = "(SELECT id_languages FROM languages WHERE code = 'fr')"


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
        "mail_template_version_texts",
        sa.Column(
            "id_mail_template_version_texts",
            sa.Integer,
            sa.Identity(always=False),
            primary_key=True,
            comment="Identifiant.",
        ),
        sa.Column("id_mail_template_versions", sa.Integer, nullable=False, comment="Version."),
        sa.Column("id_languages", sa.Integer, nullable=False, comment="Langue du texte."),
        sa.Column("subject", sa.String(200), nullable=False, comment="Objet du message."),
        sa.Column("preheader", sa.String(255), comment="Pre-entete."),
        sa.Column("body_html", sa.Text, nullable=False, comment="Corps, sans la coquille."),
        sa.ForeignKeyConstraint(
            ["id_mail_template_versions"],
            ["mail_template_versions.id_mail_template_versions"],
            name=op.f("fk_mail_template_version_texts_version"),
        ),
        sa.ForeignKeyConstraint(
            ["id_languages"],
            ["languages.id_languages"],
            name=op.f("fk_mail_template_version_texts_language"),
        ),
        sa.UniqueConstraint(
            "id_mail_template_versions",
            "id_languages",
            name=op.f("uq_mail_template_version_texts_version_langue"),
        ),
        comment="Texte d'une version de modele, par langue. En ajout seul.",
    )

    op.add_column(
        "mail_template_versions",
        sa.Column(
            "version_number", sa.SmallInteger, comment="Numero de la version, a partir de 1."
        ),
    )
    op.add_column(
        "mail_template_versions",
        sa.Column(
            "is_in_service",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="Version envoyee. Une seule par modele.",
        ),
    )

    # Le declencheur d'ajout seul bloquerait la reprise.
    op.execute("DROP TRIGGER trg_mail_template_versions_ajout_seul ON mail_template_versions")

    # Un modele dont le contenu differe de sa derniere version en recoit une de plus.
    op.execute(
        """
        INSERT INTO mail_template_versions
            (id_mail_templates, label, subject, preheader, body_html, change_note,
             id_users_created_by)
        SELECT t.id_mail_templates, 'reprise', t.subject, t.preheader, t.body_html,
               'Contenu repris du modele.', t.id_users_changed_by
        FROM mail_templates t
        LEFT JOIN LATERAL (
            SELECT subject, preheader, body_html FROM mail_template_versions v
            WHERE v.id_mail_templates = t.id_mail_templates
            ORDER BY v.created_at DESC, v.id_mail_template_versions DESC LIMIT 1
        ) d ON true
        WHERE d.subject IS NULL
           OR (d.subject, coalesce(d.preheader, ''), d.body_html)
              IS DISTINCT FROM (t.subject, coalesce(t.preheader, ''), t.body_html)
        """
    )
    op.execute(
        """
        UPDATE mail_template_versions v SET version_number = n.rang
        FROM (
            SELECT id_mail_template_versions,
                   row_number() OVER (
                       PARTITION BY id_mail_templates
                       ORDER BY created_at, id_mail_template_versions
                   ) AS rang
            FROM mail_template_versions
        ) n
        WHERE n.id_mail_template_versions = v.id_mail_template_versions
        """
    )
    op.execute(
        """
        UPDATE mail_template_versions v SET is_in_service = true
        FROM mail_templates t
        WHERE t.id_mail_templates = v.id_mail_templates AND t.status = 'published'
          AND v.version_number = (
              SELECT max(version_number) FROM mail_template_versions x
              WHERE x.id_mail_templates = t.id_mail_templates
          )
        """
    )
    op.execute(
        "INSERT INTO mail_template_version_texts "
        "(id_mail_template_versions, id_languages, subject, preheader, body_html) "
        f"SELECT id_mail_template_versions, {FRANCAIS}, subject, preheader, body_html "
        "FROM mail_template_versions"
    )

    op.drop_constraint(
        "uq_mail_template_versions_id_mail_templates", "mail_template_versions", type_="unique"
    )
    for colonne in ("label", "subject", "preheader", "body_html"):
        op.drop_column("mail_template_versions", colonne)
    op.alter_column("mail_template_versions", "version_number", nullable=False)
    op.create_unique_constraint(
        op.f("uq_mail_template_versions_numero"),
        "mail_template_versions",
        ["id_mail_templates", "version_number"],
    )
    op.create_index(
        "uq_mail_template_versions_en_service",
        "mail_template_versions",
        ["id_mail_templates"],
        unique=True,
        postgresql_where=sa.text("is_in_service"),
    )

    op.execute(
        """
        CREATE FUNCTION refuser_reecriture_version() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'UPDATE'
               AND (to_jsonb(NEW) - 'is_in_service') = (to_jsonb(OLD) - 'is_in_service') THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION
                'La table % est en ajout seul : seul is_in_service change.', TG_TABLE_NAME
                USING ERRCODE = 'check_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER trg_mail_template_versions_ajout_seul "
        "BEFORE UPDATE OR DELETE ON mail_template_versions "
        "FOR EACH ROW EXECUTE FUNCTION refuser_reecriture_version()"
    )
    op.execute(
        "CREATE TRIGGER trg_mail_template_version_texts_ajout_seul "
        "BEFORE UPDATE OR DELETE ON mail_template_version_texts "
        "FOR EACH ROW EXECUTE FUNCTION refuser_reecriture()"
    )

    op.drop_constraint(op.f(CONTRAINTE_STATUT), "mail_templates", type_="check")
    for colonne in (
        "subject",
        "preheader",
        "body_html",
        "variables_json",
        "status",
        "version_label",
    ):
        op.drop_column("mail_templates", colonne)

    for code, libelle, ordre in STATUTS:
        op.execute(
            sa.text(
                "INSERT INTO newsletter_send_statuses (code, label, sort_order) "
                "VALUES (:c, :l, :o) ON CONFLICT (code) DO NOTHING"
            ).bindparams(c=code, l=libelle, o=ordre)
        )

    op.create_table(
        "history_newsletter_sends",
        sa.Column(
            "id_history_newsletter_sends",
            sa.Integer,
            sa.Identity(always=False),
            primary_key=True,
            comment="Identifiant.",
        ),
        sa.Column("id_newsletter_sends", sa.Integer, nullable=False, comment="Envoi."),
        sa.Column(
            "id_newsletter_send_statuses",
            sa.Integer,
            nullable=False,
            comment="Statut obtenu.",
        ),
        _horodatage("created_at", "Date du changement (UTC)."),
        sa.Column("id_users_changed_by", sa.Integer, comment="Auteur. Vide : le serveur."),
        sa.Column("commentaires_users", sa.Text, comment="Motif ou precision."),
        sa.ForeignKeyConstraint(
            ["id_newsletter_sends"],
            ["newsletter_sends.id_newsletter_sends"],
            name=op.f("fk_history_newsletter_sends_send"),
        ),
        sa.ForeignKeyConstraint(
            ["id_newsletter_send_statuses"],
            ["newsletter_send_statuses.id_newsletter_send_statuses"],
            name=op.f("fk_history_newsletter_sends_status"),
        ),
        sa.ForeignKeyConstraint(
            ["id_users_changed_by"],
            ["users.id_users"],
            name=op.f("fk_history_newsletter_sends_user"),
        ),
        comment="Journal des envois : une ligne par changement de statut. En ajout seul.",
    )
    op.create_index(
        "ix_history_newsletter_sends_envoi", "history_newsletter_sends", ["id_newsletter_sends"]
    )
    op.execute(
        "CREATE TRIGGER trg_history_newsletter_sends_ajout_seul "
        "BEFORE UPDATE OR DELETE ON history_newsletter_sends "
        "FOR EACH ROW EXECUTE FUNCTION refuser_reecriture()"
    )


def _reconstituer_les_variables() -> None:
    """`variables_json` : les « {{nom}} » de l'objet puis du corps, sans doublon."""
    motif = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.text("SELECT id_mail_templates, subject, body_html FROM mail_templates")
    ).all()
    for identifiant, objet, corps in lignes:
        noms = list(dict.fromkeys(motif.findall(objet or "") + motif.findall(corps or "")))
        connexion.execute(
            sa.text(
                "UPDATE mail_templates SET variables_json = CAST(:v AS jsonb) "
                "WHERE id_mail_templates = :i"
            ),
            {"v": json.dumps(noms), "i": identifiant},
        )


def downgrade() -> None:
    op.drop_table("history_newsletter_sends")
    codes = ", ".join(f"'{code}'" for code, _, _ in STATUTS)
    statuts = "SELECT id_newsletter_send_statuses FROM newsletter_send_statuses"
    op.execute(
        "UPDATE newsletter_sends SET id_newsletter_send_statuses = "
        f"({statuts} WHERE code = 'failed') "
        f"WHERE id_newsletter_send_statuses IN ({statuts} WHERE code IN ({codes}))"
    )
    op.execute(f"DELETE FROM newsletter_send_statuses WHERE code IN ({codes})")

    op.execute("DROP TRIGGER trg_mail_template_versions_ajout_seul ON mail_template_versions")
    op.add_column("mail_templates", sa.Column("subject", sa.String(200)))
    op.add_column("mail_templates", sa.Column("preheader", sa.String(255)))
    op.add_column("mail_templates", sa.Column("body_html", sa.Text))
    op.add_column("mail_templates", sa.Column("variables_json", postgresql.JSONB))
    op.add_column(
        "mail_templates",
        sa.Column("status", sa.String(20), nullable=False, server_default="draft"),
    )
    op.add_column(
        "mail_templates",
        sa.Column("version_label", sa.String(20), nullable=False, server_default="v1"),
    )
    for colonne, definition in (
        ("label", sa.String(20)),
        ("subject", sa.String(200)),
        ("preheader", sa.String(255)),
        ("body_html", sa.Text),
    ):
        op.add_column("mail_template_versions", sa.Column(colonne, definition))
    op.execute(
        "UPDATE mail_template_versions v SET label = 'v' || v.version_number, "
        "subject = x.subject, preheader = x.preheader, body_html = x.body_html "
        "FROM mail_template_version_texts x "
        "WHERE x.id_mail_template_versions = v.id_mail_template_versions "
        f"AND x.id_languages = {FRANCAIS}"
    )
    op.execute(
        """
        UPDATE mail_templates t SET
            subject = v.subject, preheader = v.preheader, body_html = v.body_html,
            version_label = v.label,
            status = CASE WHEN v.is_in_service THEN 'published' ELSE 'draft' END
        FROM mail_template_versions v
        WHERE v.id_mail_templates = t.id_mail_templates
          AND v.id_mail_template_versions = (
              SELECT x.id_mail_template_versions FROM mail_template_versions x
              WHERE x.id_mail_templates = t.id_mail_templates
              ORDER BY x.is_in_service DESC, x.version_number DESC LIMIT 1
          )
        """
    )
    op.drop_table("mail_template_version_texts")
    _reconstituer_les_variables()
    for colonne in ("subject", "body_html"):
        op.alter_column("mail_templates", colonne, nullable=False)
    for colonne in ("label", "subject", "body_html"):
        op.alter_column("mail_template_versions", colonne, nullable=False)
    op.create_check_constraint(
        op.f(CONTRAINTE_STATUT), "mail_templates", "status IN ('draft', 'published')"
    )
    op.drop_index("uq_mail_template_versions_en_service", "mail_template_versions")
    op.drop_constraint(
        op.f("uq_mail_template_versions_numero"), "mail_template_versions", type_="unique"
    )
    op.create_unique_constraint(
        "uq_mail_template_versions_id_mail_templates",
        "mail_template_versions",
        ["id_mail_templates", "label"],
    )
    op.drop_column("mail_template_versions", "is_in_service")
    op.drop_column("mail_template_versions", "version_number")
    op.execute("DROP FUNCTION refuser_reecriture_version()")
    op.execute(
        "CREATE TRIGGER trg_mail_template_versions_ajout_seul "
        "BEFORE UPDATE OR DELETE ON mail_template_versions "
        "FOR EACH ROW EXECUTE FUNCTION refuser_reecriture()"
    )
