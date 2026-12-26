"""Add walkthroughs persistence for the Guided Walkthrough."""

from __future__ import annotations

from alembic import op
from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, inspect

revision = "0009_walkthrough"
down_revision = "0008_phase18_library_recency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "walkthroughs" in set(inspect(bind).get_table_names()):
        return
    op.create_table(
        "walkthroughs",
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("paper_id", String(64), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, unique=True),
        Column("document_id", String(64), nullable=False),
        Column("document_hash", String(64), nullable=True),
        Column("interactive_cache_key", String(128), nullable=False),
        Column("provider", String(64), nullable=True),
        Column("model", String(128), nullable=True),
        Column("prompt_version", String(32), nullable=False),
        Column("schema_version", String(32), nullable=False),
        Column("cache_key", String(128), nullable=False, unique=True),
        Column("status", String(16), nullable=False),
        Column("payload", JSON, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=True),
        Column("updated_at", DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_walkthroughs_paper_id", "walkthroughs", ["paper_id"], unique=True)
    op.create_index("ix_walkthroughs_cache_key", "walkthroughs", ["cache_key"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    if "walkthroughs" in set(inspect(bind).get_table_names()):
        op.drop_index("ix_walkthroughs_cache_key", table_name="walkthroughs")
        op.drop_index("ix_walkthroughs_paper_id", table_name="walkthroughs")
        op.drop_table("walkthroughs")
