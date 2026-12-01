"""Enrichissement de social_posts avec contenu, média et métriques de plateforme.

Révision : 0015
Révision précédente : 0014
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("social_posts", sa.Column("title", sa.String(255), nullable=True))
    op.add_column("social_posts", sa.Column("caption", sa.Text, nullable=True))
    op.add_column(
        "social_posts",
        sa.Column("format_code", sa.String(40), nullable=False, server_default="image"),
    )
    op.add_column("social_posts", sa.Column("media_url", sa.String(2048), nullable=True))
    op.add_column("social_posts", sa.Column("thumbnail_url", sa.String(2048), nullable=True))
    op.add_column(
        "social_posts",
        sa.Column(
            "hashtags",
            postgresql.JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "social_posts",
        sa.Column("view_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column(
        "social_posts",
        sa.Column("reaction_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column(
        "social_posts",
        sa.Column("comment_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column(
        "social_posts",
        sa.Column("share_count", sa.Integer, nullable=False, server_default="0"),
    )
    op.add_column(
        "social_posts",
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("social_posts", "last_synced_at")
    op.drop_column("social_posts", "share_count")
    op.drop_column("social_posts", "comment_count")
    op.drop_column("social_posts", "reaction_count")
    op.drop_column("social_posts", "view_count")
    op.drop_column("social_posts", "hashtags")
    op.drop_column("social_posts", "thumbnail_url")
    op.drop_column("social_posts", "media_url")
    op.drop_column("social_posts", "format_code")
    op.drop_column("social_posts", "caption")
    op.drop_column("social_posts", "title")
