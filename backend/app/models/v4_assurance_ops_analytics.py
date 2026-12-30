"""SCC V4 Wave 4 ORM Models — Durable Assurance Evaluations & M:N Case-Findings (GAP-03),
A01/X15 Credit Entitlement & Recovery Ledger, Outbound Communication Threads (GAP-07),
Continuous Monitoring (GAP-06/L02), and Governed Spend Facts (GAP-08/D12).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


# ── Assurance Domain (GAP-03 + M:N Findings/Cases) ───────────────────────────


class V4EvaluationRunORM(Base):
    __tablename__ = "v4_evaluation_runs"
    __table_args__ = (
        UniqueConstraint("organization_id", "run_code", name="uq_v4_eval_run_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_eval_run_org_pk"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    run_code: Mapped[str] = mapped_column(String(80), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(32), nullable=False, default="4.0.0")
    rule_set_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v4-core")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="COMPLETED")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    summary_json: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class V4FindingORM(Base):
    __tablename__ = "v4_findings"
    __table_args__ = (
        UniqueConstraint("organization_id", "finding_code", name="uq_v4_finding_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_finding_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "evaluation_run_id"],
            ["v4_evaluation_runs.organization_id", "v4_evaluation_runs.id"],
            name="fk_v4_finding_run_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_finding_sup_le_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_v4_finding_ctr_tenant",
        ),
        CheckConstraint("financial_exposure_amount >= 0", name="ck_v4_finding_exp_nonneg"),
        Index("ix_v4_findings_org_scenario_status", "organization_id", "scenario_code", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    evaluation_run_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    finding_code: Mapped[str] = mapped_column(String(80), nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    scenario_code: Mapped[str] = mapped_column(String(32), nullable=False, default="C01")
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="HIGH")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    supplier_legal_entity_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    financial_exposure_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=Decimal("0.0000")
    )
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_refs_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4CaseFindingORM(Base):
    """Many-to-many link table decoupling `v4_findings` from `assurance_cases`."""

    __tablename__ = "v4_case_findings"
    __table_args__ = (
        UniqueConstraint("organization_id", "case_id", "finding_id", name="uq_v4_case_finding_pair"),
        ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_v4_cf_case_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "finding_id"],
            ["v4_findings.organization_id", "v4_findings.id"],
            name="fk_v4_cf_finding_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    case_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    finding_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    link_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="ESCALATED_FINDING")
    linked_by_actor: Mapped[str] = mapped_column(String(120), nullable=False, default="SYSTEM")
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Finance Domain (A01 / X15 Credit Entitlement & Append-Only Applications) ─


class V4CreditEntitlementORM(Base):
    __tablename__ = "v4_credit_entitlements"
    __table_args__ = (
        UniqueConstraint("organization_id", "entitlement_code", name="uq_v4_cred_ent_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_cred_ent_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_cred_ent_sup_le_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_v4_cred_ent_ctr_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "finding_id"],
            ["v4_findings.organization_id", "v4_findings.id"],
            name="fk_v4_cred_ent_finding_tenant",
        ),
        CheckConstraint("entitled_amount > 0", name="ck_v4_cred_ent_pos"),
        CheckConstraint("applied_amount >= 0 AND applied_amount <= entitled_amount", name="ck_v4_cred_ent_applied_bounds"),
        CheckConstraint(
            "status IN ('OPEN', 'REQUESTED', 'PARTIALLY_APPLIED', 'APPLIED', 'OVERDUE', 'DISPUTED', 'CLOSED')",
            name="ck_v4_cred_ent_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    entitlement_code: Mapped[str] = mapped_column(String(80), nullable=False)
    supplier_legal_entity_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    finding_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    entitled_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    applied_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4CreditApplicationORM(Base):
    """Append-only credit note application ledger preventing double-counting (A01 / X15)."""

    __tablename__ = "v4_credit_applications"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "credit_entitlement_id"],
            ["v4_credit_entitlements.organization_id", "v4_credit_entitlements.id"],
            name="fk_v4_cred_app_ent_tenant",
        ),
        CheckConstraint("applied_amount > 0", name="ck_v4_cred_app_pos"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    credit_entitlement_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    credit_note_number: Mapped[str] = mapped_column(String(80), nullable=False)
    applied_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    applied_date: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    payment_reference: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    recorded_by_actor: Mapped[str] = mapped_column(String(120), nullable=False, default="SYSTEM")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Communication Domain (GAP-07 Outbound & Inbound Case Threads) ────────────


class V4CommunicationThreadORM(Base):
    __tablename__ = "v4_communication_threads"
    __table_args__ = (
        UniqueConstraint("organization_id", "thread_code", name="uq_v4_comm_thread_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_comm_thread_org_pk"),
        ForeignKeyConstraint(
            ["organization_id", "case_id"],
            ["assurance_cases.organization_id", "assurance_cases.id"],
            name="fk_v4_comm_thread_case_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_comm_thread_sup_le_tenant",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    thread_code: Mapped[str] = mapped_column(String(80), nullable=False)
    case_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    supplier_legal_entity_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    subject: Mapped[str] = mapped_column(String(240), nullable=False)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="EMAIL")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4CommunicationMessageORM(Base):
    __tablename__ = "v4_communication_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "thread_id"],
            ["v4_communication_threads.organization_id", "v4_communication_threads.id"],
            name="fk_v4_comm_msg_thread_tenant",
        ),
        CheckConstraint("direction IN ('OUTBOUND', 'INBOUND')", name="ck_v4_comm_msg_dir"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    thread_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    sender_address: Mapped[str] = mapped_column(String(200), nullable=False)
    recipient_addresses_json: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(32), nullable=False, default="SENT")
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Monitoring Domain (GAP-06 / L02 Continuous Monitoring) ───────────────────


class V4MonitoringRuleORM(Base):
    __tablename__ = "v4_monitoring_rules"
    __table_args__ = (
        UniqueConstraint("organization_id", "rule_code", name="uq_v4_mon_rule_code"),
        UniqueConstraint("organization_id", "id", name="uq_v4_mon_rule_org_pk"),
        CheckConstraint(
            "monitor_type IN ('CONTRACT_EXPIRY', 'CERT_EXPIRY', 'CREDIT_OVERDUE', 'DELIVERY_DELAY', 'OBLIGATION_DEADLINE')",
            name="ck_v4_mon_rule_type",
        ),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    monitor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="MEDIUM")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class V4MonitoringAlertORM(Base):
    __tablename__ = "v4_monitoring_alerts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "monitoring_rule_id"],
            ["v4_monitoring_rules.organization_id", "v4_monitoring_rules.id"],
            name="fk_v4_mon_alert_rule_tenant",
        ),
        CheckConstraint(
            "status IN ('OPEN', 'ACKNOWLEDGED', 'ESCALATED', 'RESOLVED', 'DISMISSED')",
            name="ck_v4_mon_alert_status",
        ),
        Index("ix_v4_mon_alert_org_status", "organization_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    monitoring_rule_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    subject_entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    subject_entity_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    alert_message: Mapped[str] = mapped_column(Text, nullable=False)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


# ── Analytics Domain (GAP-08 / D12 Reconciled Spend Facts) ───────────────────


class V4SpendFactORM(Base):
    __tablename__ = "v4_spend_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "corporate_org_id"],
            ["v4_corporate_organisations.organization_id", "v4_corporate_organisations.id"],
            name="fk_v4_spend_corp_org_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "supplier_legal_entity_id"],
            ["v4_supplier_legal_entities.organization_id", "v4_supplier_legal_entities.id"],
            name="fk_v4_spend_sup_le_tenant",
        ),
        ForeignKeyConstraint(
            ["organization_id", "contract_id"],
            ["contracts.organization_id", "contracts.id"],
            name="fk_v4_spend_ctr_tenant",
        ),
        Index("ix_v4_spend_facts_org_period", "organization_id", "period_month"),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    organization_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False
    )
    period_month: Mapped[str] = mapped_column(String(7), nullable=False)
    corporate_org_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    supplier_legal_entity_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    contract_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("v4_ref_currencies.code"), nullable=False, default="USD"
    )
    po_committed_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    grn_accepted_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    invoiced_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    credited_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    paid_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False, default=Decimal("0.0000"))
    reconciliation_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
