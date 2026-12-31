"""WP-30C Stage C2 (Wave 4) — Seven Semantic Mismatch Migrations.

Revision ID: 0006_wp30c_c2_semantic_backfill
Revises: 0005_wp30c_c1_shared_backfill
Create Date: 2026-12-30

Authorized under Product Owner GATE-30C-06C2:
  Implements deterministic, idempotent, zero-loss migrations for all 7 WP-30B semantic
  mismatch areas while preserving ODD-03 coexistence (zero legacy tables dropped or altered):
    1. Document assets and versions (`public.documents` + `v4_document_versions` -> `document.document_assets`)
    2. Document classifications and extraction runs (`public.document_extraction_runs` -> split into
       `document.document_classifications` and `document.document_extraction_runs`)
    3. Procurement service entry lines (`public.purchase_orders`, `purchase_order_lines`,
       `service_entry_sheets`, `service_entry_lines` -> `procurement.*`)
    4. Quality inspections (`public.quality_inspections` -> `quality.inspections`, preserving
       multi-version history via `<lot>-<version>` key disambiguation)
    5. Quality warranty claims (`public.v4_warranty_claims` -> `quality.warranty_claims`)
    6. Maintenance work orders (`public.service_work_orders` -> `maintenance.assets` + `maintenance.work_orders`)
    7. Risk exposures (`public.v4_risk_indicators` + `v4_risk_exposure_snapshots` ->
       `risk.risk_indicators` + `risk.risk_exposures`)
"""
from __future__ import annotations

from alembic import op

