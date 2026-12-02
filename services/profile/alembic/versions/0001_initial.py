"""users, profiles, ideas, versions, verdicts, scores, runs, approvals, conversations, traces_index

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def ts():
    return sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("hash", sa.String(100), nullable=False),
        sa.Column("created_at", ts()),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("skills", sa.JSON()),
        sa.Column("hours_per_week", sa.Float()),
        sa.Column("weeks_available", sa.Float()),
        sa.Column("team_size", sa.Integer()),
        sa.Column("compute", sa.String(16)),
        sa.Column("goal", sa.String(16)),
        sa.Column("interests", sa.JSON()),
        sa.Column("version", sa.Integer()),
        sa.Column("updated_at", ts()),
    )
    op.create_table(
        "ideas",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("source", sa.String(16)),
        sa.Column("created_at", ts()),
    )
    op.create_index("ix_ideas_user_id", "ideas", ["user_id"])
    op.create_table(
        "idea_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("idea_id", sa.String(32), sa.ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("change_note", sa.String(500)),
        sa.Column("created_at", ts()),
        sa.UniqueConstraint("idea_id", "version"),
    )
    op.create_index("ix_idea_versions_idea_id", "idea_versions", ["idea_id"])
    op.create_table(
        "verdicts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("idea_id", sa.String(32), sa.ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.String(40)),
        sa.Column("verdict", sa.String(24)),
        sa.Column("stability", sa.String(12)),
        sa.Column("score", sa.Float()),
        sa.Column("confidence", sa.Float()),
        sa.Column("payload", sa.JSON()),
        sa.Column("profile_version", sa.Integer()),
        sa.Column("created_at", ts()),
        sa.UniqueConstraint("idea_id", "version"),
    )
    op.create_index("ix_verdicts_idea_id", "verdicts", ["idea_id"])
    op.create_index("ix_verdicts_run_id", "verdicts", ["run_id"])
    op.create_table(
        "dimension_scores",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("verdict_id", sa.Integer(), sa.ForeignKey("verdicts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("dimension", sa.String(24)),
        sa.Column("score", sa.Float()),
        sa.Column("confidence", sa.Float()),
        sa.Column("evidence_ids", sa.JSON()),
        sa.Column("reason", sa.Text()),
        sa.Column("rubric_version", sa.String(40)),
    )
    op.create_index("ix_dimension_scores_verdict_id", "dimension_scores", ["verdict_id"])
    op.create_table(
        "runs",
        sa.Column("id", sa.String(40), primary_key=True),
        sa.Column("user_id", sa.String(32), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12)),
        sa.Column("status", sa.String(24)),
        sa.Column("idea_id", sa.String(32)),
        sa.Column("created_at", ts()),
        sa.Column("updated_at", ts()),
    )
    op.create_index("ix_runs_user_id", "runs", ["user_id"])
    op.create_table(
        "approvals",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("run_id", sa.String(40)),
        sa.Column("action", sa.String(40)),
        sa.Column("estimated_cost_usd", sa.Float()),
        sa.Column("decision", sa.String(12)),
        sa.Column("created_at", ts()),
        sa.Column("decided_at", ts()),
    )
    op.create_index("ix_approvals_run_id", "approvals", ["run_id"])
    op.create_table(
        "conversations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("idea_id", sa.String(32), sa.ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(12)),
        sa.Column("text", sa.Text()),
        sa.Column("created_at", ts()),
    )
    op.create_index("ix_conversations_idea_id", "conversations", ["idea_id"])
    op.create_table(
        "traces_index",
        sa.Column("run_id", sa.String(40), primary_key=True),
        sa.Column("cost_usd", sa.Float()),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("status", sa.String(24)),
        sa.Column("steps", sa.Integer()),
        sa.Column("updated_at", ts()),
    )


def downgrade() -> None:
    for t in (
        "traces_index",
        "conversations",
        "approvals",
        "runs",
        "dimension_scores",
        "verdicts",
        "idea_versions",
        "ideas",
        "profiles",
        "users",
    ):
        op.drop_table(t)
