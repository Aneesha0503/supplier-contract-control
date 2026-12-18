"""Task 2C.3 — Additive Financial Assurance Evaluation Persistence Columns on assurance_runs & assurance_checks.

Why this minimal additive migration is required:
1. Existing `assurance_runs` has `contract_id NOT NULL` (blocking evaluations when a PO/invoice has no
   governing contract, e.g. `COND-NO-CONTRACT`) and lacks PO/Invoice composite FKs, rule version,
   evidence fingerprint, payable/hold totals, completeness score, and structured result snapshot.
2. Existing `assurance_checks` lacks `rule_version`, `severity`, `explanation`, and `evidence_refs`.
3. Extending existing RLS-enforced tables preserves the 40-table / 38-RLS-policy canonical catalog
   with zero duplicate tables and full composite-FK tenant isolation.

Revision ID: 0004_financial_assurance
Revises: 0003_integration_runtime
Create Date: 2026-12-16
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_financial_assurance"
down_revision = "0003_integration_runtime"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── assurance_runs additive extensions ────────────────────────────────────
    op.alter_column("assurance_runs", "contract_id", existing_type=sa.Uuid(), nullable=True)

    op.add_column("assurance_runs", sa.Column("purchase_order_id", sa.Uuid(), nullable=True))
    op.add_column("assurance_runs", sa.Column("invoice_id", sa.Uuid(), nullable=True))
    op.add_column(
        "assurance_runs",
        sa.Column(
            "evaluation_scope",
            sa.String(length=32),
            nullable=False,
            server_default="CONTRACT",
        ),
    )
    op.add_column(
        "assurance_runs",
        sa.Column(
            "rule_version",
            sa.String(length=32),
            nullable=False,
            server_default="2c3.v1",
        ),
    )
    op.add_column("assurance_runs", sa.Column("evidence_fingerprint", sa.String(length=64), nullable=True))
    op.add_column(
        "assurance_runs",
        sa.Column("currency", sa.String(length=8), nullable=False, server_default="USD"),
    )
    op.add_column(
        "assurance_runs",
        sa.Column(
            "recommended_payable",
            sa.Numeric(18, 4),
            nullable=False,
            server_default="0.0000",
        ),
    )
    op.add_column(
        "assurance_runs",
        sa.Column(
            "recommended_hold",
            sa.Numeric(18, 4),
            nullable=False,
            server_default="0.0000",
        ),
    )
    op.add_column(
        "assurance_runs",
        sa.Column(
            "evidence_completeness_pct",
            sa.Numeric(6, 2),
            nullable=False,
            server_default="0.00",
        ),
    )
    op.add_column(
        "assurance_runs",
        sa.Column(
            "result_payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )

    op.create_foreign_key(
        "fk_assurance_runs_org_po",
        "assurance_runs",
        "purchase_orders",
        ["organization_id", "purchase_order_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_foreign_key(
        "fk_assurance_runs_org_invoice",
        "assurance_runs",
        "supplier_invoices",
        ["organization_id", "invoice_id"],
        ["organization_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_assurance_runs_scope",
        "assurance_runs",
        "evaluation_scope IN ('CONTRACT', 'PURCHASE_ORDER', 'INVOICE', 'PO_INVOICES')",
    )
    op.create_index("ix_assurance_runs_org_po", "assurance_runs", ["organization_id", "purchase_order_id"])
    op.create_index("ix_assurance_runs_org_invoice", "assurance_runs", ["organization_id", "invoice_id"])
    op.create_index(
        "ix_assurance_runs_org_fingerprint",
        "assurance_runs",
        ["organization_id", "evidence_fingerprint"],
    )

    # ── assurance_checks additive extensions ──────────────────────────────────
    op.add_column(
        "assurance_checks",
        sa.Column(
            "rule_version",
            sa.String(length=32),
            nullable=False,
            server_default="2c3.v1",
        ),
    )
    op.add_column(
        "assurance_checks",
        sa.Column(
            "severity",
            sa.String(length=16),
            nullable=False,
            server_default="MEDIUM",
        ),
    )
    op.add_column(
        "assurance_checks",
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
    )
    op.add_column(
        "assurance_checks",
        sa.Column(
            "evidence_refs",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_check_constraint(
        "ck_assurance_checks_severity",
        "assurance_checks",
        "severity IN ('INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_assurance_checks_severity", "assurance_checks", type_="check")
    op.drop_column("assurance_checks", "evidence_refs")
    op.drop_column("assurance_checks", "explanation")
    op.drop_column("assurance_checks", "severity")
    op.drop_column("assurance_checks", "rule_version")

    op.drop_index("ix_assurance_runs_org_fingerprint", table_name="assurance_runs")
    op.drop_index("ix_assurance_runs_org_invoice", table_name="assurance_runs")
    op.drop_index("ix_assurance_runs_org_po", table_name="assurance_runs")
    op.drop_constraint("ck_assurance_runs_scope", "assurance_runs", type_="check")
    op.drop_constraint("fk_assurance_runs_org_invoice", "assurance_runs", type_="foreignkey")
    op.drop_constraint("fk_assurance_runs_org_po", "assurance_runs", type_="foreignkey")
    op.drop_column("assurance_runs", "result_payload")
    op.drop_column("assurance_runs", "evidence_completeness_pct")
    op.drop_column("assurance_runs", "recommended_hold")
    op.drop_column("assurance_runs", "recommended_payable")
    op.drop_column("assurance_runs", "currency")
    op.drop_column("assurance_runs", "evidence_fingerprint")
    op.drop_column("assurance_runs", "rule_version")
    op.drop_column("assurance_runs", "evaluation_scope")
    op.drop_column("assurance_runs", "invoice_id")
    op.drop_column("assurance_runs", "purchase_order_id")

    # Remove any contract-less evaluation runs created under 0004 before restoring NOT NULL
    op.execute("DELETE FROM assurance_runs WHERE contract_id IS NULL")
    op.alter_column("assurance_runs", "contract_id", existing_type=sa.Uuid(), nullable=False)
