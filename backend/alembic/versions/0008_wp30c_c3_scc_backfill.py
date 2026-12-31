"""WP-30C Stage C3 (Wave 5B) — Deterministic Historical Backfill Into 8 SCC-Owned Domains.

Revision ID: 0008_wp30c_c3_scc_backfill
Revises: 0007_wp30c_c3_scc_domains
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C3:
  - Deterministically and idempotently backfills existing SCC-owned historical records
    from `public.*` into the 8 SCC-owned V4 domain schemas while preserving exact UUIDs,
    contract -> obligation -> evidence -> assurance relationships, and ODD-03 coexistence.
  - Zero legacy tables dropped; `public.correlation_links` and `public.audit_logs` untouched.
"""
from __future__ import annotations

from alembic import op

revision = "0008_wp30c_c3_scc_backfill"
down_revision = "0007_wp30c_c3_scc_domains"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. integration.source_systems <- public.source_systems
    op.execute(
        """
        INSERT INTO integration.source_systems (
            id, tenant_id, record_code, title, status, source_system_key, source_record_key, payload_json, created_at
        )
        SELECT
            s.id, s.organization_id, s.system_code, s.name,
            LOWER(COALESCE(NULLIF(s.connection_status, ''), 'connected')),
            s.vendor_type, s.system_code,
            jsonb_build_object(
                'domain_type', s.domain_type,
                'integration_mode', s.integration_mode,
                'is_simulated', s.is_simulated,
                'sync_schedule', s.sync_schedule
            ),
            COALESCE(s.created_at, now())
        FROM public.source_systems s
        INNER JOIN platform.tenants t ON t.id = s.organization_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 2. integration.source_records <- public.ingestion_events
    op.execute(
        """
        INSERT INTO integration.source_records (
            id, tenant_id, record_code, title, status, source_system_id,
            source_system_key, source_record_key, payload_json, created_at
        )
        SELECT
            e.id, e.organization_id, e.external_event_id, e.source_entity_type,
            LOWER(COALESCE(NULLIF(e.processing_status, ''), 'processed')),
            ss.id, 'SCC_LEGACY_BACKFILL', e.external_record_id,
            jsonb_build_object(
                'event_type', e.event_type,
                'payload_sha256', e.payload_sha256,
                'external_version', e.external_version
            ),
            COALESCE(e.received_at, now())
        FROM public.ingestion_events e
        INNER JOIN platform.tenants t ON t.id = e.organization_id
        LEFT JOIN integration.source_systems ss
            ON ss.tenant_id = e.organization_id AND ss.id = e.source_system_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 3. integration.sync_cursors <- public.source_sync_checkpoints
    op.execute(
        """
        INSERT INTO integration.sync_cursors (
            id, tenant_id, record_code, title, status, source_system_id,
            source_system_key, source_record_key, payload_json, updated_at
        )
        SELECT
            c.id, c.organization_id, c.source_entity_type, c.source_entity_type,
            'active', ss.id, 'SCC_LEGACY_BACKFILL', c.last_cursor_token,
            jsonb_build_object(
                'last_watermark_ts', c.last_watermark_ts,
                'consecutive_failures', c.consecutive_failures
            ),
            COALESCE(c.updated_at, now())
        FROM public.source_sync_checkpoints c
        INNER JOIN platform.tenants t ON t.id = c.organization_id
        LEFT JOIN integration.source_systems ss
            ON ss.tenant_id = c.organization_id AND ss.id = c.source_system_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 4. mapping.source_entity_links <- public.external_entity_mappings
    op.execute(
        """
        INSERT INTO mapping.source_entity_links (
            id, tenant_id, record_code, title, status, source_system_id, supplier_id,
            source_system_key, source_record_key, payload_json, created_at
        )
        SELECT
            m.id, m.organization_id, m.external_vendor_id, m.source_system,
            CASE WHEN m.verified THEN 'verified' ELSE 'pending' END,
            ss.id, sup.id, m.source_system, m.external_vendor_id,
            jsonb_build_object(
                'external_contract_ref', m.external_contract_ref,
                'business_unit', m.business_unit,
                'monitoring_enabled', m.monitoring_enabled
            ),
            COALESCE(m.first_seen_at, now())
        FROM public.external_entity_mappings m
        INNER JOIN platform.tenants t ON t.id = m.organization_id
        LEFT JOIN integration.source_systems ss
            ON ss.tenant_id = m.organization_id AND ss.id = m.source_system_id
        LEFT JOIN supplier.suppliers sup
            ON sup.tenant_id = m.organization_id AND sup.id = m.supplier_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 5. obligation.obligations <- public.obligations (preserving contract & contract_version FKs)
    op.execute(
        """
        INSERT INTO obligation.obligations (
            id, tenant_id, record_code, title, status, contract_id, contract_version_id,
            clause_ref, source_system_key, payload_json
        )
        SELECT
            o.id, o.organization_id, o.clause_ref, o.title,
            LOWER(COALESCE(NULLIF(o.activation_state, ''), 'active')),
            cc.id, cv.id, o.clause_ref, 'SCC_LEGACY_BACKFILL',
            jsonb_build_object(
                'category', o.category,
                'threshold', o.threshold,
                'compliance_status', o.compliance_status,
                'estimated_exposure', o.estimated_exposure
            )
        FROM public.obligations o
        INNER JOIN platform.tenants t ON t.id = o.organization_id
        LEFT JOIN contract.contracts cc
            ON cc.tenant_id = o.organization_id AND cc.id = o.contract_id
        LEFT JOIN contract.contract_versions cv
            ON cv.tenant_id = o.organization_id AND cv.id = o.contract_version_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 6. evidence.evidence_items <- public.evidence_items (preserving document_assets FK & provenance)
    op.execute(
        """
        INSERT INTO evidence.evidence_items (
            id, tenant_id, record_code, title, status, document_version_id,
            provenance_hash, source_system_key, source_record_key, payload_json
        )
        SELECT
            e.id, e.organization_id, e.source_ref, e.field_label,
            CASE WHEN e.verified_by_human THEN 'verified' ELSE 'unverified' END,
            da.id, e.provenance_hash, e.source_system, e.source_ref,
            jsonb_build_object(
                'contract_expectation', e.contract_expectation,
                'observed_value', e.observed_value,
                'case_id', e.case_id
            )
        FROM public.evidence_items e
        INNER JOIN platform.tenants t ON t.id = e.organization_id
        LEFT JOIN document.document_assets da
            ON da.tenant_id = e.organization_id AND da.id = e.document_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 7. assurance.evaluation_results <- public.assurance_checks
    op.execute(
        """
        INSERT INTO assurance.evaluation_results (
            id, tenant_id, record_code, title, status, obligation_id,
            decision_outcome, calculated_exposure, source_system_key, payload_json, created_at
        )
        SELECT
            c.id, c.organization_id, c.rule_code, c.rule_code,
            LOWER(COALESCE(NULLIF(c.severity, ''), 'info')),
            ob.id, c.decision_outcome, c.calculated_exposure, 'SCC_LEGACY_BACKFILL',
            jsonb_build_object(
                'run_id', c.run_id,
                'rule_version', c.rule_version,
                'dedupe_key', c.dedupe_key,
                'missing_evidence', c.missing_evidence
            ),
            COALESCE(c.created_at, now())
        FROM public.assurance_checks c
        INNER JOIN platform.tenants t ON t.id = c.organization_id
        LEFT JOIN obligation.obligations ob
            ON ob.tenant_id = c.organization_id AND ob.id = c.obligation_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 8. assurance.assurance_cases <- public.assurance_cases (preserving supplier/contract/obligation FKs)
    op.execute(
        """
        INSERT INTO assurance.assurance_cases (
            id, tenant_id, record_code, title, status, supplier_id, contract_id,
            obligation_id, claim_amount, source_system_key, payload_json
        )
        SELECT
            ac.id, ac.organization_id, ac.case_number, ac.title,
            LOWER(COALESCE(NULLIF(ac.lifecycle_state, ''), 'open')),
            sup.id, cc.id, ob.id, ac.claim_amount, 'SCC_LEGACY_BACKFILL',
            jsonb_build_object(
                'business_module', ac.business_module,
                'classification', ac.classification,
                'priority', ac.priority,
                'agreed_recovery', ac.agreed_recovery
            )
        FROM public.assurance_cases ac
        INNER JOIN platform.tenants t ON t.id = ac.organization_id
        LEFT JOIN supplier.suppliers sup
            ON sup.tenant_id = ac.organization_id AND sup.id = ac.supplier_id
        LEFT JOIN contract.contracts cc
            ON cc.tenant_id = ac.organization_id AND cc.id = ac.contract_id
        LEFT JOIN obligation.obligations ob
            ON ob.tenant_id = ac.organization_id AND ob.id = ac.obligation_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 9. assurance.case_approvals <- public.approval_workflows
    op.execute(
        """
        INSERT INTO assurance.case_approvals (
            id, tenant_id, record_code, title, status, assurance_case_id,
            source_system_key, payload_json
        )
        SELECT
            w.id, w.organization_id, w.workflow_code, w.title,
            LOWER(COALESCE(NULLIF(w.current_stage, ''), 'pending')),
            ac.id, 'SCC_LEGACY_BACKFILL',
            jsonb_build_object(
                'workflow_type', w.workflow_type,
                'approver_role', w.approver_role,
                'amount', w.amount,
                'currency', w.currency
            )
        FROM public.approval_workflows w
        INNER JOIN platform.tenants t ON t.id = w.organization_id
        LEFT JOIN assurance.assurance_cases ac
            ON ac.tenant_id = w.organization_id AND ac.id = w.case_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # 10. configuration.rule_definitions <- public.organization_settings
    op.execute(
        """
        INSERT INTO configuration.rule_definitions (
            id, tenant_id, record_code, title, status, source_system_key, payload_json, updated_at
        )
        SELECT
            s.id, s.organization_id, 'ORG-DEFAULT-TOLERANCE', 'Organization Default Assurance Tolerances',
            'active', 'SCC_LEGACY_BACKFILL',
            jsonb_build_object(
                'price_variance_tolerance_pct', s.price_variance_tolerance_pct,
                'quantity_shortfall_tolerance_pct', s.quantity_shortfall_tolerance_pct,
                'auto_escalate_threshold_usd', s.auto_escalate_threshold_usd,
                'dual_approval_threshold_usd', s.dual_approval_threshold_usd
            ),
            COALESCE(s.updated_at, now())
        FROM public.organization_settings s
        INNER JOIN platform.tenants t ON t.id = s.organization_id
        ON CONFLICT (id) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM configuration.rule_definitions WHERE id IN (SELECT id FROM public.organization_settings);")
    op.execute("DELETE FROM assurance.case_approvals WHERE id IN (SELECT id FROM public.approval_workflows);")
    op.execute("DELETE FROM assurance.assurance_cases WHERE id IN (SELECT id FROM public.assurance_cases);")
    op.execute("DELETE FROM assurance.evaluation_results WHERE id IN (SELECT id FROM public.assurance_checks);")
    op.execute("DELETE FROM evidence.evidence_items WHERE id IN (SELECT id FROM public.evidence_items);")
    op.execute("DELETE FROM obligation.obligations WHERE id IN (SELECT id FROM public.obligations);")
    op.execute("DELETE FROM mapping.source_entity_links WHERE id IN (SELECT id FROM public.external_entity_mappings);")
    op.execute("DELETE FROM integration.sync_cursors WHERE id IN (SELECT id FROM public.source_sync_checkpoints);")
    op.execute("DELETE FROM integration.source_records WHERE id IN (SELECT id FROM public.ingestion_events);")
    op.execute("DELETE FROM integration.source_systems WHERE id IN (SELECT id FROM public.source_systems);")
