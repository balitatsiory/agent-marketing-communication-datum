"""Formats, formats par réseau et types d'objet de génération.

Ce que le code écrivait en dur passe en base :

- `formats` : les sept formats (image, carrousel, reel…), leurs bornes de médias, les
  natures de fichier acceptées et le rapport d'image demandé au modèle ;
- `social_platform_formats` : quels formats chaque réseau accepte (et, pour une story,
  sa durée) ;
- `social_platforms.max_description_length` : renseignée là où elle était vide (la limite
  de légende de chaque réseau vivait dans l'écran) ;
- `generation_object_types` : ce qu'on génère (publication, message, newsletter) ;
  `generation_requests` en garde le type ;
- `publication_workflows.format_code` et `generation_requests.format_code` : la contrainte
  `CHECK` sur une liste écrite dans le code devient une clé étrangère vers `formats.code`.

`set_updated_at()` vient de la migration 0001.

Révision : 0020
Révision précédente : 0019
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FORMATS_ANCIENS = ("reel", "video", "image", "carousel", "story", "document", "text")

# code, libellé, min, max, natures acceptées, aide, rapport d'image, ordre
FORMATS = (
    ("reel", "Reel", 1, 1, ["video"], "une vidéo verticale", "9:16", 10),
    ("video", "Vidéo", 1, 1, ["video"], "une vidéo", "16:9", 20),
    ("image", "Image", 1, 1, ["image"], "une image", "4:5", 30),
    ("carousel", "Carrousel", 2, 10, ["image", "video"], "2 à 10 médias", "1:1", 40),
    ("story", "Story", 1, 1, ["image", "video"], "24 h", "9:16", 50),
    ("document", "Document", 1, 1, ["document"], "un PDF", "4:5", 60),
    ("text", "Texte seul", 0, 0, [], "aucun média", "1:1", 70),
)

# Formats acceptés par réseau (les réseaux absents de `social_platforms` sont ignorés).
FORMATS_PAR_RESEAU = {
    "instagram": ("image", "carousel", "reel", "story"),
    "facebook": ("image", "carousel", "reel", "video", "story", "text"),
    "linkedin": ("image", "carousel", "video", "document", "text"),
    "tiktok": ("video",),
}
DUREE_STORY_HEURES = 24

# Longueur maximale d'une légende, par réseau.
LIMITES_LEGENDE = {"instagram": 2200, "facebook": 63206, "linkedin": 3000, "tiktok": 2200}

# code, libellé, propositions par défaut, accepte des médias, actif, ordre
TYPES_D_OBJET = (
    ("publication", "Publication", 3, True, True, 10),
    ("message", "Message", 1, False, True, 20),
    ("newsletter", "Newsletter", 1, True, False, 30),
)


def _trigger(table: str) -> None:
    op.execute(
        f"CREATE TRIGGER trg_{table}_updated_at BEFORE UPDATE ON {table} "
        "FOR EACH ROW EXECUTE FUNCTION set_updated_at()"
    )


def _dates() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    # ---- formats ----
    op.create_table(
        "formats",
        sa.Column(
            "id_formats",
            sa.Integer,
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(30),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(100), nullable=False, comment="Libelle affiche."),
        sa.Column(
            "min_media_count",
            sa.SmallInteger,
            nullable=False,
            comment="Nombre minimal de medias. 0 : un texte seul.",
        ),
        sa.Column(
            "max_media_count",
            sa.SmallInteger,
            nullable=False,
            comment="Nombre maximal de medias, le meme sur tous les reseaux.",
        ),
        sa.Column(
            "accepted_media_kinds_json",
            sa.dialects.postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="Natures de fichier acceptees : image, video, document. Vide : aucun media.",
        ),
        sa.Column(
            "hint",
            sa.String(80),
            nullable=True,
            comment="Contrainte affichee sous le nom du format.",
        ),
        sa.Column(
            "image_aspect_ratio",
            sa.String(10),
            nullable=True,
            comment="Rapport demande au modele pour le visuel : 4:5, 1:1, 9:16, 16:9.",
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean,
            nullable=False,
            server_default=sa.true(),
            comment="Faux : le format n'est plus propose.",
        ),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        *_dates(),
        sa.PrimaryKeyConstraint("id_formats", name="pk_formats"),
        sa.UniqueConstraint("code", name="uq_formats_code"),
        sa.CheckConstraint("min_media_count >= 0", name="min_media_count_positif"),
        sa.CheckConstraint("max_media_count >= min_media_count", name="bornes_ordonnees"),
        comment=(
            "Formats de publication et leurs bornes de medias. Un format se desactive, il ne "
            "se supprime pas : les publications passees le referencent."
        ),
    )
    _trigger("formats")
    op.bulk_insert(
        sa.table(
            "formats",
            sa.column("code", sa.String),
            sa.column("label", sa.String),
            sa.column("min_media_count", sa.SmallInteger),
            sa.column("max_media_count", sa.SmallInteger),
            sa.column("accepted_media_kinds_json", sa.dialects.postgresql.JSONB),
            sa.column("hint", sa.String),
            sa.column("image_aspect_ratio", sa.String),
            sa.column("sort_order", sa.SmallInteger),
        ),
        [
            {
                "code": code,
                "label": label,
                "min_media_count": mini,
                "max_media_count": maxi,
                "accepted_media_kinds_json": natures,
                "hint": aide,
                "image_aspect_ratio": rapport,
                "sort_order": ordre,
            }
            for code, label, mini, maxi, natures, aide, rapport, ordre in FORMATS
        ],
    )

    # ---- social_platform_formats ----
    op.create_table(
        "social_platform_formats",
        sa.Column(
            "id_social_platform_formats",
            sa.Integer,
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column("id_social_platforms", sa.Integer, nullable=False, comment="Reseau."),
        sa.Column(
            "id_formats", sa.Integer, nullable=False, comment="Format accepte par ce reseau."
        ),
        sa.Column(
            "format_duration_hours",
            sa.SmallInteger,
            nullable=True,
            comment="Duree de vie du format sur ce reseau, en heures (une story : 24).",
        ),
        *_dates(),
        sa.PrimaryKeyConstraint("id_social_platform_formats", name="pk_social_platform_formats"),
        sa.ForeignKeyConstraint(
            ["id_social_platforms"],
            ["social_platforms.id_social_platforms"],
            name="fk_social_platform_formats_platform",
        ),
        sa.ForeignKeyConstraint(
            ["id_formats"], ["formats.id_formats"], name="fk_social_platform_formats_format"
        ),
        sa.UniqueConstraint(
            "id_social_platforms", "id_formats", name="uq_social_platform_formats_platform_format"
        ),
        sa.CheckConstraint(
            "format_duration_hours IS NULL OR format_duration_hours > 0", name="duree_positive"
        ),
        comment="Formats que chaque reseau accepte. Sert a griser un reseau avant l'erreur.",
    )
    _trigger("social_platform_formats")
    for reseau, formats in FORMATS_PAR_RESEAU.items():
        for code in formats:
            duree = DUREE_STORY_HEURES if code == "story" else None
            op.execute(
                sa.text(
                    "INSERT INTO social_platform_formats "
                    "(id_social_platforms, id_formats, format_duration_hours) "
                    "SELECT p.id_social_platforms, f.id_formats, :duree "
                    "FROM social_platforms p, formats f "
                    "WHERE p.code = :reseau AND f.code = :format"
                ).bindparams(reseau=reseau, format=code, duree=duree)
            )

    # ---- limite de légende par réseau (seulement si elle est vide) ----
    for reseau, limite in LIMITES_LEGENDE.items():
        op.execute(
            sa.text(
                "UPDATE social_platforms SET max_description_length = :limite "
                "WHERE code = :reseau AND max_description_length IS NULL"
            ).bindparams(reseau=reseau, limite=limite)
        )

    # ---- generation_object_types ----
    op.create_table(
        "generation_object_types",
        sa.Column(
            "id_generation_object_types",
            sa.Integer,
            sa.Identity(always=False),
            nullable=False,
            comment="Identifiant.",
        ),
        sa.Column(
            "code",
            sa.String(40),
            nullable=False,
            comment="Code technique lu par le code Python. Ne change jamais.",
        ),
        sa.Column("label", sa.String(80), nullable=False, comment="Libelle affiche."),
        sa.Column(
            "default_proposal_count",
            sa.SmallInteger,
            nullable=False,
            comment="Nombre de propositions de texte par reseau.",
        ),
        sa.Column(
            "allows_media",
            sa.Boolean,
            nullable=False,
            server_default=sa.false(),
            comment="Vrai : on peut joindre un visuel a cet objet.",
        ),
        sa.Column(
            "is_enabled",
            sa.Boolean,
            nullable=False,
            server_default=sa.true(),
            comment="Faux : ce type n'est pas encore propose.",
        ),
        sa.Column("sort_order", sa.SmallInteger, nullable=False, comment="Ordre d'affichage."),
        *_dates(),
        sa.PrimaryKeyConstraint("id_generation_object_types", name="pk_generation_object_types"),
        sa.UniqueConstraint("code", name="uq_generation_object_types_code"),
        sa.CheckConstraint("default_proposal_count >= 1", name="propositions_positives"),
        comment="Ce que la generation produit : publication, message, newsletter.",
    )
    _trigger("generation_object_types")
    op.bulk_insert(
        sa.table(
            "generation_object_types",
            sa.column("code", sa.String),
            sa.column("label", sa.String),
            sa.column("default_proposal_count", sa.SmallInteger),
            sa.column("allows_media", sa.Boolean),
            sa.column("is_enabled", sa.Boolean),
            sa.column("sort_order", sa.SmallInteger),
        ),
        [
            {
                "code": code,
                "label": label,
                "default_proposal_count": nombre,
                "allows_media": media,
                "is_enabled": actif,
                "sort_order": ordre,
            }
            for code, label, nombre, media, actif, ordre in TYPES_D_OBJET
        ],
    )
    op.add_column(
        "generation_requests",
        sa.Column(
            "id_generation_object_types",
            sa.Integer,
            nullable=True,
            comment="Ce que la demande produit (une publication, pour l'instant).",
        ),
    )
    op.execute(
        "UPDATE generation_requests SET id_generation_object_types = "
        "(SELECT id_generation_object_types FROM generation_object_types "
        "WHERE code = 'publication')"
    )
    op.alter_column("generation_requests", "id_generation_object_types", nullable=False)
    op.create_foreign_key(
        "fk_generation_requests_object_type",
        "generation_requests",
        "generation_object_types",
        ["id_generation_object_types"],
        ["id_generation_object_types"],
    )

    # ---- la liste écrite dans le code devient une clé étrangère ----
    op.drop_constraint(
        op.f("ck_publication_workflows_format_code_valide"), "publication_workflows", type_="check"
    )
    op.drop_constraint(
        op.f("ck_generation_requests_format_code"), "generation_requests", type_="check"
    )
    op.create_foreign_key(
        "fk_publication_workflows_format_code_formats",
        "publication_workflows",
        "formats",
        ["format_code"],
        ["code"],
    )
    op.create_foreign_key(
        "fk_generation_requests_format_code_formats",
        "generation_requests",
        "formats",
        ["format_code"],
        ["code"],
    )


def downgrade() -> None:
    liste = "', '".join(FORMATS_ANCIENS)
    op.drop_constraint(
        "fk_generation_requests_format_code_formats", "generation_requests", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_publication_workflows_format_code_formats", "publication_workflows", type_="foreignkey"
    )
    op.create_check_constraint(
        op.f("ck_generation_requests_format_code"),
        "generation_requests",
        f"format_code IN ('{liste}')",
    )
    op.create_check_constraint(
        op.f("ck_publication_workflows_format_code_valide"),
        "publication_workflows",
        f"format_code IN ('{liste}')",
    )
    op.drop_constraint(
        "fk_generation_requests_object_type", "generation_requests", type_="foreignkey"
    )
    op.drop_column("generation_requests", "id_generation_object_types")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_generation_object_types_updated_at ON generation_object_types"
    )
    op.drop_table("generation_object_types")
    op.execute(
        "DROP TRIGGER IF EXISTS trg_social_platform_formats_updated_at ON social_platform_formats"
    )
    op.drop_table("social_platform_formats")
    op.execute("DROP TRIGGER IF EXISTS trg_formats_updated_at ON formats")
    op.drop_table("formats")
    # Les limites de légende renseignées ne sont pas effacées : elles peuvent avoir été
    # corrigées à la main depuis.
