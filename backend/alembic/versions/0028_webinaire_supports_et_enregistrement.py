"""Webinaires, lot W2 : supports et enregistrement.

- `webinar_resource_types` : « file » (un fichier de la Médiathèque) et « link » (une adresse) ;
- `webinar_resources` : les supports d'un webinaire. Un fichier **ou** une adresse, jamais les
  deux, jamais aucun ;
- `webinar_recordings` : au plus un par webinaire. Elle reprend `webinars.replay_url`, qui est
  supprimée.

Un support suit son fichier : la purge définitive d'un média retire le support.

Le retour arrière recopie les adresses de rediffusion, mais perd supports et comptes rendus.

Révision : 0028
Révision précédente : 0027
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TYPES = (
    ("file", "Fichier", True, False),
    ("link", "Lien", False, True),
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
        "webinar_resource_types",
        _identifiant("webinar_resource_types"),
        sa.Column("code", sa.String(30), nullable=False, comment="Code lu par le code Python."),
        sa.Column("label", sa.String(60), nullable=False, comment="Libelle affiche."),
        sa.Column("is_media_required", sa.Boolean, nullable=False, comment="Fichier exige."),
        sa.Column(
            "is_external_url_required", sa.Boolean, nullable=False, comment="Adresse exigee."
        ),
        _horodatage("created_at", "Date de creation (UTC)."),
        _horodatage("updated_at", "Date de derniere modification (UTC)."),
        sa.UniqueConstraint("code", name=op.f("uq_webinar_resource_types_code")),
        comment="Natures d'un support de webinaire : fichier ou lien.",
    )
    op.execute(
        "CREATE TRIGGER trg_webinar_resource_types_updated_at BEFORE UPDATE "
        "ON webinar_resource_types FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )
    for code, label, fichier, adresse in TYPES:
        op.execute(
            sa.text(
                "INSERT INTO webinar_resource_types "
                "(code, label, is_media_required, is_external_url_required) "
                "VALUES (:code, :label, :fichier, :adresse)"
            ).bindparams(code=code, label=label, fichier=fichier, adresse=adresse)
        )

    op.create_table(
        "webinar_resources",
        _identifiant("webinar_resources"),
        sa.Column("id_webinars", sa.Integer, nullable=False, comment="Webinaire."),
        sa.Column(
            "id_webinar_resource_types", sa.Integer, nullable=False, comment="Nature du support."
        ),
        sa.Column("id_media", sa.Integer, comment="Fichier de la Mediatheque."),
        sa.Column("external_resource_url", sa.String(1024), comment="Adresse externe."),
        sa.Column("label", sa.String(200), comment="Libelle affiche."),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        sa.ForeignKeyConstraint(
            ["id_webinars"], ["webinars.id_webinars"], name=op.f("fk_webinar_resources_webinar")
        ),
        sa.ForeignKeyConstraint(
            ["id_webinar_resource_types"],
            ["webinar_resource_types.id_webinar_resource_types"],
            name=op.f("fk_webinar_resources_type"),
        ),
        sa.ForeignKeyConstraint(
            ["id_media"],
            ["media.id_media"],
            name=op.f("fk_webinar_resources_media"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "(id_media IS NULL) <> (external_resource_url IS NULL)",
            name=op.f("ck_webinar_resources_cible"),
        ),
        comment="Supports d'un webinaire : un fichier ou une adresse.",
    )
    op.create_index("ix_webinar_resources_webinaire", "webinar_resources", ["id_webinars"])

    op.create_table(
        "webinar_recordings",
        _identifiant("webinar_recordings"),
        sa.Column("id_webinars", sa.Integer, nullable=False, comment="Webinaire."),
        sa.Column("replay_url", sa.Text, comment="Adresse de la rediffusion."),
        sa.Column("summary_text", sa.Text, comment="Compte rendu, le cas echeant."),
        _horodatage("fetched_at", "Date de recuperation (UTC)."),
        sa.Column(
            "available_until", sa.DateTime(timezone=True), comment="Disponible jusqu'a (UTC)."
        ),
        sa.ForeignKeyConstraint(
            ["id_webinars"], ["webinars.id_webinars"], name=op.f("fk_webinar_recordings_webinar")
        ),
        sa.UniqueConstraint("id_webinars", name=op.f("uq_webinar_recordings_webinaire")),
        comment="Rediffusion d'un webinaire : au plus une par webinaire.",
    )
    op.execute(
        "INSERT INTO webinar_recordings (id_webinars, replay_url, fetched_at) "
        "SELECT id_webinars, replay_url, updated_at FROM webinars WHERE replay_url IS NOT NULL"
    )
    op.drop_column("webinars", "replay_url")


def downgrade() -> None:
    op.add_column("webinars", sa.Column("replay_url", sa.Text, comment="Rediffusion."))
    op.execute(
        "UPDATE webinars AS w SET replay_url = r.replay_url FROM webinar_recordings AS r "
        "WHERE r.id_webinars = w.id_webinars"
    )
    op.drop_table("webinar_recordings")
    op.drop_table("webinar_resources")
    op.drop_table("webinar_resource_types")
