"""Webinaires, lot W1 : journal, origines d'inscription et compléments des référentiels.

Selon la conception (§ Webinaires), avec les noms `webinar_*` de la base (décision D9) :

- `history_webinars` : une ligne par changement de statut ou report, **en ajout seul**
  (`refuser_reecriture()`, migration 0009) ;
- `webinar_registration_sources` : l'origine d'une inscription remplace la colonne `source`,
  les lignes existantes sont reprises ;
- inscriptions : `is_present`, `unsubscribed_at`, `id_languages` ;
- types : `supports_video_link`, `supports_recording`, `is_enabled` ; catégories : `is_enabled` ;
- intervenant d'un webinaire : `topic` (sujet traité).

Révision : 0026
Révision précédente : 0025
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Nom reel de la contrainte, doublement prefixe par la migration qui l'a creee.
CONTRAINTE_SOURCE = "ck_webinar_registrations_ck_webinar_registrations_source"

ORIGINES = (
    ("iagora_form", "Formulaire", 10),
    ("manual", "Équipe", 20),
    ("zoom_sync", "Zoom", 30),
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
        "history_webinars",
        sa.Column(
            "id_history_webinars",
            sa.Integer,
            sa.Identity(always=False),
            primary_key=True,
            comment="Identifiant.",
        ),
        sa.Column("id_webinars", sa.Integer, nullable=False, comment="Webinaire."),
        sa.Column(
            "id_webinar_statuses",
            sa.Integer,
            nullable=False,
            comment="Statut du webinaire apres le changement.",
        ),
        sa.Column(
            "new_starts_at",
            sa.DateTime(timezone=True),
            comment="Nouvelle date, pour un report. Vide : la date n'a pas change.",
        ),
        _horodatage("created_at", "Date du changement (UTC)."),
        sa.Column(
            "id_users_changed_by",
            sa.Integer,
            comment="Personne qui a agi. Vide : synchronisation ou import.",
        ),
        sa.Column("commentaires_users", sa.Text, comment="Motif saisi, le cas echeant."),
        sa.ForeignKeyConstraint(
            ["id_webinars"], ["webinars.id_webinars"], name=op.f("fk_history_webinars_webinar")
        ),
        sa.ForeignKeyConstraint(
            ["id_webinar_statuses"],
            ["webinar_statuses.id_webinar_statuses"],
            name=op.f("fk_history_webinars_status"),
        ),
        sa.ForeignKeyConstraint(
            ["id_users_changed_by"], ["users.id_users"], name=op.f("fk_history_webinars_user")
        ),
        comment="Journal des webinaires : statuts et reports. En ajout seul.",
    )
    op.create_index("ix_history_webinars_webinaire", "history_webinars", ["id_webinars"])
    op.execute(
        "CREATE TRIGGER trg_history_webinars_ajout_seul BEFORE UPDATE OR DELETE "
        "ON history_webinars FOR EACH ROW EXECUTE FUNCTION refuser_reecriture()"
    )

    op.create_table(
        "webinar_registration_sources",
        sa.Column(
            "id_webinar_registration_sources",
            sa.Integer,
            sa.Identity(always=False),
            primary_key=True,
            comment="Identifiant.",
        ),
        sa.Column("code", sa.String(30), nullable=False, comment="Code lu par le code Python."),
        sa.Column("label", sa.String(60), nullable=False, comment="Libelle affiche."),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        _horodatage("created_at", "Date de creation (UTC)."),
        _horodatage("updated_at", "Date de derniere modification (UTC)."),
        sa.UniqueConstraint("code", name=op.f("uq_webinar_registration_sources_code")),
        comment="Origines d'une inscription a un webinaire.",
    )
    op.execute(
        "CREATE TRIGGER trg_webinar_registration_sources_updated_at BEFORE UPDATE "
        "ON webinar_registration_sources FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    for code, label, ordre in ORIGINES:
        op.execute(
            sa.text(
                "INSERT INTO webinar_registration_sources (code, label, sort_order) "
                "VALUES (:code, :label, :ordre)"
            ).bindparams(code=code, label=label, ordre=ordre)
        )

    op.add_column(
        "webinar_registrations",
        sa.Column(
            "id_webinar_registration_sources", sa.Integer, comment="Origine de l'inscription."
        ),
    )
    op.execute(
        "UPDATE webinar_registrations AS r SET id_webinar_registration_sources = "
        "s.id_webinar_registration_sources FROM webinar_registration_sources AS s "
        "WHERE s.code = r.source"
    )
    op.alter_column("webinar_registrations", "id_webinar_registration_sources", nullable=False)
    op.create_foreign_key(
        op.f("fk_webinar_registrations_source"),
        "webinar_registrations",
        "webinar_registration_sources",
        ["id_webinar_registration_sources"],
        ["id_webinar_registration_sources"],
    )
    op.drop_constraint(
        op.f(CONTRAINTE_SOURCE), "webinar_registrations", type_="check"
    )
    op.drop_column("webinar_registrations", "source")
    op.add_column(
        "webinar_registrations",
        sa.Column("is_present", sa.Boolean, comment="Presence, renseignee apres la seance."),
    )
    op.add_column(
        "webinar_registrations",
        sa.Column(
            "unsubscribed_at", sa.DateTime(timezone=True), comment="Desabonnement (UTC)."
        ),
    )
    op.add_column(
        "webinar_registrations",
        sa.Column("id_languages", sa.Integer, comment="Langue de l'inscrit, le cas echeant."),
    )
    op.create_foreign_key(
        op.f("fk_webinar_registrations_language"),
        "webinar_registrations",
        "languages",
        ["id_languages"],
        ["id_languages"],
    )

    for colonne, commentaire in (
        ("supports_video_link", "Ce type porte un lien de visioconference."),
        ("supports_recording", "Ce type porte un enregistrement."),
        ("is_enabled", "Propose a la saisie."),
    ):
        op.add_column(
            "webinar_types",
            sa.Column(
                colonne,
                sa.Boolean,
                nullable=False,
                server_default=sa.true(),
                comment=commentaire,
            ),
        )
    op.add_column(
        "webinar_categories",
        sa.Column(
            "is_enabled",
            sa.Boolean,
            nullable=False,
            server_default=sa.true(),
            comment="Proposee a la saisie.",
        ),
    )
    op.add_column(
        "webinar_meeting_speakers",
        sa.Column("topic", sa.String(255), comment="Sujet traite par l'intervenant."),
    )


def downgrade() -> None:
    op.drop_column("webinar_meeting_speakers", "topic")
    op.drop_column("webinar_categories", "is_enabled")
    for colonne in ("is_enabled", "supports_recording", "supports_video_link"):
        op.drop_column("webinar_types", colonne)
    op.drop_constraint(
        op.f("fk_webinar_registrations_language"), "webinar_registrations", type_="foreignkey"
    )
    for colonne in ("id_languages", "unsubscribed_at", "is_present"):
        op.drop_column("webinar_registrations", colonne)

    op.add_column(
        "webinar_registrations",
        sa.Column("source", sa.String(20), comment="iagora_form | manual | zoom_sync."),
    )
    op.execute(
        "UPDATE webinar_registrations AS r SET source = s.code "
        "FROM webinar_registration_sources AS s "
        "WHERE s.id_webinar_registration_sources = r.id_webinar_registration_sources"
    )
    op.alter_column("webinar_registrations", "source", nullable=False)
    op.create_check_constraint(
        op.f(CONTRAINTE_SOURCE),
        "webinar_registrations",
        "source IN ('iagora_form', 'manual', 'zoom_sync')",
    )
    op.drop_constraint(
        op.f("fk_webinar_registrations_source"), "webinar_registrations", type_="foreignkey"
    )
    op.drop_column("webinar_registrations", "id_webinar_registration_sources")
    op.drop_table("webinar_registration_sources")
    op.drop_table("history_webinars")