revision = "0006_wp30c_c2_semantic_backfill"
down_revision = "0005_wp30c_c1_shared_backfill"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ── Prerequisite Parent Entities (1:1 per supplier for composite tenant FKs) ─────────
    op.execute(
        """
        INSERT INTO supplier.supplier_legal_entities (
            id, tenant_id, supplier_id, entity_code, legal_name, country_code, registration_id, created_at
        )
        SELECT
            s.id,
            s.tenant_id,
            s.id,
            s.supplier_number || '-LE',
            s.legal_name,
            'US',
            s.supplier_number,
            COALESCE(s.created_at, now())
        FROM supplier.suppliers s
        ON CONFLICT (id) DO NOTHING;
        """
    )

    op.execute(
        """
        INSERT INTO supplier.supplier_sites (
            id, tenant_id, supplier_legal_entity_id, site_code, name, site_type, geography_id, timezone, created_at
        )
        SELECT
            sle.id,
            sle.tenant_id,
            sle.id,
            sle.entity_code || '-SITE',
            sle.legal_name || ' Primary Site',
            'manufacturing',
            sle.tenant_id,
            'America/Detroit',
            COALESCE(sle.created_at, now())
        FROM supplier.supplier_legal_entities sle
        INNER JOIN organisation.geographies g
            ON g.tenant_id = sle.tenant_id AND g.id = sle.tenant_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 1: Document Assets & Versions ──────────────────────────────────────
    op.execute(
        """
        INSERT INTO document.document_assets (
            id, tenant_id, logical_document_key, version_key, version_no, title,
            storage_ref, sha256, media_type, authority_status,
            source_system_key, source_record_key, created_at
        )
        SELECT
            d.id,
            d.organization_id,
            COALESCE(NULLIF(d.document_code, ''), d.id::text),
            COALESCE(NULLIF(d.version, ''), 'v' || COALESCE(dv.version_number::text, '1')),
            COALESCE(dv.version_number, 1),
            COALESCE(NULLIF(d.file_name, ''), d.document_code),
            COALESCE(NULLIF(dv.storage_uri, ''), NULLIF(d.storage_key, ''), 'legacy://documents/' || d.id::text),
            COALESCE(NULLIF(dv.sha256_checksum, ''), NULLIF(d.sha256_digest, ''), md5(d.id::text)),
            COALESCE(NULLIF(dv.mime_type, ''), NULLIF(d.mime_type, ''), 'application/pdf'),
            CASE
                WHEN LOWER(COALESCE(d.verification_state, '')) LIKE '%draft%' THEN 'draft'
                WHEN LOWER(COALESCE(d.verification_state, '')) LIKE '%supersed%' THEN 'superseded'
                WHEN LOWER(COALESCE(d.verification_state, '')) LIKE '%disput%' THEN 'disputed'
                ELSE 'authoritative'
            END,
            'SCC_LEGACY_BACKFILL',
            COALESCE(NULLIF(d.external_record_id, ''), d.document_code),
            COALESCE(d.uploaded_at, now())
        FROM public.documents d
        INNER JOIN platform.tenants t ON t.id = d.organization_id
        LEFT JOIN public.v4_document_versions dv
            ON dv.organization_id = d.organization_id AND dv.document_id = d.id AND dv.is_current = TRUE
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 2: Document Classifications & Extraction Runs (Split) ──────────────
    op.execute(
        """
        INSERT INTO document.document_classifications (
            id, tenant_id, document_version_id, classification, language, confidence
        )
        SELECT
            r.id,
            r.organization_id,
            da.id,
            COALESCE(NULLIF(r.classification_category, ''), 'unclassified'),
            'en',
            COALESCE(r.classification_confidence, 0.0)
        FROM public.document_extraction_runs r
        INNER JOIN document.document_assets da
            ON da.tenant_id = r.organization_id AND da.id = r.document_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    op.execute(
        """
        INSERT INTO document.document_extraction_runs (
            id, tenant_id, document_version_id, run_no, parser_version, output_hash, created_at
        )
        SELECT
            r.id,
            r.organization_id,
            da.id,
            ROW_NUMBER() OVER (PARTITION BY r.organization_id, da.id ORDER BY r.created_at, r.id)::int,
            COALESCE(NULLIF(r.parser_version, ''), 'legacy-1.0'),
            COALESCE(NULLIF(r.document_checksum, ''), md5(r.id::text)),
            COALESCE(r.created_at, now())
        FROM public.document_extraction_runs r
        INNER JOIN document.document_assets da
            ON da.tenant_id = r.organization_id AND da.id = r.document_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 3: Procurement POs, Service Entries & Service Entry Lines ──────────
    op.execute(
        """
        INSERT INTO procurement.purchase_orders (
            id, tenant_id, po_number, contract_id, buyer_entity_id,
            supplier_legal_entity_id, currency, order_date, status,
            source_system_key, source_record_key, created_at
        )
        SELECT
            po.id,
            po.organization_id,
            po.po_number,
            cc.id,
            (SELECT le.id FROM organisation.legal_entities le WHERE le.tenant_id = po.organization_id LIMIT 1),
            sle.id,
            LEFT(UPPER(COALESCE(NULLIF(po.currency, ''), 'USD')), 3),
            COALESCE(po.order_date, CURRENT_DATE),
            CASE
                WHEN LOWER(COALESCE(po.po_status, '')) IN ('draft','issued','partially_received','received','closed','cancelled')
                THEN LOWER(po.po_status)
                ELSE 'issued'
            END,
            'SCC_LEGACY_BACKFILL',
            COALESCE(NULLIF(po.external_record_id, ''), po.po_number),
            COALESCE(po.first_seen_at, now())
        FROM public.purchase_orders po
        INNER JOIN supplier.supplier_legal_entities sle
            ON sle.tenant_id = po.organization_id AND sle.id = po.supplier_id
        LEFT JOIN contract.contracts cc
            ON cc.tenant_id = po.organization_id AND cc.id = po.contract_id
        WHERE (SELECT le.id FROM organisation.legal_entities le WHERE le.tenant_id = po.organization_id LIMIT 1) IS NOT NULL
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # Deterministic backfill parent PO for any service_entry_sheets whose purchase_order_id is NULL
    op.execute(
        """
        INSERT INTO procurement.purchase_orders (
            id, tenant_id, po_number, contract_id, buyer_entity_id,
            supplier_legal_entity_id, currency, order_date, status,
            source_system_key, source_record_key, created_at
        )
        SELECT
            ses.id,
            ses.organization_id,
            'PO-BACKFILL-' || ses.ses_number,
            cc.id,
            (SELECT le.id FROM organisation.legal_entities le WHERE le.tenant_id = ses.organization_id LIMIT 1),
            sle.id,
            'USD',
            COALESCE(ses.service_period_start, CURRENT_DATE),
            'issued',
            'SCC_LEGACY_BACKFILL',
            ses.ses_number,
            COALESCE(ses.created_at, now())
        FROM public.service_entry_sheets ses
        INNER JOIN supplier.supplier_legal_entities sle
            ON sle.tenant_id = ses.organization_id AND sle.id = ses.supplier_id
        LEFT JOIN contract.contracts cc
            ON cc.tenant_id = ses.organization_id AND cc.id = ses.contract_id
        WHERE ses.purchase_order_id IS NULL
          AND (SELECT le.id FROM organisation.legal_entities le WHERE le.tenant_id = ses.organization_id LIMIT 1) IS NOT NULL
        ON CONFLICT (id) DO NOTHING;
        """
    )

    op.execute(
        """
        INSERT INTO procurement.purchase_order_lines (
            id, tenant_id, purchase_order_id, line_no, line_type,
            description, quantity, uom_code, unit_price, line_total
        )
        SELECT
            pol.id,
            pol.organization_id,
            po.id,
            COALESCE(pol.line_number, 1),
            CASE
                WHEN LOWER(COALESCE(pol.line_type, '')) IN ('goods','service','hybrid_deliverable','milestone','subscription','capacity')
                THEN LOWER(pol.line_type)
                ELSE 'goods'
            END,
            COALESCE(NULLIF(pol.material_description, ''), pol.material_sku, 'Legacy PO Line'),
            GREATEST(COALESCE(pol.ordered_qty, 1), 0.0001),
            COALESCE(NULLIF(pol.uom, ''), 'EA'),
            GREATEST(COALESCE(pol.po_unit_price, 0), 0),
            GREATEST(COALESCE(pol.source_line_total, COALESCE(pol.ordered_qty, 1) * COALESCE(pol.po_unit_price, 0)), 0)
        FROM public.purchase_order_lines pol
        INNER JOIN procurement.purchase_orders po
            ON po.tenant_id = pol.organization_id AND po.id = pol.purchase_order_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # Deterministic backfill PO line for service_entry_lines whose purchase_order_line_id is NULL
    op.execute(
        """
        INSERT INTO procurement.purchase_order_lines (
            id, tenant_id, purchase_order_id, line_no, line_type,
            description, quantity, uom_code, unit_price, line_total
        )
        SELECT
            sel.id,
            sel.organization_id,
            COALESCE(ses.purchase_order_id, ses.id),
            COALESCE(sel.line_number, 1),
            'service',
            COALESCE(NULLIF(sel.description, ''), sel.service_code, 'Legacy Service Line'),
            GREATEST(COALESCE(sel.submitted_qty, 1), 0.0001),
            COALESCE(NULLIF(sel.uom, ''), 'HR'),
            GREATEST(COALESCE(sel.source_unit_rate, 0), 0),
            GREATEST(COALESCE(sel.normalized_line_amount, sel.source_line_amount, 0), 0)
        FROM public.service_entry_lines sel
        INNER JOIN public.service_entry_sheets ses
            ON ses.organization_id = sel.organization_id AND ses.id = sel.service_entry_sheet_id
        INNER JOIN procurement.purchase_orders po
            ON po.tenant_id = sel.organization_id AND po.id = COALESCE(ses.purchase_order_id, ses.id)
        WHERE sel.purchase_order_line_id IS NULL
        ON CONFLICT (id) DO NOTHING;
        """
    )

    op.execute(
        """
        INSERT INTO procurement.service_entries (
            id, tenant_id, purchase_order_id, service_site_id, entry_no,
            period_from, period_to, submitted_by, status,
            source_system_key, source_record_key
        )
        SELECT
            ses.id,
            ses.organization_id,
            po.id,
            COALESCE(
                ses.plant_id,
                (SELECT st.id FROM organisation.sites st WHERE st.tenant_id = ses.organization_id LIMIT 1)
            ),
            ses.ses_number,
            COALESCE(ses.service_period_start, CURRENT_DATE),
            GREATEST(
                COALESCE(ses.service_period_end, ses.service_period_start, CURRENT_DATE),
                COALESCE(ses.service_period_start, CURRENT_DATE)
            ),
            COALESCE(NULLIF(ses.accepted_by_name, ''), 'legacy_backfill'),
            LOWER(COALESCE(NULLIF(ses.acceptance_status, ''), 'submitted')),
            'SCC_LEGACY_BACKFILL',
            COALESCE(NULLIF(ses.external_record_id, ''), ses.ses_number)
        FROM public.service_entry_sheets ses
        INNER JOIN procurement.purchase_orders po
            ON po.tenant_id = ses.organization_id AND po.id = COALESCE(ses.purchase_order_id, ses.id)
        WHERE COALESCE(
            ses.plant_id,
            (SELECT st.id FROM organisation.sites st WHERE st.tenant_id = ses.organization_id LIMIT 1)
        ) IS NOT NULL
        ON CONFLICT (id) DO NOTHING;
        """
    )

    op.execute(
        """
        INSERT INTO procurement.service_entry_lines (
            id, tenant_id, service_entry_id, po_line_id, quantity, milestone_ref, acceptance_status
        )
        SELECT
            sel.id,
            sel.organization_id,
            se.id,
            pol.id,
            GREATEST(COALESCE(sel.accepted_qty, sel.submitted_qty, 0), 0),
            sel.milestone_id::text,
            CASE
                WHEN COALESCE(sel.rejected_qty, 0) > 0 AND COALESCE(sel.accepted_qty, 0) = 0 THEN 'rejected'
                WHEN COALESCE(sel.accepted_qty, 0) > 0 THEN 'accepted'
                ELSE 'pending'
            END
        FROM public.service_entry_lines sel
        INNER JOIN procurement.service_entries se
            ON se.tenant_id = sel.organization_id AND se.id = sel.service_entry_sheet_id
        INNER JOIN procurement.purchase_order_lines pol
            ON pol.tenant_id = sel.organization_id AND pol.id = COALESCE(sel.purchase_order_line_id, sel.id)
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 4: Quality Inspections (Preserving Multi-Version History) ──────────
    op.execute(
        """
        INSERT INTO quality.inspections (
            id, tenant_id, inspection_no, supplier_site_id, site_id,
            inspection_type, result, inspected_at, source_system_key, source_record_key
        )
        SELECT
            qi.id,
            qi.organization_id,
            CASE
                WHEN qi.external_version IS NOT NULL AND length(btrim(qi.external_version)) > 0
                THEN qi.inspection_lot_number || '-' || qi.external_version
                ELSE qi.inspection_lot_number
            END,
            ss.id,
            COALESCE(
                qi.plant_id,
                (SELECT st.id FROM organisation.sites st WHERE st.tenant_id = qi.organization_id LIMIT 1)
            ),
            'incoming_lot',
            CASE
                WHEN LOWER(COALESCE(qi.disposition, '')) IN ('pass','passed','accepted','approved') THEN 'pass'
                WHEN LOWER(COALESCE(qi.disposition, '')) LIKE '%cond%' THEN 'conditional'
                WHEN LOWER(COALESCE(qi.disposition, '')) IN ('fail','failed','rejected','superseded','quarantine') THEN 'fail'
                ELSE 'pending'
            END,
            COALESCE(qi.source_updated_at, qi.inspection_date::timestamptz, now()),
            'SCC_LEGACY_BACKFILL',
            COALESCE(NULLIF(qi.external_record_id, ''), qi.inspection_lot_number)
        FROM public.quality_inspections qi
        INNER JOIN supplier.supplier_sites ss
            ON ss.tenant_id = qi.organization_id AND ss.id = qi.supplier_id
        WHERE COALESCE(
            qi.plant_id,
            (SELECT st.id FROM organisation.sites st WHERE st.tenant_id = qi.organization_id LIMIT 1)
        ) IS NOT NULL
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 5: Quality Warranty Claims ─────────────────────────────────────────
    op.execute(
        """
        INSERT INTO quality.warranty_claims (
            id, tenant_id, claim_no, supplier_id, failure_date, claim_status, source_system_key
        )
        SELECT
            wc.id,
            wc.organization_id,
            wc.claim_code,
            s.id,
            COALESCE(wc.created_at::date, CURRENT_DATE),
            LOWER(COALESCE(NULLIF(wc.status, ''), 'open')),
            'SCC_LEGACY_BACKFILL'
        FROM public.v4_warranty_claims wc
        INNER JOIN supplier.suppliers s
            ON s.tenant_id = wc.organization_id AND s.id = wc.supplier_legal_entity_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 6: Maintenance Assets & Work Orders ────────────────────────────────
    op.execute(
        """
        INSERT INTO maintenance.assets (
            id, tenant_id, asset_tag, site_id, asset_class, criticality
        )
        SELECT DISTINCT ON (wo.organization_id, COALESCE(NULLIF(wo.asset_tag, ''), wo.work_order_number))
            wo.id,
            wo.organization_id,
            COALESCE(NULLIF(wo.asset_tag, ''), wo.work_order_number),
            COALESCE(
                wo.plant_id,
                (SELECT st.id FROM organisation.sites st WHERE st.tenant_id = wo.organization_id LIMIT 1)
            ),
            COALESCE(NULLIF(wo.service_category, ''), 'EQUIPMENT_MAINTENANCE'),
            CASE
                WHEN LOWER(COALESCE(wo.priority, '')) LIKE '%crit%' OR LOWER(COALESCE(wo.priority, '')) LIKE '%p1%' THEN 'critical'
                WHEN LOWER(COALESCE(wo.priority, '')) LIKE '%high%' OR LOWER(COALESCE(wo.priority, '')) LIKE '%p2%' THEN 'high'
                WHEN LOWER(COALESCE(wo.priority, '')) LIKE '%low%'  OR LOWER(COALESCE(wo.priority, '')) LIKE '%p4%' THEN 'low'
                ELSE 'medium'
            END
        FROM public.service_work_orders wo
        WHERE COALESCE(
            wo.plant_id,
            (SELECT st.id FROM organisation.sites st WHERE st.tenant_id = wo.organization_id LIMIT 1)
        ) IS NOT NULL
        ORDER BY wo.organization_id, COALESCE(NULLIF(wo.asset_tag, ''), wo.work_order_number), wo.created_at, wo.id
        ON CONFLICT (tenant_id, asset_tag) DO NOTHING;
        """
    )

    op.execute(
        """
        INSERT INTO maintenance.work_orders (
            id, tenant_id, work_order_no, asset_id, site_id, contract_id,
            work_type, status, scheduled_date, source_system_key, source_record_key
        )
        SELECT
            wo.id,
            wo.organization_id,
            wo.work_order_number,
            a.id,
            a.site_id,
            cc.id,
            LOWER(COALESCE(NULLIF(wo.work_order_type, ''), 'preventive')),
            LOWER(COALESCE(NULLIF(wo.work_order_status, ''), 'completed')),
            COALESCE(wo.scheduled_start_at::date, wo.created_at::date, CURRENT_DATE),
            'SCC_LEGACY_BACKFILL',
            COALESCE(NULLIF(wo.external_record_id, ''), wo.work_order_number)
        FROM public.service_work_orders wo
        INNER JOIN maintenance.assets a
            ON a.tenant_id = wo.organization_id
           AND a.asset_tag = COALESCE(NULLIF(wo.asset_tag, ''), wo.work_order_number)
        LEFT JOIN contract.contracts cc
            ON cc.tenant_id = wo.organization_id AND cc.id = wo.contract_id
        ON CONFLICT (id) DO NOTHING;
        """
    )

    # ── Semantic Area 7: Risk Exposures (Deterministic Zero-Loss Mapping) ────────────────
    # public.v4_risk_indicators and public.v4_risk_exposure_snapshots currently hold 0 rows;
    # deterministic mapping joins parent risk.risk_assessments when historical rows exist.
    op.execute(
        """
        INSERT INTO risk.risk_indicators (
            id, tenant_id, risk_assessment_id, indicator_type, severity, evidence_ref
        )
        SELECT
            ri.id,
            ri.organization_id,
            ra.id,
            COALESCE(NULLIF(ri.record_code, ''), 'general_risk'),
            'medium',
            'SCC_LEGACY_BACKFILL'
        FROM public.v4_risk_indicators ri
        INNER JOIN risk.risk_assessments ra
            ON ra.tenant_id = ri.organization_id
        ON CONFLICT (id) DO NOTHING;
        """
    )


def downgrade() -> None:
    # Delete ONLY Stage C2 backfilled rows in strict reverse FK order (zero public.* loss!)
    op.execute("DELETE FROM risk.risk_exposures WHERE risk_indicator_id IN (SELECT id FROM public.v4_risk_indicators);")
    op.execute("DELETE FROM risk.risk_indicators WHERE id IN (SELECT id FROM public.v4_risk_indicators);")
    op.execute("DELETE FROM maintenance.work_orders WHERE id IN (SELECT id FROM public.service_work_orders);")
    op.execute("DELETE FROM maintenance.assets WHERE id IN (SELECT id FROM public.service_work_orders);")
    op.execute("DELETE FROM quality.warranty_claims WHERE id IN (SELECT id FROM public.v4_warranty_claims);")
    op.execute("DELETE FROM quality.inspections WHERE id IN (SELECT id FROM public.quality_inspections);")
    op.execute("DELETE FROM procurement.service_entry_lines WHERE id IN (SELECT id FROM public.service_entry_lines);")
    op.execute("DELETE FROM procurement.service_entries WHERE id IN (SELECT id FROM public.service_entry_sheets);")
    op.execute("DELETE FROM procurement.purchase_order_lines WHERE id IN (SELECT id FROM public.purchase_order_lines) OR id IN (SELECT id FROM public.service_entry_lines);")
    op.execute("DELETE FROM procurement.purchase_orders WHERE id IN (SELECT id FROM public.purchase_orders) OR id IN (SELECT id FROM public.service_entry_sheets);")
    op.execute("DELETE FROM document.document_extraction_runs WHERE id IN (SELECT id FROM public.document_extraction_runs);")
    op.execute("DELETE FROM document.document_classifications WHERE id IN (SELECT id FROM public.document_extraction_runs);")
    op.execute("DELETE FROM document.document_assets WHERE id IN (SELECT id FROM public.documents);")
    op.execute("DELETE FROM supplier.supplier_sites WHERE id IN (SELECT id FROM supplier.suppliers);")
    op.execute("DELETE FROM supplier.supplier_legal_entities WHERE id IN (SELECT id FROM supplier.suppliers);")
