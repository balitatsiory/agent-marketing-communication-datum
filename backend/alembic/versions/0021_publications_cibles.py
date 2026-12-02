"""Publications, lot P1 : les neuf tables cibles.

Selon la conception (« Module Publications ») et le plan par modules (§4.2) :

- référentiels : `publication_statuses`, `delivery_statuses`, `publication_event_types` et
  `delivery_event_types`, avec leurs valeurs de départ ;
- contenu et état : `publications` (le contenu commun à tous les comptes visés, avec un titre),
  `publication_targets` (un compte visé : légende, date de départ, statut) et `publication_media`
  (les médias, dans l'ordre du carrousel) ;
- journaux : `history_publications` et `history_publication_targets`, **en ajout seul**.
  `refuser_reecriture()` (migration 0009) refuse toute modification ou suppression, y compris
  celle du propriétaire de la base : un droit retiré ne tient pas face à lui, un déclencheur oui.

Écarts avec la conception (décisions D13 et D14, validées le 02/12) :

- `publications.id_users_created_by` : l'auteur, que la conception ne donne que par la
  première ligne du journal. Une colonne évite de joindre le journal à chaque contrôle de droit ;
- `publication_targets.current_scheduled_at_denormalized` est facultative. Le plan la voulait
  obligatoire (« la date est exigée à la soumission »), mais un brouillon n'a pas toujours de
  date, et l'obliger ferait inventer une date aux brouillons. Le service du lot P2 l'exige à la
  soumission.

Ces tables vivent à côté de `publication_workflows` (publications actuelles) jusqu'au lot P5, qui
retire l'ancienne. Le service du lot P2 les lit et les écrit.

`set_updated_at()` vient de la migration 0001.

Révision : 0021
Révision précédente : 0020
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tables dont la ligne change : `updated_at` et son déclencheur.
TABLES_HORODATEES = (
    "publication_statuses",
    "delivery_statuses",
    "publication_event_types",
    "delivery_event_types",
    "publications",
    "publication_targets",
)

# Journaux en ajout seul.
TABLES_JOURNAL = ("history_publications", "history_publication_targets")

# code, libellé, ordre
STATUTS_PUBLICATION = (
    ("draft", "Brouillon", 10),
    ("pending_review", "En attente de validation", 20),
    ("needs_correction", "À corriger", 30),
    ("approved", "Validée", 40),
    ("scheduled", "Programmée", 50),
    ("publishing", "En cours d'envoi", 60),
    ("published", "Publiée", 70),
    ("partially_published", "Partiellement publiée", 80),
    ("failed", "Échec d'envoi", 90),
    ("removed", "Retirée", 100),
    ("cancelled", "Annulée", 110),
)
STATUTS_CIBLE = (
    ("awaiting_scheduling", "En attente de programmation", 10),
    ("scheduled", "Programmée", 20),
    ("publishing", "En cours d'envoi", 30),
    ("published", "Publiée", 40),
    ("failed", "Échec d'envoi", 50),
    ("removed", "Retirée", 60),
    ("cancelled", "Annulée", 70),
)
EVENEMENTS_PUBLICATION = (
    ("created", "Création"),
    ("created_submitted", "Création et soumission"),
    ("submitted", "Nouvelle soumission"),
    ("comment", "Commentaire"),
    ("correction_requested", "Correction demandée"),
    ("approved", "Approbation"),
    ("content_modified", "Contenu modifié après approbation"),
    ("scheduled", "Programmation"),
    ("sent", "Envoi commencé"),
    ("published", "Publication complète"),
    ("partially_published", "Publication partielle"),
    ("failed", "Échec"),
    ("retried", "Relance"),
    ("removed", "Retrait"),
    ("cancelled", "Annulation"),
)
EVENEMENTS_CIBLE = (
    ("created", "Création"),
    ("scheduled", "Programmation"),
    ("rescheduled", "Reprogrammation"),
    ("unscheduled", "Retrait de la programmation"),
    ("sent", "Envoi commencé"),
    ("published", "Publication"),
    ("failed", "Échec"),
    ("retried", "Relance"),
    ("description_edited", "Légende modifiée"),
    ("description_edited_on_platform", "Légende corrigée sur le réseau"),
    ("removed", "Retrait"),
    ("cancelled", "Annulation"),
)


def _amorcer(table: str, colonnes: tuple[str, ...], lignes: tuple[tuple[object, ...], ...]) -> None:
    """Insère des lignes de référence, dans l'ordre des colonnes données."""
    op.bulk_insert(
        sa.table(table, *(sa.column(c) for c in colonnes)),
        [dict(zip(colonnes, ligne, strict=True)) for ligne in lignes],
    )


