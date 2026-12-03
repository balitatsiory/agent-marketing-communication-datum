"""Newsletters, lot N2 : webinaire, programmation et rappels.

- `newsletter_sends` : webinaire (facultatif, D11), version employée, publication (facultative,
  D26), délai de rappel, manuel ou automatique, destinataires pris parmi les inscrits, valeurs
  saisies gardées pour un envoi programmé ;
- `newsletter_reminder_schedules` : les délais de rappel d'un modèle de rappel. Semés à
  1 440 et 60 minutes pour les modèles de rappel existants (D28).

Révision : 0032
Révision précédente : 0031
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COLONNES = (
    "id_webinars",
    "id_mail_template_versions",
    "id_publications",
    "id_newsletter_reminder_schedules",
    "is_manual",
    "is_registration_confirmation",
    "is_webinar_audience",
    "variables_json",
)


def _horodatage(nom: str, commentaire: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        nom,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
        comment=commentaire,
    )


def _drapeau(nom: str, defaut: bool, commentaire: str) -> sa.Column:  # type: ignore[type-arg]
    return sa.Column(
        nom,
        sa.Boolean,
        nullable=False,
        server_default=sa.true() if defaut else sa.false(),
        comment=commentaire,
    )


def upgrade() -> None:
    # La note de la categorie annoncait d'autres delais que ceux retenus (D28).
    op.execute(
        "UPDATE mail_categories SET note = 'La veille et une heure avant la seance.' "
        "WHERE code = 'reminder'"
    )
    op.create_table(
        "newsletter_reminder_schedules",
        sa.Column(
            "id_newsletter_reminder_schedules",
            sa.Integer,
            sa.Identity(always=False),
            primary_key=True,
            comment="Identifiant.",
        ),
        sa.Column("id_mail_templates", sa.Integer, nullable=False, comment="Modele de rappel."),
        sa.Column(
            "minutes_before_send",
            sa.Integer,
            nullable=False,
            comment="Minutes avant le debut de la seance.",
        ),
        _drapeau("is_enabled", True, "Delai actif."),
        _horodatage("created_at", "Date de creation (UTC)."),
        _horodatage("updated_at", "Date de derniere modification (UTC)."),
        sa.ForeignKeyConstraint(
            ["id_mail_templates"],
            ["mail_templates.id_mail_templates"],
            name=op.f("fk_newsletter_reminder_schedules_template"),
        ),
        sa.UniqueConstraint(
            "id_mail_templates",
            "minutes_before_send",
            name=op.f("uq_newsletter_reminder_schedules_delai"),
        ),
        sa.CheckConstraint(
            "minutes_before_send > 0", name=op.f("ck_newsletter_reminder_schedules_delai")
        ),
        comment="Delais de rappel avant la seance, par modele de rappel.",
    )
    op.execute(
        "CREATE TRIGGER trg_newsletter_reminder_schedules_updated_at BEFORE UPDATE "
        "ON newsletter_reminder_schedules FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    op.execute(
        """
        INSERT INTO newsletter_reminder_schedules (id_mail_templates, minutes_before_send)
        SELECT t.id_mail_templates, d.minutes
        FROM mail_templates t
        JOIN mail_categories c ON c.id_mail_categories = t.id_mail_categories
        CROSS JOIN (VALUES (1440), (60)) AS d(minutes)
        WHERE c.code = 'reminder' AND t.deleted_at IS NULL
        """
    )

    op.add_column(
        "newsletter_sends",
        sa.Column(
            "id_webinars", sa.Integer, comment="Webinaire concerne. Vide pour un envoi libre (D11)."
        ),
    )
    op.add_column(
        "newsletter_sends",
        sa.Column(
            "id_mail_template_versions",
            sa.Integer,
            comment="Version employee, prise a l'envoi (figee pour une confirmation).",
        ),
    )
    op.add_column(
        "newsletter_sends",
        sa.Column(
            "id_publications",
            sa.Integer,
            comment="Publication jointe a un compte rendu ou une rediffusion (facultative).",
        ),
    )
    op.add_column(
        "newsletter_sends",
        sa.Column(
            "id_newsletter_reminder_schedules",
            sa.Integer,
            comment="Delai suivi par un rappel automatique.",
        ),
    )
    op.add_column("newsletter_sends", _drapeau("is_manual", True, "Declenche par une personne."))
    op.add_column(
        "newsletter_sends",
        _drapeau(
            "is_registration_confirmation",
            False,
            "Lot ouvert des confirmations d'inscription d'un webinaire.",
        ),
    )
    op.add_column(
        "newsletter_sends",
        _drapeau(
            "is_webinar_audience",
            False,
            "Destinataires pris parmi les inscrits au moment de l'envoi.",
        ),
    )
    op.add_column(
        "newsletter_sends",
        sa.Column(
            "variables_json",
            postgresql.JSONB,
            comment="Valeurs saisies, gardees pour un envoi programme.",
        ),
    )
    op.create_foreign_key(
        op.f("fk_newsletter_sends_webinar"),
        "newsletter_sends",
        "webinars",
        ["id_webinars"],
        ["id_webinars"],
    )
    op.create_foreign_key(
        op.f("fk_newsletter_sends_version"),
        "newsletter_sends",
        "mail_template_versions",
        ["id_mail_template_versions"],
        ["id_mail_template_versions"],
    )
    op.create_foreign_key(
        op.f("fk_newsletter_sends_publication"),
        "newsletter_sends",
        "publications",
        ["id_publications"],
        ["id_publications"],
        ondelete="SET NULL",
    )
    op.create_foreign_key(
        op.f("fk_newsletter_sends_reminder"),
        "newsletter_sends",
        "newsletter_reminder_schedules",
        ["id_newsletter_reminder_schedules"],
        ["id_newsletter_reminder_schedules"],
        ondelete="SET NULL",
    )
    op.create_index("ix_newsletter_sends_webinaire", "newsletter_sends", ["id_webinars"])
    op.create_index(
        "uq_newsletter_sends_confirmation",
        "newsletter_sends",
        ["id_webinars"],
        unique=True,
        postgresql_where=sa.text("is_registration_confirmation"),
    )


def downgrade() -> None:
    op.drop_index("uq_newsletter_sends_confirmation", "newsletter_sends")
    op.drop_index("ix_newsletter_sends_webinaire", "newsletter_sends")
    for nom in ("webinar", "version", "publication", "reminder"):
        op.drop_constraint(
            op.f(f"fk_newsletter_sends_{nom}"), "newsletter_sends", type_="foreignkey"
        )
    for colonne in COLONNES:
        op.drop_column("newsletter_sends", colonne)
    op.drop_table("newsletter_reminder_schedules")
    op.execute(
        "UPDATE mail_categories SET note = 'Programme a J-7, J-1 et H-2 avant la seance.' "
        "WHERE code = 'reminder'"
    )
