"""Intervenants des webinaires.

Trois tables :
- `meeting_speaker_statuses` : référentiel de la fiabilité d'une personne ;
- `meeting_speakers` : les personnes, avec leur photo facultative
  (`media_references`, nature « personne ») ;
- `webinar_meeting_speakers` : qui intervient dans quel webinaire.

La photo est portée par `meeting_speakers.id_media_references` et non l'inverse :
`media_references.id_media` est obligatoire, une personne sans photo ne peut donc
pas avoir de référence.

Les personnes elles-mêmes ne sont pas insérées ici : voir
`scripts/import_intervenants.py`.

La révision 0013 appartient à la branche « messagerie unifiée », pas encore
fusionnée. Dès que les deux sont dans `main`, la 0014 doit suivre la 0013
(`down_revision = "0013"`), quel que soit l'ordre des fusions : la base de
développement a déjà reçu la 0013.

`set_updated_at()` vient de la migration 0001.

Révision : 0014
Révision précédente : 0012
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0014"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    ("confirmed", "Confirmé", 10),
    ("to_review", "À valider", 20),
)

# Tables dont `updated_at` est tenu par déclencheur.
TABLES_HORODATEES = (
    "meeting_speaker_statuses",
    "meeting_speakers",
    "webinar_meeting_speakers",
)


def _id(nom: str, commentaire: str) -> sa.Column:
    return sa.Column(
        nom, sa.Integer, sa.Identity(always=False), nullable=False, comment=commentaire
    )


def _horodatages() -> tuple[sa.Column, sa.Column]:
    return (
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
    )


def _liste(nom: str, commentaire: str) -> sa.Column:
    return sa.Column(
        nom,
        postgresql.JSONB,
        nullable=False,
        server_default=sa.text("'[]'::jsonb"),
        comment=commentaire,
    )


def upgrade() -> None:
    op.create_table(
        "meeting_speaker_statuses",
        _id("id_meeting_speaker_statuses", "Identifiant."),
        sa.Column(
            "code",
            sa.String(40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column(
            "label", sa.String(80), nullable=False, comment="Libelle affiche dans l'interface."
        ),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        *_horodatages(),
        sa.PrimaryKeyConstraint("id_meeting_speaker_statuses", name="pk_meeting_speaker_statuses"),
        sa.UniqueConstraint("code", name="uq_meeting_speaker_statuses_code"),
        comment="Fiabilite d'un intervenant : confirme, ou a valider apres un releve automatique.",
    )

    op.create_table(
        "meeting_speakers",
        _id("id_meeting_speakers", "Identifiant de l'intervenant."),
        sa.Column(
            "id_meeting_speaker_statuses", sa.Integer, nullable=False, comment="Fiabilite."
        ),
        sa.Column(
            "code",
            sa.String(120),
            nullable=False,
            comment="Identifiant stable, lisible : un nouvel import retrouve la personne par lui.",
        ),
        sa.Column("full_name", sa.String(160), nullable=False, comment="Nom affiche."),
        sa.Column("honorific", sa.String(20), nullable=True, comment="Civilite : Pr, Dr."),
        _liste("organizations_json", "Organisations citees (liste de textes)."),
        _liste("roles_json", "Fonctions citees (liste de textes)."),
        _liste("name_variants_json", "Autres ecritures du nom relevees (liste de textes)."),
        sa.Column(
            "is_name_partial",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="Vrai quand seul le nom de famille ou le prenom est connu.",
        ),
        sa.Column(
            "id_media_references",
            sa.Integer,
            nullable=True,
            comment="Photo : reference media de nature personne. Vide tant qu'aucune n'est saisie.",
        ),
        sa.Column(
            "import_details_json",
            postgresql.JSONB,
            nullable=True,
            comment="Origine du releve et webinaires deja rattaches par l'import.",
        ),
        *_horodatages(),
        sa.PrimaryKeyConstraint("id_meeting_speakers", name="pk_meeting_speakers"),
        sa.ForeignKeyConstraint(
            ["id_meeting_speaker_statuses"],
            ["meeting_speaker_statuses.id_meeting_speaker_statuses"],
            # Nom court : la convention depasserait les 63 caracteres de PostgreSQL.
            name="fk_meeting_speakers_status",
        ),
        sa.ForeignKeyConstraint(
            ["id_media_references"],
            ["media_references.id_media_references"],
            name="fk_meeting_speakers_id_media_references_media_references",
            # La purge d'un media detruit ses references : la personne reste, sans photo.
            ondelete="SET NULL",
        ),
        sa.UniqueConstraint("code", name="uq_meeting_speakers_code"),
        sa.UniqueConstraint("id_media_references", name="uq_meeting_speakers_id_media_references"),
        comment="Personnes intervenues dans les evenements de Datum Academy.",
    )

    op.create_table(
        "webinar_meeting_speakers",
        _id("id_webinar_meeting_speakers", "Identifiant du rattachement."),
        sa.Column("id_webinars", sa.Integer, nullable=False, comment="Webinaire."),
        sa.Column("id_meeting_speakers", sa.Integer, nullable=False, comment="Intervenant."),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        *_horodatages(),
        sa.PrimaryKeyConstraint("id_webinar_meeting_speakers", name="pk_webinar_meeting_speakers"),
        sa.ForeignKeyConstraint(
            ["id_webinars"],
            ["webinars.id_webinars"],
            name="fk_webinar_meeting_speakers_id_webinars_webinars",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["id_meeting_speakers"],
            ["meeting_speakers.id_meeting_speakers"],
            name="fk_webinar_meeting_speakers_speaker",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "id_webinars",
            "id_meeting_speakers",
            name="uq_webinar_meeting_speakers_id_webinars",
        ),
        comment="Intervenants de chaque webinaire.",
    )
    op.create_index(
        "ix_webinar_meeting_speakers_id_meeting_speakers",
        "webinar_meeting_speakers",
        ["id_meeting_speakers"],
    )

    for table in TABLES_HORODATEES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )

    for code, label, sort_order in STATUSES:
        op.execute(
            sa.text(
                "INSERT INTO meeting_speaker_statuses (code, label, sort_order) "
                "VALUES (:code, :label, :sort_order)"
            ).bindparams(code=code, label=label, sort_order=sort_order)
        )


def downgrade() -> None:
    # Les déclencheurs et l'index partent avec leurs tables. Les photos saisies
    # restent en bibliothèque comme références de nature « personne ».
    op.drop_table("webinar_meeting_speakers")
    op.drop_table("meeting_speakers")
    op.drop_table("meeting_speaker_statuses")