def upgrade() -> None:
    op.create_table(
        "delivery_event_types",
        sa.Column(
            "id_delivery_event_types",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(length=40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(length=120), nullable=False, comment="Libelle affiche."),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de derniere modification (UTC).",
        ),
        sa.PrimaryKeyConstraint("id_delivery_event_types", name=op.f("pk_delivery_event_types")),
        sa.UniqueConstraint("code", name="uq_delivery_event_types_code"),
        comment="Vocabulaire du journal d'une cible.",
    )
    op.create_table(
        "delivery_statuses",
        sa.Column(
            "id_delivery_statuses",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(length=40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(length=120), nullable=False, comment="Libelle affiche."),
        sa.Column("sort_order", sa.SmallInteger(), nullable=False, comment="Ordre d'affichage."),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de derniere modification (UTC).",
        ),
        sa.PrimaryKeyConstraint("id_delivery_statuses", name=op.f("pk_delivery_statuses")),
        sa.UniqueConstraint("code", name="uq_delivery_statuses_code"),
        comment="Statuts courants d'une cible, c'est-a-dire une publication sur un compte.",
    )
    op.create_table(
        "publication_event_types",
        sa.Column(
            "id_publication_event_types",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(length=40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(length=120), nullable=False, comment="Libelle affiche."),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de derniere modification (UTC).",
        ),
        sa.PrimaryKeyConstraint(
            "id_publication_event_types", name=op.f("pk_publication_event_types")
        ),
        sa.UniqueConstraint("code", name="uq_publication_event_types_code"),
        comment="Vocabulaire du journal de la publication.",
    )
    op.create_table(
        "publication_statuses",
        sa.Column(
            "id_publication_statuses",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(length=40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(length=120), nullable=False, comment="Libelle affiche."),
        sa.Column("sort_order", sa.SmallInteger(), nullable=False, comment="Ordre d'affichage."),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de derniere modification (UTC).",
        ),
        sa.PrimaryKeyConstraint("id_publication_statuses", name=op.f("pk_publication_statuses")),
        sa.UniqueConstraint("code", name="uq_publication_statuses_code"),
        comment="Statuts courants d'une publication entiere. Vocabulaire ferme et affiche.",
    )
    op.create_table(
        "publications",
        sa.Column(
            "id_publications",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "id_publication_statuses", sa.Integer(), nullable=False, comment="Statut courant."
        ),
        sa.Column(
            "id_formats",
            sa.Integer(),
            nullable=False,
            comment="Format de la publication, commun a tous les comptes vises.",
        ),
        sa.Column(
            "title",
            sa.String(length=255),
            nullable=False,
            comment="Titre, pour retrouver la publication.",
        ),
        sa.Column(
            "id_users_created_by",
            sa.Integer(),
            nullable=False,
            comment="Auteur de la publication, copie de l'auteur de sa premiere ligne de journal.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de derniere modification (UTC).",
        ),
        sa.ForeignKeyConstraint(
            ["id_formats"], ["formats.id_formats"], name="fk_publications_format"
        ),
        sa.ForeignKeyConstraint(
            ["id_users_created_by"], ["users.id_users"], name="fk_publications_author"
        ),
        sa.ForeignKeyConstraint(
            ["id_publication_statuses"],
            ["publication_statuses.id_publication_statuses"],
            name="fk_publications_status",
        ),
        sa.PrimaryKeyConstraint("id_publications", name=op.f("pk_publications")),
        comment=(
            "Contenu commun a tous les comptes vises. Le statut courant est une "
            "copie de la derniere ligne du journal."
        ),
    )
    op.create_index(
        "ix_publications_status", "publications", ["id_publication_statuses"], unique=False
    )
    op.create_table(
        "history_publications",
        sa.Column(
            "id_history_publications",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "id_publications", sa.Integer(), nullable=False, comment="Publication concernee."
        ),
        sa.Column(
            "id_publication_event_types",
            sa.Integer(),
            nullable=False,
            comment="Ce qui s'est passe.",
        ),
        sa.Column(
            "id_publication_statuses",
            sa.Integer(),
            nullable=False,
            comment="Statut de la publication apres l'evenement.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "id_users_changed_by",
            sa.Integer(),
            nullable=True,
            comment="Qui a agi. Vide : le systeme (planificateur, connecteur).",
        ),
        sa.Column(
            "commentaires_users",
            sa.Text(),
            nullable=True,
            comment="Commentaire saisi (motif d'un retrait, correction demandee, etc.).",
        ),
        sa.ForeignKeyConstraint(
            ["id_publication_event_types"],
            ["publication_event_types.id_publication_event_types"],
            name="fk_history_publications_event_type",
        ),
        sa.ForeignKeyConstraint(
            ["id_publication_statuses"],
            ["publication_statuses.id_publication_statuses"],
            name="fk_history_publications_status",
        ),
        sa.ForeignKeyConstraint(
            ["id_publications"],
            ["publications.id_publications"],
            name="fk_history_publications_publication",
        ),
        sa.ForeignKeyConstraint(
            ["id_users_changed_by"], ["users.id_users"], name="fk_history_publications_user"
        ),
        sa.PrimaryKeyConstraint("id_history_publications", name=op.f("pk_history_publications")),
        comment=(
            "Journal en ajout seul de la publication entiere. Toute "
            "modification ou suppression est refusee par declencheur."
        ),
    )
    op.create_index(
        "ix_history_publications_publication",
        "history_publications",
        ["id_publications", "created_at"],
        unique=False,
    )
    op.create_table(
        "publication_media",
        sa.Column(
            "id_publication_media",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column("id_publications", sa.Integer(), nullable=False, comment="Publication."),
        sa.Column("id_media", sa.Integer(), nullable=False, comment="Fichier de la Mediatheque."),
        sa.Column(
            "carousel_position",
            sa.SmallInteger(),
            nullable=False,
            comment="Place dans le carrousel, a partir de 1.",
        ),
        sa.CheckConstraint(
            "carousel_position >= 1", name=op.f("ck_publication_media_position_positive")
        ),
        sa.ForeignKeyConstraint(
            ["id_media"], ["media.id_media"], name="fk_publication_media_media"
        ),
        sa.ForeignKeyConstraint(
            ["id_publications"],
            ["publications.id_publications"],
            name="fk_publication_media_publication",
        ),
        sa.PrimaryKeyConstraint("id_publication_media", name=op.f("pk_publication_media")),
        sa.UniqueConstraint(
            "id_publications", "carousel_position", name="uq_publication_media_position"
        ),
        sa.UniqueConstraint("id_publications", "id_media", name="uq_publication_media_media"),
        comment="Medias d'une publication, dans l'ordre du carrousel.",
    )
    op.create_table(
        "publication_targets",
        sa.Column(
            "id_publication_targets",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column("id_publications", sa.Integer(), nullable=False, comment="Publication visee."),
        sa.Column(
            "id_social_accounts", sa.Integer(), nullable=False, comment="Compte reseau vise."
        ),
        sa.Column(
            "id_generation_proposals",
            sa.Integer(),
            nullable=True,
            comment="Texte propose par l'IA dont la legende est tiree, s'il y en a un.",
        ),
        sa.Column(
            "description_publication_targets",
            sa.Text(),
            nullable=True,
            comment="Legende de ce compte, hashtags compris.",
        ),
        sa.Column(
            "current_scheduled_at_denormalized",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=(
                "Date de depart courante (UTC), copie de la derniere "
                "programmation du journal. Exigee a la soumission : un brouillon "
                "peut ne pas en avoir encore."
            ),
        ),
        sa.Column(
            "id_delivery_statuses",
            sa.Integer(),
            nullable=False,
            comment="Statut courant de la cible.",
        ),
        sa.Column(
            "id_social_posts",
            sa.Integer(),
            nullable=True,
            comment="Post paru sur le reseau, une fois la publication partie.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de derniere modification (UTC).",
        ),
        sa.ForeignKeyConstraint(
            ["id_delivery_statuses"],
            ["delivery_statuses.id_delivery_statuses"],
            name="fk_publication_targets_status",
        ),
        sa.ForeignKeyConstraint(
            ["id_generation_proposals"],
            ["generation_proposals.id_generation_proposals"],
            name="fk_publication_targets_proposal",
        ),
        sa.ForeignKeyConstraint(
            ["id_publications"],
            ["publications.id_publications"],
            name="fk_publication_targets_publication",
        ),
        sa.ForeignKeyConstraint(
            ["id_social_accounts"],
            ["social_accounts.id_social_accounts"],
            name="fk_publication_targets_account",
        ),
        sa.ForeignKeyConstraint(
            ["id_social_posts"],
            ["social_posts.id_social_posts"],
            name="fk_publication_targets_post",
        ),
        sa.PrimaryKeyConstraint("id_publication_targets", name=op.f("pk_publication_targets")),
        sa.UniqueConstraint(
            "id_publications",
            "id_social_accounts",
            name="uq_publication_targets_publication_account",
        ),
        sa.UniqueConstraint("id_social_posts", name="uq_publication_targets_social_post"),
        comment=(
            "Un compte reseau vise par une publication : sa legende, sa date et son statut courant."
        ),
    )
    op.create_index(
        "ix_publication_targets_due",
        "publication_targets",
        ["id_delivery_statuses", "current_scheduled_at_denormalized"],
        unique=False,
    )
    op.create_table(
        "history_publication_targets",
        sa.Column(
            "id_history_publication_targets",
            sa.Integer(),
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "id_publication_targets", sa.Integer(), nullable=False, comment="Cible concernee."
        ),
        sa.Column(
            "id_delivery_event_types", sa.Integer(), nullable=False, comment="Ce qui s'est passe."
        ),
        sa.Column(
            "id_delivery_statuses",
            sa.Integer(),
            nullable=False,
            comment="Statut de la cible apres l'evenement.",
        ),
        sa.Column(
            "new_scheduled_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="Nouvelle date de depart, pour une programmation.",
        ),
        sa.Column(
            "new_description_publication_targets",
            sa.Text(),
            nullable=True,
            comment="Nouvelle legende, pour une modification de la legende.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="Date de creation (UTC).",
        ),
        sa.Column(
            "id_users_changed_by",
            sa.Integer(),
            nullable=True,
            comment="Qui a agi. Vide : le systeme (planificateur, connecteur).",
        ),
        sa.Column("commentaires_users", sa.Text(), nullable=True, comment="Commentaire saisi."),
        sa.Column(
            "error_message_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment="Erreur renvoyee par le reseau, telle que recue, pour un echec.",
        ),
        sa.ForeignKeyConstraint(
            ["id_delivery_event_types"],
            ["delivery_event_types.id_delivery_event_types"],
            name="fk_history_targets_event_type",
        ),
        sa.ForeignKeyConstraint(
            ["id_delivery_statuses"],
            ["delivery_statuses.id_delivery_statuses"],
            name="fk_history_targets_status",
        ),
        sa.ForeignKeyConstraint(
            ["id_publication_targets"],
            ["publication_targets.id_publication_targets"],
            name="fk_history_targets_target",
        ),
        sa.ForeignKeyConstraint(
            ["id_users_changed_by"], ["users.id_users"], name="fk_history_targets_user"
        ),
        sa.PrimaryKeyConstraint(
            "id_history_publication_targets", name=op.f("pk_history_publication_targets")
        ),
        comment=(
            "Journal en ajout seul d'une cible, ecrit surtout par le "
            "planificateur. Toute modification ou suppression est refusee par "
            "declencheur."
        ),
    )
    op.create_index(
        "ix_history_publication_targets_target",
        "history_publication_targets",
        ["id_publication_targets", "created_at"],
        unique=False,
    )

    # ---- valeurs de référence ----
    _amorcer("publication_statuses", ("code", "label", "sort_order"), STATUTS_PUBLICATION)
    _amorcer("delivery_statuses", ("code", "label", "sort_order"), STATUTS_CIBLE)
    _amorcer("publication_event_types", ("code", "label"), EVENEMENTS_PUBLICATION)
    _amorcer("delivery_event_types", ("code", "label"), EVENEMENTS_CIBLE)

    # ---- déclencheurs ----
    for table in TABLES_HORODATEES:
        op.execute(
            f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
        )
    for table in TABLES_JOURNAL:
        op.execute(
            f"CREATE TRIGGER trg_{table}_ajout_seul BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION refuser_reecriture()"
        )


def downgrade() -> None:
    # Les déclencheurs disparaissent avec leurs tables. Un journal en ajout seul refuse la
    # suppression de ses lignes, mais `DROP TABLE` n'est pas une suppression de ligne.
    op.drop_table("history_publication_targets")
    op.drop_table("publication_targets")
    op.drop_table("publication_media")
    op.drop_table("history_publications")
    op.drop_table("publications")
    op.drop_table("delivery_event_types")
    op.drop_table("publication_event_types")
    op.drop_table("delivery_statuses")
    op.drop_table("publication_statuses")
