--
-- PostgreSQL database dump
--


-- Dumped from database version 18.7
-- Dumped by pg_dump version 18.7

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: _scc_assert_lifecycle_tenant_context(uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public._scc_assert_lifecycle_tenant_context(p_organization_id uuid) RETURNS date
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_ctx_org_text text;
            v_ctx_org uuid;
            v_org_tz text;
        BEGIN
            IF p_organization_id IS NULL THEN
                RAISE EXCEPTION 'organization_id is required for lifecycle operation'
                    USING ERRCODE = '42501';
            END IF;

            v_ctx_org_text := NULLIF(pg_catalog.current_setting('app.current_org_id', true), '');
            IF v_ctx_org_text IS NULL THEN
                RAISE EXCEPTION 'tenant context app.current_org_id must be set before lifecycle operations'
                    USING ERRCODE = '42501';
            END IF;

            BEGIN
                v_ctx_org := v_ctx_org_text::uuid;
            EXCEPTION WHEN invalid_text_representation THEN
                RAISE EXCEPTION 'invalid app.current_org_id tenant context'
                    USING ERRCODE = '42501';
            END;

            IF v_ctx_org <> p_organization_id THEN
                RAISE EXCEPTION 'cross-tenant lifecycle operation denied (context %, target %)',
                    v_ctx_org, p_organization_id
                    USING ERRCODE = '42501';
            END IF;

            SELECT default_timezone
            INTO v_org_tz
            FROM public.organizations
            WHERE id = p_organization_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'organization % not found', p_organization_id
                    USING ERRCODE = '42501';
            END IF;

            RETURN (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(v_org_tz, ''), 'America/Chicago'))::date;
        END;
        $$;


--
-- Name: _scc_validate_executed_document(uuid, uuid, uuid, uuid, uuid, text); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public._scc_validate_executed_document(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_originating_amendment_id uuid, p_document_id uuid, p_expected_sha256 text) RETURNS text
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $_$
        DECLARE
            v_doc record;
            v_doc_sha text;
        BEGIN
            IF p_document_id IS NULL THEN
                RAISE EXCEPTION 'executed_document_id must not be NULL'
                    USING ERRCODE = '55000';
            END IF;

            SELECT
                id,
                organization_id,
                contract_id,
                contract_version_id,
                contract_amendment_id,
                document_role,
                sha256_digest
            INTO v_doc
            FROM public.documents
            WHERE id = p_document_id
              AND organization_id = p_organization_id;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'executed document % not found in organization %',
                    p_document_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.contract_id IS NOT NULL AND v_doc.contract_id <> p_contract_id THEN
                RAISE EXCEPTION 'executed document % belongs to a different contract (%)',
                    p_document_id, v_doc.contract_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.contract_version_id IS NOT NULL AND v_doc.contract_version_id <> p_version_id THEN
                RAISE EXCEPTION 'executed document % is bound to a different contract version (%)',
                    p_document_id, v_doc.contract_version_id
                    USING ERRCODE = '55000';
            END IF;

            IF p_originating_amendment_id IS NOT NULL
               AND v_doc.contract_amendment_id IS NOT NULL
               AND v_doc.contract_amendment_id <> p_originating_amendment_id THEN
                RAISE EXCEPTION 'executed document % belongs to a different contract amendment (%)',
                    p_document_id, v_doc.contract_amendment_id
                    USING ERRCODE = '55000';
            END IF;

            IF NOT COALESCE(
                (v_doc.contract_id IS NOT NULL AND v_doc.contract_id = p_contract_id)
                OR (v_doc.contract_version_id IS NOT NULL AND v_doc.contract_version_id = p_version_id)
                OR (
                    p_originating_amendment_id IS NOT NULL
                    AND v_doc.contract_amendment_id IS NOT NULL
                    AND v_doc.contract_amendment_id = p_originating_amendment_id
                ),
                FALSE
            ) THEN
                RAISE EXCEPTION 'executed document % lacks contract, version, or amendment context',
                    p_document_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.document_role NOT IN (
                'EXECUTED_CONTRACT',
                'EXECUTED_AMENDMENT',
                'SIGNATURE_CERTIFICATE'
            ) THEN
                RAISE EXCEPTION 'document % role % is not an approved executed contract evidence role',
                    p_document_id, v_doc.document_role
                    USING ERRCODE = '55000';
            END IF;

            IF v_doc.sha256_digest IS NULL OR v_doc.sha256_digest !~ '^[0-9a-fA-F]{64}$' THEN
                RAISE EXCEPTION 'executed document % lacks a valid 64-character SHA-256 digest',
                    p_document_id
                    USING ERRCODE = '55000';
            END IF;

            v_doc_sha := pg_catalog.lower(v_doc.sha256_digest);

            IF p_expected_sha256 IS NOT NULL AND pg_catalog.lower(p_expected_sha256) <> v_doc_sha THEN
                RAISE EXCEPTION 'executed_document_sha256 mismatch against validated document % digest',
                    p_document_id
                    USING ERRCODE = '55000';
            END IF;

            RETURN v_doc_sha;
        END;
        $_$;


--
-- Name: prevent_audit_log_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_audit_log_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
            BEGIN
                RAISE EXCEPTION 'audit_logs is append-only: % operations are prohibited', TG_OP
                    USING ERRCODE = '55000';
            END;
            $$;


--
-- Name: prevent_ck_append_only_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_ck_append_only_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is strictly append-only; % operations are prohibited.', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '42501';
        END;
        $$;


--
-- Name: prevent_contract_version_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_contract_version_mutation() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_op text;
            v_org_tz text;
            v_business_date date;
            status_changed boolean;
            is_current_changed boolean;
            effective_to_changed boolean;
            exec_doc_changed boolean;
            exec_sha_changed boolean;
            exec_at_changed boolean;
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'contract_versions is immutable: DELETE operations are prohibited'
                    USING ERRCODE = '55000';
            END IF;

            IF current_user <> 'scc_lifecycle_owner' THEN
                RAISE EXCEPTION 'direct UPDATE on contract_versions is denied for role %; use authorized lifecycle functions',
                    current_user
                    USING ERRCODE = '42501';
            END IF;

            v_op := NULLIF(pg_catalog.current_setting('scc.cv_op_context', true), '');
            IF v_op IS NULL OR v_op NOT IN ('ATTACH_DOC', 'ACTIVATE', 'SUPERSEDE', 'TERMINATE') THEN
                RAISE EXCEPTION 'contract_versions update rejected outside authorized lifecycle boundary'
                    USING ERRCODE = '42501';
            END IF;

            -- 1. All historical identity, sequencing, term snapshots & provenance are strictly immutable
            IF (
                NEW.id IS DISTINCT FROM OLD.id OR
                NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                NEW.contract_id IS DISTINCT FROM OLD.contract_id OR
                NEW.sequence_number IS DISTINCT FROM OLD.sequence_number OR
                NEW.version_number IS DISTINCT FROM OLD.version_number OR
                NEW.amendment_code IS DISTINCT FROM OLD.amendment_code OR
                NEW.version_kind IS DISTINCT FROM OLD.version_kind OR
                NEW.supersedes_version_id IS DISTINCT FROM OLD.supersedes_version_id OR
                NEW.originating_amendment_id IS DISTINCT FROM OLD.originating_amendment_id OR
                NEW.title IS DISTINCT FROM OLD.title OR
                NEW.status IS DISTINCT FROM OLD.status OR
                NEW.effective_from IS DISTINCT FROM OLD.effective_from OR
                NEW.commercial_delta IS DISTINCT FROM OLD.commercial_delta OR
                NEW.clause_summary IS DISTINCT FROM OLD.clause_summary OR
                NEW.legal_approver IS DISTINCT FROM OLD.legal_approver OR
                NEW.modified_clauses IS DISTINCT FROM OLD.modified_clauses OR
                NEW.currency IS DISTINCT FROM OLD.currency OR
                NEW.total_contract_value_snapshot IS DISTINCT FROM OLD.total_contract_value_snapshot OR
                NEW.payment_terms_snapshot IS DISTINCT FROM OLD.payment_terms_snapshot OR
                NEW.covered_plants_snapshot IS DISTINCT FROM OLD.covered_plants_snapshot OR
                NEW.price_schedule_snapshot IS DISTINCT FROM OLD.price_schedule_snapshot OR
                NEW.sla_terms_snapshot IS DISTINCT FROM OLD.sla_terms_snapshot OR
                NEW.header_terms_snapshot IS DISTINCT FROM OLD.header_terms_snapshot OR
                NEW.obligations_snapshot IS DISTINCT FROM OLD.obligations_snapshot OR
                NEW.snapshot_provenance IS DISTINCT FROM OLD.snapshot_provenance OR
                NEW.record_origin IS DISTINCT FROM OLD.record_origin OR
                NEW.source_system_id IS DISTINCT FROM OLD.source_system_id OR
                NEW.external_record_id IS DISTINCT FROM OLD.external_record_id OR
                NEW.external_version IS DISTINCT FROM OLD.external_version OR
                NEW.source_updated_at IS DISTINCT FROM OLD.source_updated_at OR
                NEW.source_payload_sha256 IS DISTINCT FROM OLD.source_payload_sha256 OR
                NEW.ingested_event_id IS DISTINCT FROM OLD.ingested_event_id OR
                NEW.created_by_id IS DISTINCT FROM OLD.created_by_id OR
                NEW.created_at IS DISTINCT FROM OLD.created_at
            ) THEN
                RAISE EXCEPTION 'contract_versions snapshot terms, sequence, and provenance fields are immutable'
                    USING ERRCODE = '55000';
            END IF;

            status_changed := (NEW.version_status IS DISTINCT FROM OLD.version_status);
            is_current_changed := (NEW.is_current IS DISTINCT FROM OLD.is_current);
            effective_to_changed := (NEW.effective_to IS DISTINCT FROM OLD.effective_to);
            exec_doc_changed := (NEW.executed_document_id IS DISTINCT FROM OLD.executed_document_id);
            exec_sha_changed := (NEW.executed_document_sha256 IS DISTINCT FROM OLD.executed_document_sha256);
            exec_at_changed := (NEW.executed_at IS DISTINCT FROM OLD.executed_at);

            -- 2. Executed document & checksum one-way atomic attachment
            IF v_op = 'ATTACH_DOC' THEN
                IF status_changed OR is_current_changed OR effective_to_changed THEN
                    RAISE EXCEPTION 'ATTACH_DOC cannot mutate version_status, is_current, or effective_to'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.executed_document_id IS NOT NULL THEN
                    RAISE EXCEPTION 'executed_document_id on contract_versions cannot be replaced or removed'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.executed_document_id IS NULL OR NEW.executed_document_sha256 IS NULL OR NEW.executed_at IS NULL THEN
                    RAISE EXCEPTION 'ATTACH_DOC requires non-null executed_document_id, executed_document_sha256, and executed_at'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.executed_at IS NOT NULL AND exec_at_changed THEN
                    RAISE EXCEPTION 'existing executed_at on contract_versions is immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END IF;

            IF exec_doc_changed OR exec_sha_changed OR exec_at_changed THEN
                RAISE EXCEPTION 'executed document fields may only be populated via scc_attach_contract_version_document'
                    USING ERRCODE = '55000';
            END IF;

            -- 3. Closed effective_to cannot be reopened/altered; closing MUST couple to SUPERSEDED/TERMINATED
            IF effective_to_changed THEN
                IF OLD.effective_to IS NOT NULL THEN
                    RAISE EXCEPTION 'closed effective_to on contract_versions cannot be reopened or changed'
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.effective_to < OLD.effective_from THEN
                    RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)', NEW.effective_to, OLD.effective_from
                        USING ERRCODE = '55000';
                END IF;
                IF NEW.version_status NOT IN ('SUPERSEDED', 'TERMINATED') THEN
                    RAISE EXCEPTION 'effective_to cannot be closed while leaving version_status=%', NEW.version_status
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            -- 4. Validate controlled state transitions & operation alignment
            IF NOT status_changed THEN
                RAISE EXCEPTION 'lifecycle operation % requires valid version_status transition', v_op
                    USING ERRCODE = '55000';
            END IF;

            IF v_op = 'ACTIVATE' THEN
                IF NOT (
                    OLD.version_status = 'SCHEDULED' AND NEW.version_status = 'EFFECTIVE'
                    AND OLD.is_current = FALSE AND NEW.is_current = TRUE
                ) THEN
                    RAISE EXCEPTION 'invalid ACTIVATE transition (%/% -> %/%)',
                        OLD.version_status, OLD.is_current, NEW.version_status, NEW.is_current
                        USING ERRCODE = '55000';
                END IF;
                SELECT default_timezone INTO v_org_tz
                FROM public.organizations
                WHERE id = OLD.organization_id;
                v_business_date := (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(v_org_tz, ''), 'America/Chicago'))::date;
                IF OLD.effective_from > v_business_date THEN
                    RAISE EXCEPTION 'cannot activate scheduled version prior to effective_from (%) on business date (%)',
                        OLD.effective_from, v_business_date
                        USING ERRCODE = '55000';
                END IF;
            ELSIF v_op = 'SUPERSEDE' THEN
                IF NOT (
                    OLD.version_status = 'EFFECTIVE' AND NEW.version_status = 'SUPERSEDED'
                    AND NEW.is_current = FALSE AND NEW.effective_to IS NOT NULL
                ) THEN
                    RAISE EXCEPTION 'invalid SUPERSEDE transition (% -> %, is_current=%, effective_to=%)',
                        OLD.version_status, NEW.version_status, NEW.is_current, NEW.effective_to
                        USING ERRCODE = '55000';
                END IF;
            ELSIF v_op = 'TERMINATE' THEN
                IF NOT (
                    OLD.version_status IN ('SCHEDULED', 'EFFECTIVE') AND NEW.version_status = 'TERMINATED'
                    AND NEW.is_current = FALSE AND NEW.effective_to IS NOT NULL
                ) THEN
                    RAISE EXCEPTION 'invalid TERMINATE transition (% -> %, is_current=%, effective_to=%)',
                        OLD.version_status, NEW.version_status, NEW.is_current, NEW.effective_to
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.version_status = 'SCHEDULED' AND NEW.effective_to <> OLD.effective_from THEN
                    RAISE EXCEPTION 'scheduled cancellation must close effective_to (%) equal to effective_from (%)',
                        NEW.effective_to, OLD.effective_from
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;


--
-- Name: prevent_corr_append_only_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_corr_append_only_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is strictly append-only; % operations are prohibited.', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '42501';
        END;
        $$;


--
-- Name: prevent_doc_correction_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_doc_correction_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'document_fact_corrections is append-only: DELETE operations are prohibited'
                        USING ERRCODE = '55000';
                END IF;
                IF OLD.approval_status <> 'PENDING_APPROVAL' THEN
                    RAISE EXCEPTION 'document_fact_corrections is immutable once approval decision is finalized'
                        USING ERRCODE = '55000';
                END IF;
                IF (
                    NEW.id IS DISTINCT FROM OLD.id OR
                    NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                    NEW.extraction_run_id IS DISTINCT FROM OLD.extraction_run_id OR
                    NEW.fact_id IS DISTINCT FROM OLD.fact_id OR
                    NEW.document_id IS DISTINCT FROM OLD.document_id OR
                    NEW.field_name IS DISTINCT FROM OLD.field_name OR
                    NEW.original_value IS DISTINCT FROM OLD.original_value OR
                    NEW.corrected_value IS DISTINCT FROM OLD.corrected_value OR
                    NEW.reviewer_id IS DISTINCT FROM OLD.reviewer_id OR
                    NEW.reviewer_name IS DISTINCT FROM OLD.reviewer_name OR
                    NEW.reviewer_role IS DISTINCT FROM OLD.reviewer_role OR
                    NEW.reason IS DISTINCT FROM OLD.reason OR
                    NEW.submitted_at IS DISTINCT FROM OLD.submitted_at OR
                    NEW.audit_reference IS DISTINCT FROM OLD.audit_reference
                ) THEN
                    RAISE EXCEPTION 'document_fact_corrections submission payload is immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END;
            $$;


--
-- Name: prevent_doc_fact_original_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_doc_fact_original_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'document_extracted_facts is append-only: DELETE operations are prohibited'
                        USING ERRCODE = '55000';
                END IF;
                IF (
                    NEW.id IS DISTINCT FROM OLD.id OR
                    NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                    NEW.extraction_run_id IS DISTINCT FROM OLD.extraction_run_id OR
                    NEW.document_id IS DISTINCT FROM OLD.document_id OR
                    NEW.field_name IS DISTINCT FROM OLD.field_name OR
                    NEW.original_extracted_value IS DISTINCT FROM OLD.original_extracted_value OR
                    NEW.original_normalized_value IS DISTINCT FROM OLD.original_normalized_value OR
                    NEW.data_type IS DISTINCT FROM OLD.data_type OR
                    NEW.confidence IS DISTINCT FROM OLD.confidence OR
                    NEW.extraction_status IS DISTINCT FROM OLD.extraction_status OR
                    NEW.evidence_reference IS DISTINCT FROM OLD.evidence_reference OR
                    NEW.created_at IS DISTINCT FROM OLD.created_at
                ) THEN
                    RAISE EXCEPTION 'document_extracted_facts original AI values and evidence_reference are immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END;
            $$;


--
-- Name: prevent_doc_review_decision_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_doc_review_decision_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
            BEGIN
                RAISE EXCEPTION 'document_review_decisions is strictly append-only: % prohibited', TG_OP
                    USING ERRCODE = '55000';
            END;
            $$;


--
-- Name: prevent_ing_append_only_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_ing_append_only_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is strictly append-only; % operations are prohibited.', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '42501';
        END;
        $$;


--
-- Name: prevent_ingestion_event_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_ingestion_event_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
            BEGIN
                IF TG_OP = 'DELETE' THEN
                    RAISE EXCEPTION 'ingestion_events is append-only: DELETE operations are prohibited'
                        USING ERRCODE = '55000';
                END IF;
                IF (
                    NEW.id IS DISTINCT FROM OLD.id OR
                    NEW.organization_id IS DISTINCT FROM OLD.organization_id OR
                    NEW.source_system_id IS DISTINCT FROM OLD.source_system_id OR
                    NEW.external_event_id IS DISTINCT FROM OLD.external_event_id OR
                    NEW.envelope_schema_version IS DISTINCT FROM OLD.envelope_schema_version OR
                    NEW.trace_id IS DISTINCT FROM OLD.trace_id OR
                    NEW.source_entity_type IS DISTINCT FROM OLD.source_entity_type OR
                    NEW.external_record_id IS DISTINCT FROM OLD.external_record_id OR
                    NEW.external_version IS DISTINCT FROM OLD.external_version OR
                    NEW.event_type IS DISTINCT FROM OLD.event_type OR
                    NEW.payload_sha256 IS DISTINCT FROM OLD.payload_sha256 OR
                    NEW.raw_payload IS DISTINCT FROM OLD.raw_payload OR
                    NEW.source_occurred_at IS DISTINCT FROM OLD.source_occurred_at OR
                    NEW.received_at IS DISTINCT FROM OLD.received_at
                ) THEN
                    RAISE EXCEPTION 'ingestion_events identity and raw payload fields are immutable'
                        USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END;
            $$;


--
-- Name: prevent_v4_version_mutation(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.prevent_v4_version_mutation() RETURNS trigger
    LANGUAGE plpgsql
    AS $$
        BEGIN
            RAISE EXCEPTION 'Table % is immutable/append-only; UPDATE and DELETE are prohibited.', TG_TABLE_NAME;
        END;
        $$;


--
-- Name: scc_activate_scheduled_contract_version(uuid, uuid, uuid); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.scc_activate_scheduled_contract_version(p_organization_id uuid, p_contract_id uuid, p_version_id uuid) RETURNS uuid
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_business_date date;
            v_ver record;
            v_pred record;
            v_current_other uuid;
            v_overlap_id uuid;
        BEGIN
            v_business_date := public._scc_assert_lifecycle_tenant_context(p_organization_id);

            PERFORM 1
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status <> 'SCHEDULED' OR v_ver.is_current IS TRUE THEN
                RAISE EXCEPTION 'only non-current SCHEDULED versions can activate (version % status=%, is_current=%)',
                    p_version_id, v_ver.version_status, v_ver.is_current
                    USING ERRCODE = '55000';
            END IF;

            -- Enforce org business-date gate
            IF v_ver.effective_from > v_business_date THEN
                RAISE EXCEPTION 'cannot activate scheduled version % before effective_from (%) on org business date (%)',
                    p_version_id, v_ver.effective_from, v_business_date
                    USING ERRCODE = '55000';
            END IF;

            -- Enforce execution evidence & timestamp before marking EFFECTIVE
            IF v_ver.executed_document_id IS NULL THEN
                RAISE EXCEPTION 'cannot activate version % without verified executed_document_id',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            PERFORM public._scc_validate_executed_document(
                p_organization_id,
                p_contract_id,
                p_version_id,
                v_ver.originating_amendment_id,
                v_ver.executed_document_id,
                v_ver.executed_document_sha256
            );

            IF v_ver.executed_document_sha256 IS NULL OR v_ver.executed_at IS NULL THEN
                RAISE EXCEPTION 'cannot activate version % without executed_document_sha256 and executed_at',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            -- Single-current & no active EFFECTIVE version invariant
            SELECT id
            INTO v_current_other
            FROM public.contract_versions
            WHERE organization_id = p_organization_id
              AND contract_id = p_contract_id
              AND id <> p_version_id
              AND (is_current = TRUE OR version_status = 'EFFECTIVE')
            LIMIT 1;

            IF v_current_other IS NOT NULL THEN
                RAISE EXCEPTION 'predecessor/active version % must be superseded or terminated before activating %',
                    v_current_other, p_version_id
                    USING ERRCODE = '55000';
            END IF;

            -- Validate declared predecessor closure
            IF v_ver.supersedes_version_id IS NOT NULL THEN
                SELECT id, version_status, is_current, effective_to
                INTO v_pred
                FROM public.contract_versions
                WHERE id = v_ver.supersedes_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;

                IF NOT FOUND THEN
                    RAISE EXCEPTION 'supersedes_version_id % not found on contract %',
                        v_ver.supersedes_version_id, p_contract_id
                        USING ERRCODE = '55000';
                END IF;

                IF v_pred.version_status NOT IN ('SUPERSEDED', 'TERMINATED')
                   OR v_pred.is_current IS TRUE
                   OR v_pred.effective_to IS NULL
                   OR v_pred.effective_to > v_ver.effective_from THEN
                    RAISE EXCEPTION 'predecessor version % must be closed (<= %) and non-current before activating %',
                        v_pred.id, v_ver.effective_from, p_version_id
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            -- Validate half-open interval non-overlap against all non-TERMINATED active/superseded versions
            SELECT other.id
            INTO v_overlap_id
            FROM public.contract_versions other
            WHERE other.organization_id = p_organization_id
              AND other.contract_id = p_contract_id
              AND other.id <> p_version_id
              AND other.version_status IN ('EFFECTIVE', 'SUPERSEDED')
              AND (other.effective_to IS NULL OR v_ver.effective_from < other.effective_to)
              AND (v_ver.effective_to IS NULL OR other.effective_from < v_ver.effective_to)
            LIMIT 1;

            IF v_overlap_id IS NOT NULL THEN
                RAISE EXCEPTION 'activating version % [%, %) overlaps existing version %',
                    p_version_id, v_ver.effective_from, v_ver.effective_to, v_overlap_id
                    USING ERRCODE = '55000';
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'ACTIVATE', true);
                UPDATE public.contract_versions
                SET version_status = 'EFFECTIVE',
                    is_current = TRUE
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            UPDATE public.contracts
            SET current_version_id = p_version_id,
                updated_at = pg_catalog.clock_timestamp()
            WHERE id = p_contract_id AND organization_id = p_organization_id;

            RETURN p_version_id;
        END;
        $$;


--
-- Name: scc_attach_contract_version_document(uuid, uuid, uuid, uuid, timestamp with time zone); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.scc_attach_contract_version_document(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_document_id uuid, p_executed_at timestamp with time zone DEFAULT NULL::timestamp with time zone) RETURNS uuid
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_ver record;
            v_sha text;
            v_amd_exec_at timestamptz;
            v_eff_exec_at timestamptz;
        BEGIN
            PERFORM public._scc_assert_lifecycle_tenant_context(p_organization_id);

            PERFORM 1
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status NOT IN ('SCHEDULED', 'EFFECTIVE') THEN
                RAISE EXCEPTION 'cannot attach executed document to % version %',
                    v_ver.version_status, p_version_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.executed_document_id IS NOT NULL THEN
                RAISE EXCEPTION 'executed_document_id is already set on contract version % and cannot be replaced',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            v_sha := public._scc_validate_executed_document(
                p_organization_id,
                p_contract_id,
                p_version_id,
                v_ver.originating_amendment_id,
                p_document_id,
                v_ver.executed_document_sha256
            );

            IF v_ver.originating_amendment_id IS NOT NULL THEN
                SELECT executed_at
                INTO v_amd_exec_at
                FROM public.contract_amendments
                WHERE id = v_ver.originating_amendment_id
                  AND organization_id = p_organization_id;
            END IF;

            IF v_ver.executed_at IS NOT NULL THEN
                IF p_executed_at IS NOT NULL AND p_executed_at <> v_ver.executed_at THEN
                    RAISE EXCEPTION 'executed_at already captured on version % and cannot be overwritten',
                        p_version_id
                        USING ERRCODE = '55000';
                END IF;
                v_eff_exec_at := v_ver.executed_at;
            ELSE
                v_eff_exec_at := COALESCE(p_executed_at, v_amd_exec_at);
            END IF;

            IF v_eff_exec_at IS NULL THEN
                RAISE EXCEPTION 'executed_at timestamp is required when attaching an executed document to version %',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'ATTACH_DOC', true);
                UPDATE public.contract_versions
                SET executed_document_id = p_document_id,
                    executed_document_sha256 = v_sha,
                    executed_at = v_eff_exec_at
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            RETURN p_version_id;
        END;
        $$;


--
-- Name: scc_supersede_contract_version(uuid, uuid, uuid, date); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.scc_supersede_contract_version(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_effective_to date) RETURNS uuid
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_ctr record;
            v_ver record;
            v_closing_date date;
            v_overlap_id uuid;
        BEGIN
            PERFORM public._scc_assert_lifecycle_tenant_context(p_organization_id);

            SELECT id, current_version_id
            INTO v_ctr
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status <> 'EFFECTIVE' THEN
                RAISE EXCEPTION 'only EFFECTIVE versions can be superseded (version % is %)',
                    p_version_id, v_ver.version_status
                    USING ERRCODE = '55000';
            END IF;

            IF p_effective_to IS NULL THEN
                RAISE EXCEPTION 'p_effective_to closing date is required when superseding version %',
                    p_version_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.effective_to IS NOT NULL AND p_effective_to <> v_ver.effective_to THEN
                RAISE EXCEPTION 'closed effective_to (%) on version % cannot be changed to %',
                    v_ver.effective_to, p_version_id, p_effective_to
                    USING ERRCODE = '55000';
            END IF;

            v_closing_date := COALESCE(v_ver.effective_to, p_effective_to);

            IF v_closing_date < v_ver.effective_from THEN
                RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)',
                    v_closing_date, v_ver.effective_from
                    USING ERRCODE = '55000';
            END IF;

            -- Validate half-open interval [effective_from, v_closing_date) has no overlap
            -- against other non-TERMINATED, non-SCHEDULED (or active/superseded) versions.
            SELECT other.id
            INTO v_overlap_id
            FROM public.contract_versions other
            WHERE other.organization_id = p_organization_id
              AND other.contract_id = p_contract_id
              AND other.id <> p_version_id
              AND other.version_status IN ('EFFECTIVE', 'SUPERSEDED')
              AND (other.effective_to IS NULL OR v_ver.effective_from < other.effective_to)
              AND (other.effective_from < v_closing_date)
            LIMIT 1;

            IF v_overlap_id IS NOT NULL THEN
                RAISE EXCEPTION 'closing version % to [%, %) overlaps existing version %',
                    p_version_id, v_ver.effective_from, v_closing_date, v_overlap_id
                    USING ERRCODE = '55000';
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'SUPERSEDE', true);
                UPDATE public.contract_versions
                SET version_status = 'SUPERSEDED',
                    is_current = FALSE,
                    effective_to = v_closing_date
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            IF v_ctr.current_version_id = p_version_id THEN
                UPDATE public.contracts
                SET current_version_id = NULL,
                    updated_at = pg_catalog.clock_timestamp()
                WHERE id = p_contract_id AND organization_id = p_organization_id;
            END IF;

            RETURN p_version_id;
        END;
        $$;


--
-- Name: scc_terminate_contract_version(uuid, uuid, uuid, date); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.scc_terminate_contract_version(p_organization_id uuid, p_contract_id uuid, p_version_id uuid, p_effective_to date DEFAULT NULL::date) RETURNS uuid
    LANGUAGE plpgsql SECURITY DEFINER
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_ctr record;
            v_ver record;
            v_closing_date date;
        BEGIN
            PERFORM public._scc_assert_lifecycle_tenant_context(p_organization_id);

            SELECT id, current_version_id
            INTO v_ctr
            FROM public.contracts
            WHERE id = p_contract_id AND organization_id = p_organization_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract % not found in organization %', p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            SELECT *
            INTO v_ver
            FROM public.contract_versions
            WHERE id = p_version_id
              AND organization_id = p_organization_id
              AND contract_id = p_contract_id
            FOR UPDATE;

            IF NOT FOUND THEN
                RAISE EXCEPTION 'contract version % not found for contract % in organization %',
                    p_version_id, p_contract_id, p_organization_id
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status NOT IN ('SCHEDULED', 'EFFECTIVE') THEN
                RAISE EXCEPTION 'only SCHEDULED or EFFECTIVE versions can be terminated (version % is %)',
                    p_version_id, v_ver.version_status
                    USING ERRCODE = '55000';
            END IF;

            IF v_ver.version_status = 'SCHEDULED' THEN
                -- Cancelling a scheduled version closes to empty half-open interval [T, T)
                IF v_ver.effective_to IS NOT NULL THEN
                    IF p_effective_to IS NOT NULL AND p_effective_to <> v_ver.effective_to THEN
                        RAISE EXCEPTION 'closed effective_to (%) on scheduled version % cannot be changed to %',
                            v_ver.effective_to, p_version_id, p_effective_to
                            USING ERRCODE = '55000';
                    END IF;
                    v_closing_date := v_ver.effective_to;
                ELSE
                    v_closing_date := COALESCE(p_effective_to, v_ver.effective_from);
                    IF v_closing_date <> v_ver.effective_from THEN
                        RAISE EXCEPTION 'cancelling scheduled version % must set empty interval effective_to = effective_from (%)',
                            p_version_id, v_ver.effective_from
                            USING ERRCODE = '55000';
                    END IF;
                END IF;
            ELSE
                -- Terminating an EFFECTIVE version requires closing effective_to (or preserving existing)
                IF v_ver.effective_to IS NOT NULL THEN
                    IF p_effective_to IS NOT NULL AND p_effective_to <> v_ver.effective_to THEN
                        RAISE EXCEPTION 'closed effective_to (%) on effective version % cannot be changed to %',
                            v_ver.effective_to, p_version_id, p_effective_to
                            USING ERRCODE = '55000';
                    END IF;
                    v_closing_date := v_ver.effective_to;
                ELSE
                    IF p_effective_to IS NULL THEN
                        RAISE EXCEPTION 'p_effective_to closing date is required when terminating open EFFECTIVE version %',
                            p_version_id
                            USING ERRCODE = '55000';
                    END IF;
                    IF p_effective_to < v_ver.effective_from THEN
                        RAISE EXCEPTION 'effective_to (%) cannot precede effective_from (%)',
                            p_effective_to, v_ver.effective_from
                            USING ERRCODE = '55000';
                    END IF;
                    v_closing_date := p_effective_to;
                END IF;
            END IF;

            BEGIN
                PERFORM pg_catalog.set_config('scc.cv_op_context', 'TERMINATE', true);
                UPDATE public.contract_versions
                SET version_status = 'TERMINATED',
                    is_current = FALSE,
                    effective_to = v_closing_date
                WHERE id = p_version_id
                  AND organization_id = p_organization_id
                  AND contract_id = p_contract_id;
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
            EXCEPTION WHEN OTHERS THEN
                PERFORM pg_catalog.set_config('scc.cv_op_context', '', true);
                RAISE;
            END;

            IF v_ctr.current_version_id = p_version_id THEN
                UPDATE public.contracts
                SET current_version_id = NULL,
                    updated_at = pg_catalog.clock_timestamp()
                WHERE id = p_contract_id AND organization_id = p_organization_id;
            END IF;

            RETURN p_version_id;
        END;
        $$;


--
-- Name: validate_contract_version_insert(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.validate_contract_version_insert() RETURNS trigger
    LANGUAGE plpgsql
    SET search_path TO 'pg_catalog', 'public'
    AS $$
        DECLARE
            v_doc_sha text;
            v_overlap_id uuid;
        BEGIN
            IF NEW.executed_document_id IS NULL AND NEW.executed_document_sha256 IS NOT NULL THEN
                RAISE EXCEPTION 'executed_document_sha256 cannot be supplied without executed_document_id'
                    USING ERRCODE = '55000';
            END IF;

            IF NEW.executed_document_id IS NOT NULL THEN
                v_doc_sha := public._scc_validate_executed_document(
                    NEW.organization_id,
                    NEW.contract_id,
                    NEW.id,
                    NEW.originating_amendment_id,
                    NEW.executed_document_id,
                    NEW.executed_document_sha256
                );
                NEW.executed_document_sha256 := v_doc_sha;
            END IF;

            IF NEW.version_status IN ('EFFECTIVE', 'SUPERSEDED') THEN
                SELECT other.id
                INTO v_overlap_id
                FROM public.contract_versions other
                WHERE other.organization_id = NEW.organization_id
                  AND other.contract_id = NEW.contract_id
                  AND other.id <> NEW.id
                  AND other.version_status IN ('EFFECTIVE', 'SUPERSEDED')
                  AND (other.effective_to IS NULL OR NEW.effective_from < other.effective_to)
                  AND (NEW.effective_to IS NULL OR other.effective_from < NEW.effective_to)
                LIMIT 1;

                IF v_overlap_id IS NOT NULL THEN
                    RAISE EXCEPTION 'inserted contract version [%, %) overlaps existing version %',
                        NEW.effective_from, NEW.effective_to, v_overlap_id
                        USING ERRCODE = '55000';
                END IF;
            END IF;

            RETURN NEW;
        END;
        $$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: approval_workflows; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.approval_workflows (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    case_id uuid,
    workflow_code character varying(64) NOT NULL,
    title character varying(255) NOT NULL,
    workflow_type character varying(100) NOT NULL,
    supplier_name character varying(255) NOT NULL,
    contract_number character varying(100) NOT NULL,
    amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    current_stage character varying(120) NOT NULL,
    approver_role character varying(64) NOT NULL,
    assigned_approver character varying(200) NOT NULL,
    submitted_by_id uuid NOT NULL,
    submitted_by_name character varying(200) NOT NULL,
    decided_by_id uuid,
    decided_by_name character varying(200),
    status character varying(64) DEFAULT 'Pending Approval'::character varying NOT NULL,
    decision_note text,
    sla_due_date date NOT NULL,
    submitted_at timestamp with time zone DEFAULT now() NOT NULL,
    decided_at timestamp with time zone,
    CONSTRAINT ck_approvals_amount_nonneg CHECK ((amount >= (0)::numeric)),
    CONSTRAINT ck_approvals_segregation_of_duties CHECK (((decided_by_id IS NULL) OR (decided_by_id <> submitted_by_id)))
);

ALTER TABLE ONLY public.approval_workflows FORCE ROW LEVEL SECURITY;


--
-- Name: assurance_cases; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assurance_cases (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    obligation_id uuid,
    check_id uuid,
    case_number character varying(64) NOT NULL,
    title character varying(255) NOT NULL,
    business_module character varying(64) NOT NULL,
    lifecycle_state character varying(48) DEFAULT 'POTENTIAL_EXCEPTION'::character varying NOT NULL,
    classification character varying(48) DEFAULT 'POTENTIAL_EXCEPTION'::character varying NOT NULL,
    priority character varying(32) DEFAULT 'High'::character varying NOT NULL,
    claim_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    agreed_recovery numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    owner_id uuid,
    owner_name character varying(200) NOT NULL,
    target_resolution_date date NOT NULL,
    clause_citations jsonb NOT NULL,
    next_action text DEFAULT ''::text NOT NULL,
    evidence_insufficient_since timestamp with time zone,
    capa_completed boolean DEFAULT false NOT NULL,
    opened_at timestamp with time zone DEFAULT now() NOT NULL,
    closed_at timestamp with time zone,
    CONSTRAINT ck_cases_claim_nonneg CHECK ((claim_amount >= (0)::numeric)),
    CONSTRAINT ck_cases_recovery_nonneg CHECK ((agreed_recovery >= (0)::numeric))
);

ALTER TABLE ONLY public.assurance_cases FORCE ROW LEVEL SECURITY;


--
-- Name: assurance_checks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assurance_checks (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    run_id uuid NOT NULL,
    obligation_id uuid,
    rule_code character varying(64) NOT NULL,
    decision_outcome character varying(32) NOT NULL,
    calculated_exposure numeric(18,4) DEFAULT 0.0000 NOT NULL,
    missing_evidence jsonb NOT NULL,
    dedupe_key character varying(128) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    rule_version character varying(32) DEFAULT '2c3.v1'::character varying NOT NULL,
    severity character varying(16) DEFAULT 'MEDIUM'::character varying NOT NULL,
    explanation text DEFAULT ''::text NOT NULL,
    evidence_refs jsonb DEFAULT '[]'::jsonb NOT NULL,
    CONSTRAINT ck_assurance_checks_severity CHECK (((severity)::text = ANY (ARRAY[('INFO'::character varying)::text, ('LOW'::character varying)::text, ('MEDIUM'::character varying)::text, ('HIGH'::character varying)::text, ('CRITICAL'::character varying)::text])))
);

ALTER TABLE ONLY public.assurance_checks FORCE ROW LEVEL SECURITY;


--
-- Name: assurance_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.assurance_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    run_code character varying(64) NOT NULL,
    entry_point character varying(64) NOT NULL,
    business_module character varying(64) NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    initiated_by character varying(200) NOT NULL,
    outcome character varying(32) NOT NULL,
    calculated_exposure numeric(18,4) DEFAULT 0.0000 NOT NULL,
    summary text DEFAULT ''::text NOT NULL,
    dedupe_key character varying(128) NOT NULL,
    executed_at timestamp with time zone DEFAULT now() NOT NULL,
    purchase_order_id uuid,
    invoice_id uuid,
    evaluation_scope character varying(32) DEFAULT 'CONTRACT'::character varying NOT NULL,
    rule_version character varying(32) DEFAULT '2c3.v1'::character varying NOT NULL,
    evidence_fingerprint character varying(64),
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    recommended_payable numeric(18,4) DEFAULT 0.0000 NOT NULL,
    recommended_hold numeric(18,4) DEFAULT 0.0000 NOT NULL,
    evidence_completeness_pct numeric(6,2) DEFAULT 0.00 NOT NULL,
    result_payload jsonb DEFAULT '{}'::jsonb NOT NULL,
    work_order_id uuid,
    service_entry_sheet_id uuid,
    contract_version_id uuid,
    CONSTRAINT ck_assurance_runs_scope CHECK (((evaluation_scope)::text = ANY (ARRAY[('CONTRACT'::character varying)::text, ('PURCHASE_ORDER'::character varying)::text, ('INVOICE'::character varying)::text, ('PO_INVOICES'::character varying)::text, ('SERVICE_WORK_ORDER'::character varying)::text, ('SERVICE_ENTRY_SHEET'::character varying)::text, ('SERVICE_PERIOD'::character varying)::text, ('SERVICE_INVOICE'::character varying)::text])))
);

ALTER TABLE ONLY public.assurance_runs FORCE ROW LEVEL SECURITY;


--
-- Name: audit_logs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.audit_logs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    actor_id uuid,
    actor_name character varying(200) NOT NULL,
    actor_role character varying(64) NOT NULL,
    module character varying(64) NOT NULL,
    action character varying(120) NOT NULL,
    entity_type character varying(64) NOT NULL,
    entity_ref character varying(120) NOT NULL,
    plant character varying(120) DEFAULT 'Global'::character varying NOT NULL,
    outcome character varying(32) DEFAULT 'Success'::character varying NOT NULL,
    details text DEFAULT ''::text NOT NULL,
    before_state jsonb,
    after_state jsonb,
    request_id character varying(64) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.audit_logs FORCE ROW LEVEL SECURITY;


--
-- Name: contract_amendments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contract_amendments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    target_base_version_id uuid,
    resulting_version_id uuid,
    amendment_code character varying(64) NOT NULL,
    proposed_version_number character varying(32) NOT NULL,
    amendment_kind character varying(24) DEFAULT 'AMENDMENT'::character varying NOT NULL,
    amendment_state character varying(32) DEFAULT 'RECEIVED'::character varying NOT NULL,
    title character varying(255) NOT NULL,
    change_summary text DEFAULT ''::text NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    commercial_delta numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    modified_clauses jsonb DEFAULT '[]'::jsonb NOT NULL,
    proposed_terms_delta jsonb DEFAULT '{}'::jsonb NOT NULL,
    origin_type character varying(24) DEFAULT 'INTEGRATION'::character varying NOT NULL,
    source_system_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    source_updated_at timestamp with time zone,
    source_payload_sha256 character varying(64),
    ingested_event_id uuid,
    source_document_id uuid,
    executed_document_id uuid,
    submitted_by_id uuid,
    reviewed_by_id uuid,
    approved_by_id uuid,
    executed_by_id uuid,
    legal_approver character varying(200),
    reviewed_at timestamp with time zone,
    approved_at timestamp with time zone,
    executed_at timestamp with time zone,
    decision_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_amd_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_amd_dates CHECK (((effective_to IS NULL) OR (effective_to >= effective_from))),
    CONSTRAINT ck_amd_kind CHECK (((amendment_kind)::text = ANY (ARRAY[('AMENDMENT'::character varying)::text, ('RENEWAL'::character varying)::text, ('TERMINATION'::character varying)::text, ('CORRECTION'::character varying)::text]))),
    CONSTRAINT ck_amd_origin_type CHECK (((origin_type)::text = ANY (ARRAY[('INTEGRATION'::character varying)::text, ('AI_EXTRACTED'::character varying)::text, ('MANUAL_FALLBACK'::character varying)::text]))),
    CONSTRAINT ck_amd_sod_exec_submitter CHECK (((executed_by_id IS NULL) OR (submitted_by_id IS NULL) OR ((origin_type)::text <> 'MANUAL_FALLBACK'::text) OR (executed_by_id <> submitted_by_id))),
    CONSTRAINT ck_amd_state CHECK (((amendment_state)::text = ANY (ARRAY[('DRAFT'::character varying)::text, ('RECEIVED'::character varying)::text, ('UNDER_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('EXECUTED'::character varying)::text, ('SCHEDULED'::character varying)::text, ('EFFECTIVE'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('REJECTED'::character varying)::text, ('WITHDRAWN'::character varying)::text])))
);

ALTER TABLE ONLY public.contract_amendments FORCE ROW LEVEL SECURITY;


--
-- Name: contract_authority_resolutions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contract_authority_resolutions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    as_of_date date NOT NULL,
    overall_authority_status character varying(32) CONSTRAINT contract_authority_resolution_overall_authority_status_not_null NOT NULL,
    authoritative_version_id uuid,
    applied_amendment_ids_json jsonb DEFAULT '[]'::jsonb CONSTRAINT contract_authority_resoluti_applied_amendment_ids_json_not_null NOT NULL,
    effective_terms_json jsonb DEFAULT '{}'::jsonb NOT NULL,
    assessments_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    reasoning_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    evidence_references_json jsonb DEFAULT '[]'::jsonb CONSTRAINT contract_authority_resolution_evidence_references_json_not_null NOT NULL,
    resolved_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ctr_auth_res_status CHECK (((overall_authority_status)::text = ANY (ARRAY[('AUTHORITATIVE'::character varying)::text, ('PENDING_EXECUTION'::character varying)::text, ('PENDING_EFFECTIVE_DATE'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('CONFLICTED'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('EXPIRED'::character varying)::text, ('UNVERIFIED'::character varying)::text])))
);

ALTER TABLE ONLY public.contract_authority_resolutions FORCE ROW LEVEL SECURITY;


--
-- Name: contract_clauses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contract_clauses (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    contract_version_id uuid NOT NULL,
    clause_ref character varying(80) NOT NULL,
    clause_category character varying(64) NOT NULL,
    original_clause_text text NOT NULL,
    normalized_terms_json jsonb DEFAULT '{}'::jsonb NOT NULL,
    is_ambiguous boolean DEFAULT false NOT NULL,
    ambiguity_note text,
    source_location_json jsonb,
    extraction_run_id character varying(160),
    review_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    authority_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    reviewed_by_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_contract_clauses_authority CHECK (((authority_status)::text = ANY (ARRAY[('AUTHORITATIVE'::character varying)::text, ('PENDING_EXECUTION'::character varying)::text, ('PENDING_EFFECTIVE_DATE'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('CONFLICTED'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('EXPIRED'::character varying)::text, ('UNVERIFIED'::character varying)::text]))),
    CONSTRAINT ck_contract_clauses_category CHECK (((clause_category)::text = ANY (ARRAY[('PAYMENT_TERMS'::character varying)::text, ('DELIVERY_SCHEDULE'::character varying)::text, ('LEAD_TIME'::character varying)::text, ('MIN_ORDER_QUANTITY'::character varying)::text, ('MAX_ORDER_QUANTITY'::character varying)::text, ('PRICING_ADJUSTMENT'::character varying)::text, ('QUALITY_ACCEPTANCE'::character varying)::text, ('REJECTION_THRESHOLD'::character varying)::text, ('WARRANTY'::character varying)::text, ('SERVICE_LEVEL_AGREEMENT'::character varying)::text, ('PENALTY_LIQUIDATED_DAMAGES'::character varying)::text, ('CERTIFICATION'::character varying)::text, ('RENEWAL'::character varying)::text, ('TERMINATION'::character varying)::text])))
);

ALTER TABLE ONLY public.contract_clauses FORCE ROW LEVEL SECURITY;


--
-- Name: contract_conflicts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contract_conflicts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    conflict_type character varying(40) NOT NULL,
    affected_clause_or_term character varying(160) NOT NULL,
    conflicting_entity_ids_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    description text NOT NULL,
    status character varying(24) DEFAULT 'OPEN'::character varying NOT NULL,
    detected_by character varying(120) DEFAULT 'SYSTEM_AUTHORITY_ENGINE'::character varying NOT NULL,
    winning_entity_id character varying(120),
    resolution_rationale text,
    resolved_by_id uuid,
    resolved_at timestamp with time zone,
    evidence_references_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ctr_conflicts_status CHECK (((status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('UNDER_REVIEW'::character varying)::text, ('RESOLVED'::character varying)::text, ('DISMISSED'::character varying)::text])))
);

ALTER TABLE ONLY public.contract_conflicts FORCE ROW LEVEL SECURITY;


--
-- Name: contract_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contract_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    version_number character varying(32) NOT NULL,
    amendment_code character varying(64) NOT NULL,
    title character varying(255) NOT NULL,
    status character varying(64) DEFAULT 'Executed Active'::character varying NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    commercial_delta numeric(18,4) DEFAULT 0.0000 NOT NULL,
    clause_summary text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    sequence_number integer NOT NULL,
    version_kind character varying(24) DEFAULT 'BASE'::character varying NOT NULL,
    version_status character varying(24) DEFAULT 'EFFECTIVE'::character varying NOT NULL,
    is_current boolean DEFAULT false NOT NULL,
    supersedes_version_id uuid,
    originating_amendment_id uuid,
    executed_document_id uuid,
    executed_document_sha256 character varying(64),
    legal_approver character varying(200),
    executed_at timestamp with time zone,
    modified_clauses jsonb DEFAULT '[]'::jsonb NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    total_contract_value_snapshot numeric(18,4) DEFAULT 0.0000 NOT NULL,
    payment_terms_snapshot character varying(64) DEFAULT 'Net 45'::character varying NOT NULL,
    covered_plants_snapshot jsonb DEFAULT '[]'::jsonb NOT NULL,
    price_schedule_snapshot jsonb DEFAULT '[]'::jsonb NOT NULL,
    sla_terms_snapshot jsonb DEFAULT '[]'::jsonb NOT NULL,
    header_terms_snapshot jsonb DEFAULT '{}'::jsonb NOT NULL,
    obligations_snapshot jsonb DEFAULT '[]'::jsonb NOT NULL,
    snapshot_provenance character varying(24) DEFAULT 'BASELINE_CAPTURED'::character varying NOT NULL,
    record_origin character varying(16) DEFAULT 'MANUAL'::character varying NOT NULL,
    source_system_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    source_updated_at timestamp with time zone,
    source_payload_sha256 character varying(64),
    ingested_event_id uuid,
    created_by_id uuid,
    CONSTRAINT ck_cv_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_cv_current_must_be_effective CHECK (((NOT is_current) OR ((version_status)::text = 'EFFECTIVE'::text))),
    CONSTRAINT ck_cv_dates CHECK (((effective_to IS NULL) OR (effective_to >= effective_from))),
    CONSTRAINT ck_cv_record_origin CHECK (((record_origin)::text = ANY (ARRAY[('MANUAL'::character varying)::text, ('INTEGRATED'::character varying)::text, ('SEED'::character varying)::text]))),
    CONSTRAINT ck_cv_sequence_pos CHECK ((sequence_number >= 1)),
    CONSTRAINT ck_cv_snapshot_provenance CHECK (((snapshot_provenance)::text = ANY (ARRAY[('SOURCE_VERIFIED'::character varying)::text, ('BASELINE_CAPTURED'::character varying)::text, ('INFERRED_UNVERIFIED'::character varying)::text]))),
    CONSTRAINT ck_cv_tcv_nonneg CHECK ((total_contract_value_snapshot >= (0)::numeric)),
    CONSTRAINT ck_cv_version_kind CHECK (((version_kind)::text = ANY (ARRAY[('BASE'::character varying)::text, ('AMENDMENT'::character varying)::text, ('RENEWAL'::character varying)::text, ('TERMINATION'::character varying)::text, ('CORRECTION'::character varying)::text]))),
    CONSTRAINT ck_cv_version_status CHECK (((version_status)::text = ANY (ARRAY[('SCHEDULED'::character varying)::text, ('EFFECTIVE'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('TERMINATED'::character varying)::text])))
);

ALTER TABLE ONLY public.contract_versions FORCE ROW LEVEL SECURITY;


--
-- Name: contracts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.contracts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_number character varying(100) NOT NULL,
    title character varying(255) NOT NULL,
    contract_type character varying(100) NOT NULL,
    status character varying(64) DEFAULT 'Active'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    total_contract_value numeric(18,4) NOT NULL,
    ytd_invoiced_spend numeric(18,4) DEFAULT 0.0000 NOT NULL,
    effective_date date NOT NULL,
    expiration_date date,
    renewal_notice_days integer DEFAULT 60 NOT NULL,
    auto_renew boolean DEFAULT false NOT NULL,
    payment_terms character varying(64) DEFAULT 'Net 45'::character varying NOT NULL,
    covered_plants jsonb NOT NULL,
    contract_owner character varying(200),
    legal_reviewer character varying(200),
    compliance_score_pct numeric(6,2) DEFAULT 98.00 NOT NULL,
    price_schedule jsonb NOT NULL,
    sla_terms jsonb NOT NULL,
    summary text DEFAULT ''::text NOT NULL,
    monitoring_enabled boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    legal_entity_id uuid,
    parent_contract_id uuid,
    current_version_id uuid,
    record_origin character varying(16) DEFAULT 'MANUAL'::character varying NOT NULL,
    source_system_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    source_updated_at timestamp with time zone,
    last_synced_at timestamp with time zone,
    last_source_payload_sha256 character varying(64),
    sync_status character varying(24) DEFAULT 'UNSYNCED'::character varying NOT NULL,
    provenance_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_contracts_record_origin CHECK (((record_origin)::text = ANY (ARRAY[('MANUAL'::character varying)::text, ('INTEGRATED'::character varying)::text, ('SEED'::character varying)::text]))),
    CONSTRAINT ck_contracts_sync_status CHECK (((sync_status)::text = ANY (ARRAY[('UNSYNCED'::character varying)::text, ('SYNCED'::character varying)::text, ('STALE_IGNORED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('CONFLICT'::character varying)::text, ('ERROR'::character varying)::text]))),
    CONSTRAINT ck_contracts_tcv_nonneg CHECK ((total_contract_value >= (0)::numeric)),
    CONSTRAINT ck_contracts_ytd_nonneg CHECK ((ytd_invoiced_spend >= (0)::numeric))
);

ALTER TABLE ONLY public.contracts FORCE ROW LEVEL SECURITY;


--
-- Name: correlation_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.correlation_links (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    anchor_po_id uuid,
    anchor_contract_id uuid,
    assurance_case_id uuid,
    from_entity_type character varying(48) NOT NULL,
    from_entity_id uuid NOT NULL,
    to_entity_type character varying(48) NOT NULL,
    to_entity_id uuid NOT NULL,
    relationship_type character varying(48) NOT NULL,
    match_method character varying(32) NOT NULL,
    confidence_score numeric(5,4) DEFAULT 1.0000 NOT NULL,
    verification_status character varying(32) DEFAULT 'UNVERIFIED'::character varying NOT NULL,
    verified_by_id uuid,
    verified_at timestamp with time zone,
    evidence_note text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    anchor_work_order_id uuid,
    CONSTRAINT ck_corr_links_confidence_bounds CHECK (((confidence_score >= (0)::numeric) AND (confidence_score <= (1)::numeric))),
    CONSTRAINT ck_corr_links_entity_types CHECK ((((from_entity_type)::text = ANY (ARRAY[('CONTRACT'::character varying)::text, ('OBLIGATION'::character varying)::text, ('PURCHASE_ORDER'::character varying)::text, ('PO_LINE'::character varying)::text, ('GOODS_RECEIPT'::character varying)::text, ('GRN_LINE'::character varying)::text, ('QUALITY_INSPECTION'::character varying)::text, ('NCR'::character varying)::text, ('SUPPLIER_INVOICE'::character varying)::text, ('INVOICE_LINE'::character varying)::text, ('PAYMENT_REFERENCE'::character varying)::text, ('EMAIL_MESSAGE'::character varying)::text, ('DOCUMENT'::character varying)::text, ('ASSURANCE_CASE'::character varying)::text, ('SERVICE_RATE_CARD'::character varying)::text, ('SERVICE_SLA_DEFINITION'::character varying)::text, ('SERVICE_WORK_ORDER'::character varying)::text, ('SERVICE_ENTRY_SHEET'::character varying)::text, ('SERVICE_ENTRY_LINE'::character varying)::text, ('SERVICE_MILESTONE'::character varying)::text, ('SERVICE_TIMESHEET'::character varying)::text, ('SERVICE_INCIDENT'::character varying)::text, ('SERVICE_SLA_MEASUREMENT'::character varying)::text])) AND ((to_entity_type)::text = ANY (ARRAY[('CONTRACT'::character varying)::text, ('OBLIGATION'::character varying)::text, ('PURCHASE_ORDER'::character varying)::text, ('PO_LINE'::character varying)::text, ('GOODS_RECEIPT'::character varying)::text, ('GRN_LINE'::character varying)::text, ('QUALITY_INSPECTION'::character varying)::text, ('NCR'::character varying)::text, ('SUPPLIER_INVOICE'::character varying)::text, ('INVOICE_LINE'::character varying)::text, ('PAYMENT_REFERENCE'::character varying)::text, ('EMAIL_MESSAGE'::character varying)::text, ('DOCUMENT'::character varying)::text, ('ASSURANCE_CASE'::character varying)::text, ('SERVICE_RATE_CARD'::character varying)::text, ('SERVICE_SLA_DEFINITION'::character varying)::text, ('SERVICE_WORK_ORDER'::character varying)::text, ('SERVICE_ENTRY_SHEET'::character varying)::text, ('SERVICE_ENTRY_LINE'::character varying)::text, ('SERVICE_MILESTONE'::character varying)::text, ('SERVICE_TIMESHEET'::character varying)::text, ('SERVICE_INCIDENT'::character varying)::text, ('SERVICE_SLA_MEASUREMENT'::character varying)::text])))),
    CONSTRAINT ck_corr_links_match_method CHECK (((match_method)::text = ANY (ARRAY[('EXACT_REF_ID'::character varying)::text, ('PO_NUMBER_MATCH'::character varying)::text, ('GRN_NUMBER_MATCH'::character varying)::text, ('WO_NUMBER_MATCH'::character varying)::text, ('SES_NUMBER_MATCH'::character varying)::text, ('HUMAN_VERIFIED'::character varying)::text, ('AI_PROPOSED'::character varying)::text]))),
    CONSTRAINT ck_corr_links_no_self_loop CHECK ((NOT (((from_entity_type)::text = (to_entity_type)::text) AND (from_entity_id = to_entity_id)))),
    CONSTRAINT ck_corr_links_relationship_type CHECK (((relationship_type)::text = ANY (ARRAY[('GOVERNS'::character varying)::text, ('FULFILLS'::character varying)::text, ('INSPECTS'::character varying)::text, ('REJECTS'::character varying)::text, ('BILLS'::character varying)::text, ('CREDITS'::character varying)::text, ('PAYS'::character varying)::text, ('REFERENCES'::character varying)::text, ('SUPPORTS'::character varying)::text, ('CONTRADICTS'::character varying)::text, ('EXECUTES'::character varying)::text, ('CERTIFIES'::character varying)::text, ('ACCEPTS'::character varying)::text, ('MEASURES'::character varying)::text, ('LOGS_TIME'::character varying)::text, ('REPORTS_INCIDENT'::character varying)::text, ('TRIGGERS_CREDIT'::character varying)::text]))),
    CONSTRAINT ck_corr_links_verification_status CHECK (((verification_status)::text = ANY (ARRAY[('VERIFIED'::character varying)::text, ('UNVERIFIED'::character varying)::text, ('DISPUTED'::character varying)::text, ('SUPERSEDED'::character varying)::text])))
);

ALTER TABLE ONLY public.correlation_links FORCE ROW LEVEL SECURITY;


--
-- Name: cross_source_correlation_audit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cross_source_correlation_audit (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    correlation_id uuid NOT NULL,
    actor_id uuid,
    actor_name character varying(200) NOT NULL,
    actor_role character varying(64) NOT NULL,
    action character varying(64) NOT NULL,
    outcome character varying(16) DEFAULT 'SUCCESS'::character varying NOT NULL,
    details text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_cs_corr_audit_outcome CHECK (((outcome)::text = ANY (ARRAY[('SUCCESS'::character varying)::text, ('DENIED'::character varying)::text, ('CONFLICT'::character varying)::text])))
);

ALTER TABLE ONLY public.cross_source_correlation_audit FORCE ROW LEVEL SECURITY;


--
-- Name: cross_source_correlation_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cross_source_correlation_history (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    correlation_id uuid NOT NULL,
    sequence_no integer NOT NULL,
    previous_state character varying(24),
    new_state character varying(24) NOT NULL,
    actor_id uuid,
    actor_name character varying(200) NOT NULL,
    actor_role character varying(64) NOT NULL,
    reason text NOT NULL,
    audit_reference character varying(64) NOT NULL,
    idempotency_key_snapshot character varying(64),
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_cs_corr_hist_new_state CHECK (((new_state)::text = ANY (ARRAY[('VERIFIED'::character varying)::text, ('AI_PROPOSED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('AMBIGUOUS'::character varying)::text, ('REJECTED'::character varying)::text, ('REVOKED'::character varying)::text]))),
    CONSTRAINT ck_cs_corr_hist_prev_state CHECK (((previous_state IS NULL) OR ((previous_state)::text = ANY (ARRAY[('VERIFIED'::character varying)::text, ('AI_PROPOSED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('AMBIGUOUS'::character varying)::text, ('REJECTED'::character varying)::text, ('REVOKED'::character varying)::text])))),
    CONSTRAINT ck_cs_corr_hist_seq_pos CHECK ((sequence_no >= 1))
);

ALTER TABLE ONLY public.cross_source_correlation_history FORCE ROW LEVEL SECURITY;


--
-- Name: cross_source_correlations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.cross_source_correlations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    relationship_type character varying(64) NOT NULL,
    state character varying(24) NOT NULL,
    change_status character varying(24) DEFAULT 'NEW'::character varying NOT NULL,
    source_system character varying(64) NOT NULL,
    source_system_id uuid,
    source_entity_type character varying(64) NOT NULL,
    source_canonical_id character varying(160) NOT NULL,
    source_record_id character varying(160) NOT NULL,
    source_version_fingerprint character varying(128) NOT NULL,
    target_system character varying(64) NOT NULL,
    target_system_id uuid,
    target_entity_type character varying(64) NOT NULL,
    target_canonical_id character varying(160) NOT NULL,
    target_record_id character varying(160) NOT NULL,
    target_version_fingerprint character varying(128) NOT NULL,
    canonical_correlation_link_id uuid,
    rule_id character varying(80) NOT NULL,
    rule_version character varying(32) NOT NULL,
    idempotency_key character varying(64) NOT NULL,
    confidence_score numeric(5,4) NOT NULL,
    score_breakdown_json jsonb NOT NULL,
    matching_evidence_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    conflicting_evidence_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    validation_result_json jsonb NOT NULL,
    proposed_by_actor_id uuid,
    reviewed_by_id uuid,
    reviewed_by_name character varying(200),
    reviewed_at timestamp with time zone,
    resolution_reason text,
    version_stamp integer DEFAULT 1 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_cs_corr_change_status CHECK (((change_status)::text = ANY (ARRAY[('NEW'::character varying)::text, ('UNCHANGED_DUPLICATE'::character varying)::text, ('VERSION_UPDATED'::character varying)::text]))),
    CONSTRAINT ck_cs_corr_conf_bounds CHECK (((confidence_score >= (0)::numeric) AND (confidence_score <= (1)::numeric))),
    CONSTRAINT ck_cs_corr_no_self_edge CHECK ((NOT (((source_entity_type)::text = (target_entity_type)::text) AND ((source_canonical_id)::text = (target_canonical_id)::text)))),
    CONSTRAINT ck_cs_corr_rel_type CHECK (((relationship_type)::text = ANY (ARRAY[('SUPPLIER_CONTRACT'::character varying)::text, ('CONTRACT_AMENDMENT'::character varying)::text, ('CONTRACT_VERSION'::character varying)::text, ('CONTRACT_PURCHASE_ORDER'::character varying)::text, ('OBLIGATION_PO_LINE'::character varying)::text, ('PURCHASE_ORDER_GOODS_RECEIPT'::character varying)::text, ('PURCHASE_ORDER_INVOICE'::character varying)::text, ('PO_LINE_INVOICE_LINE'::character varying)::text, ('GOODS_RECEIPT_INVOICE'::character varying)::text, ('GRN_LINE_INVOICE_LINE'::character varying)::text, ('INVOICE_CREDIT_NOTE'::character varying)::text, ('INVOICE_DEBIT_NOTE'::character varying)::text, ('INVOICE_PAYMENT'::character varying)::text, ('GOODS_RECEIPT_QUALITY_INSPECTION'::character varying)::text, ('QUALITY_INSPECTION_DEFECT'::character varying)::text, ('DEFECT_NCR'::character varying)::text, ('NCR_CAPA'::character varying)::text, ('QUALITY_CERTIFICATE_SUPPLIER'::character varying)::text, ('QUALITY_CERTIFICATE_CONTRACT_OR_PO'::character varying)::text, ('SUPPLIER_EMAIL_THREAD'::character varying)::text, ('EMAIL_THREAD_MESSAGE'::character varying)::text, ('EMAIL_MESSAGE_CONTRACT'::character varying)::text, ('EMAIL_MESSAGE_PO'::character varying)::text, ('EMAIL_MESSAGE_INVOICE'::character varying)::text, ('EMAIL_ATTACHMENT_SUPPORTING_DOC'::character varying)::text, ('EMAIL_ATTACHMENT_BUSINESS_RECORD'::character varying)::text]))),
    CONSTRAINT ck_cs_corr_sod_no_self_verify CHECK ((((state)::text <> 'VERIFIED'::text) OR (proposed_by_actor_id IS NULL) OR ((reviewed_by_id IS NOT NULL) AND (proposed_by_actor_id <> reviewed_by_id)))),
    CONSTRAINT ck_cs_corr_state CHECK (((state)::text = ANY (ARRAY[('VERIFIED'::character varying)::text, ('AI_PROPOSED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('AMBIGUOUS'::character varying)::text, ('REJECTED'::character varying)::text, ('REVOKED'::character varying)::text]))),
    CONSTRAINT ck_cs_corr_ver_pos CHECK ((version_stamp >= 1))
);

ALTER TABLE ONLY public.cross_source_correlations FORCE ROW LEVEL SECURITY;


--
-- Name: document_extracted_facts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_extracted_facts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    extraction_run_id uuid NOT NULL,
    document_id uuid NOT NULL,
    field_name character varying(200) NOT NULL,
    original_extracted_value text,
    original_normalized_value jsonb,
    effective_value jsonb,
    active_correction_id uuid,
    data_type character varying(32) DEFAULT 'STRING'::character varying NOT NULL,
    confidence double precision DEFAULT '0'::double precision NOT NULL,
    extraction_status character varying(32) NOT NULL,
    validation_status character varying(32) NOT NULL,
    evidence_reference jsonb,
    reviewer_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    last_reviewed_by_id uuid,
    last_reviewed_by_name character varying(200),
    last_reviewed_at timestamp with time zone,
    last_submitted_correction_by_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_doc_ext_facts_conf CHECK (((confidence >= (0.0)::double precision) AND (confidence <= (1.0)::double precision))),
    CONSTRAINT ck_doc_ext_facts_reviewer_status CHECK (((reviewer_status)::text = ANY (ARRAY[('PENDING_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text, ('NEEDS_CORRECTION'::character varying)::text, ('ESCALATED'::character varying)::text])))
);

ALTER TABLE ONLY public.document_extracted_facts FORCE ROW LEVEL SECURITY;


--
-- Name: document_extraction_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_extraction_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    document_id uuid NOT NULL,
    document_name character varying(255) NOT NULL,
    document_version character varying(64) NOT NULL,
    document_checksum character varying(64) NOT NULL,
    document_preview_excerpt text,
    classification_category character varying(64) NOT NULL,
    classification_confidence double precision DEFAULT '0'::double precision NOT NULL,
    classification_method character varying(32) DEFAULT 'RULE_BASED'::character varying NOT NULL,
    extraction_status character varying(24) DEFAULT 'SUCCEEDED'::character varying NOT NULL,
    parser_name character varying(64) NOT NULL,
    parser_version character varying(64) NOT NULL,
    ocr_engine character varying(64),
    ocr_version character varying(64),
    model_name character varying(128) NOT NULL,
    model_version character varying(64) NOT NULL,
    prompt_version character varying(64) NOT NULL,
    schema_version character varying(64) NOT NULL,
    extracted_at timestamp with time zone DEFAULT now() NOT NULL,
    validation_summary jsonb DEFAULT '{}'::jsonb NOT NULL,
    processing_errors jsonb DEFAULT '[]'::jsonb NOT NULL,
    prompt_injection_detected boolean DEFAULT false NOT NULL,
    review_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    fact_count integer DEFAULT 0 NOT NULL,
    pending_fact_count integer DEFAULT 0 NOT NULL,
    obligation_candidate_count integer DEFAULT 0 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_doc_ext_runs_cls_conf CHECK (((classification_confidence >= (0.0)::double precision) AND (classification_confidence <= (1.0)::double precision))),
    CONSTRAINT ck_doc_ext_runs_extraction_status CHECK (((extraction_status)::text = ANY (ARRAY[('SUCCEEDED'::character varying)::text, ('PARTIAL'::character varying)::text, ('FAILED'::character varying)::text]))),
    CONSTRAINT ck_doc_ext_runs_review_status CHECK (((review_status)::text = ANY (ARRAY[('PENDING_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text, ('NEEDS_CORRECTION'::character varying)::text, ('ESCALATED'::character varying)::text])))
);

ALTER TABLE ONLY public.document_extraction_runs FORCE ROW LEVEL SECURITY;


--
-- Name: document_fact_corrections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_fact_corrections (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    extraction_run_id uuid NOT NULL,
    fact_id uuid NOT NULL,
    document_id uuid NOT NULL,
    field_name character varying(200) NOT NULL,
    original_value jsonb,
    corrected_value jsonb,
    reviewer_id uuid NOT NULL,
    reviewer_name character varying(200) NOT NULL,
    reviewer_role character varying(64) NOT NULL,
    reason text NOT NULL,
    submitted_at timestamp with time zone DEFAULT now() NOT NULL,
    approval_status character varying(24) DEFAULT 'PENDING_APPROVAL'::character varying NOT NULL,
    approved_by_id uuid,
    approved_by_name character varying(200),
    approved_at timestamp with time zone,
    approval_note text,
    audit_reference character varying(64) NOT NULL,
    CONSTRAINT ck_doc_fact_corr_approval_status CHECK (((approval_status)::text = ANY (ARRAY[('PENDING_APPROVAL'::character varying)::text, ('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text]))),
    CONSTRAINT ck_doc_fact_corr_sod_approver CHECK (((approved_by_id IS NULL) OR (approved_by_id <> reviewer_id)))
);

ALTER TABLE ONLY public.document_fact_corrections FORCE ROW LEVEL SECURITY;


--
-- Name: document_obligation_candidates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_obligation_candidates (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    extraction_run_id uuid NOT NULL,
    document_id uuid NOT NULL,
    contract_id uuid,
    contract_version_id uuid,
    authority_status character varying(48) DEFAULT 'CONFLICTING_UNCLEAR'::character varying NOT NULL,
    category character varying(64) NOT NULL,
    clause_reference character varying(128),
    summary text NOT NULL,
    responsible_party character varying(64) DEFAULT 'SUPPLIER'::character varying NOT NULL,
    threshold_or_target character varying(255),
    penalty_or_remedy text,
    confidence double precision DEFAULT '0'::double precision NOT NULL,
    evidence_reference jsonb,
    review_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    reviewed_by_id uuid,
    reviewed_by_name character varying(200),
    reviewed_at timestamp with time zone,
    promoted_obligation_id uuid,
    escalation_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_doc_obl_cand_conf CHECK (((confidence >= (0.0)::double precision) AND (confidence <= (1.0)::double precision))),
    CONSTRAINT ck_doc_obl_cand_promoted_gate CHECK (((promoted_obligation_id IS NULL) OR ((review_status)::text = 'PROMOTED_TO_OBLIGATION'::text))),
    CONSTRAINT ck_doc_obl_cand_review_status CHECK (((review_status)::text = ANY (ARRAY[('PENDING_REVIEW'::character varying)::text, ('APPROVED_CANDIDATE'::character varying)::text, ('PROMOTED_TO_OBLIGATION'::character varying)::text, ('REJECTED'::character varying)::text, ('ESCALATED'::character varying)::text])))
);

ALTER TABLE ONLY public.document_obligation_candidates FORCE ROW LEVEL SECURITY;


--
-- Name: document_review_decisions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.document_review_decisions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    target_type character varying(32) NOT NULL,
    target_id uuid NOT NULL,
    previous_status character varying(32) NOT NULL,
    new_status character varying(32) NOT NULL,
    actor_id uuid NOT NULL,
    actor_name character varying(200) NOT NULL,
    actor_role character varying(64) NOT NULL,
    reason text NOT NULL,
    decided_at timestamp with time zone DEFAULT now() NOT NULL,
    audit_reference character varying(64) NOT NULL,
    CONSTRAINT ck_doc_rev_dec_target_type CHECK (((target_type)::text = ANY (ARRAY[('EXTRACTION_RUN'::character varying)::text, ('EXTRACTED_FACT'::character varying)::text, ('OBLIGATION_CANDIDATE'::character varying)::text, ('CORRECTION'::character varying)::text])))
);

ALTER TABLE ONLY public.document_review_decisions FORCE ROW LEVEL SECURITY;


--
-- Name: documents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.documents (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    document_code character varying(64) NOT NULL,
    file_name character varying(255) NOT NULL,
    category character varying(100) NOT NULL,
    plant character varying(120) DEFAULT 'Global'::character varying NOT NULL,
    uploaded_by character varying(200) NOT NULL,
    file_size_kb integer DEFAULT 0 NOT NULL,
    version character varying(32) DEFAULT 'v1.0'::character varying NOT NULL,
    verification_state character varying(64) DEFAULT 'Pending Extraction'::character varying NOT NULL,
    extracted_clauses_count integer DEFAULT 0 NOT NULL,
    sha256_digest character varying(64) NOT NULL,
    storage_key character varying(512) NOT NULL,
    superseded_by_id uuid,
    uploaded_at timestamp with time zone DEFAULT now() NOT NULL,
    source_system_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    mime_type character varying(120) DEFAULT 'application/pdf'::character varying NOT NULL,
    storage_provider character varying(32) DEFAULT 's3_compatible'::character varying NOT NULL,
    storage_bucket character varying(128),
    source_uri character varying(512),
    source_updated_at timestamp with time zone,
    last_synced_at timestamp with time zone,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    purchase_order_id uuid,
    goods_receipt_id uuid,
    quality_inspection_id uuid,
    invoice_id uuid,
    email_message_id uuid,
    work_order_id uuid,
    service_entry_sheet_id uuid,
    milestone_id uuid,
    sla_measurement_id uuid,
    contract_version_id uuid,
    contract_amendment_id uuid,
    document_role character varying(32) DEFAULT 'SUPPORTING_EVIDENCE'::character varying NOT NULL,
    extraction_provenance character varying(32) DEFAULT 'UNEXTRACTED'::character varying NOT NULL,
    CONSTRAINT ck_documents_extraction_provenance CHECK (((extraction_provenance)::text = ANY (ARRAY[('UNEXTRACTED'::character varying)::text, ('AI_EXTRACTED_UNVERIFIED'::character varying)::text, ('HUMAN_VERIFIED'::character varying)::text, ('SOURCE_STRUCTURED'::character varying)::text]))),
    CONSTRAINT ck_documents_role CHECK (((document_role)::text = ANY (ARRAY[('EXECUTED_CONTRACT'::character varying)::text, ('EXECUTED_AMENDMENT'::character varying)::text, ('PROPOSED_AMENDMENT'::character varying)::text, ('COMMERCIAL_SCHEDULE'::character varying)::text, ('SIGNATURE_CERTIFICATE'::character varying)::text, ('SUPPORTING_EVIDENCE'::character varying)::text])))
);

ALTER TABLE ONLY public.documents FORCE ROW LEVEL SECURITY;


--
-- Name: email_attachments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.email_attachments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    email_message_id uuid NOT NULL,
    document_id uuid,
    external_attachment_id character varying(160) NOT NULL,
    file_name character varying(255) NOT NULL,
    mime_type character varying(120) NOT NULL,
    file_size_kb integer DEFAULT 0 NOT NULL,
    sha256_digest character varying(64) NOT NULL,
    storage_provider character varying(32) DEFAULT 's3_compatible'::character varying NOT NULL,
    storage_bucket character varying(128),
    storage_key character varying(512) NOT NULL,
    ingestion_status character varying(32) DEFAULT 'DISCOVERED'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_email_att_ingestion_status CHECK (((ingestion_status)::text = ANY (ARRAY[('DISCOVERED'::character varying)::text, ('PROMOTED_TO_DMS'::character varying)::text, ('IGNORED'::character varying)::text, ('FAILED'::character varying)::text]))),
    CONSTRAINT ck_email_att_size_nonneg CHECK ((file_size_kb >= 0))
);

ALTER TABLE ONLY public.email_attachments FORCE ROW LEVEL SECURITY;


--
-- Name: evidence_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.evidence_items (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    case_id uuid NOT NULL,
    document_id uuid,
    transaction_id uuid,
    field_label character varying(200) NOT NULL,
    contract_expectation character varying(255) NOT NULL,
    observed_value character varying(255) NOT NULL,
    source_system character varying(100) NOT NULL,
    source_ref character varying(120) NOT NULL,
    provenance_hash character varying(64) NOT NULL,
    verified_by_human boolean DEFAULT false NOT NULL,
    verified_by_id uuid,
    verified_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    source_system_id uuid,
    evidence_role character varying(32) DEFAULT 'SUPPORTING'::character varying NOT NULL,
    external_record_id character varying(160),
    source_snapshot jsonb,
    purchase_order_id uuid,
    purchase_order_line_id uuid,
    goods_receipt_id uuid,
    goods_receipt_line_id uuid,
    quality_inspection_id uuid,
    ncr_id uuid,
    invoice_id uuid,
    invoice_line_id uuid,
    email_message_id uuid,
    work_order_id uuid,
    service_entry_sheet_id uuid,
    service_entry_line_id uuid,
    milestone_id uuid,
    timesheet_id uuid,
    incident_id uuid,
    sla_measurement_id uuid,
    CONSTRAINT ck_evidence_role_valid CHECK (((evidence_role)::text = ANY (ARRAY[('SUPPORTING'::character varying)::text, ('CONTRADICTING'::character varying)::text, ('CONTEXTUAL'::character varying)::text]))),
    CONSTRAINT ck_evidence_single_canonical_target CHECK ((num_nonnulls(purchase_order_id, purchase_order_line_id, goods_receipt_id, goods_receipt_line_id, quality_inspection_id, ncr_id, invoice_id, invoice_line_id, email_message_id, work_order_id, service_entry_sheet_id, service_entry_line_id, milestone_id, timesheet_id, incident_id, sla_measurement_id) <= 1))
);

ALTER TABLE ONLY public.evidence_items FORCE ROW LEVEL SECURITY;


--
-- Name: external_entity_mappings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.external_entity_mappings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    source_system character varying(100) NOT NULL,
    external_vendor_id character varying(120) NOT NULL,
    external_contract_ref character varying(120),
    business_unit character varying(120) NOT NULL,
    monitoring_enabled boolean DEFAULT true NOT NULL,
    sync_cadence character varying(64) DEFAULT 'Every 4 Hours'::character varying NOT NULL,
    verified boolean DEFAULT false NOT NULL,
    last_matched_at timestamp with time zone DEFAULT now() NOT NULL,
    source_system_id uuid,
    external_version character varying(64),
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    source_updated_at timestamp with time zone,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    mapping_status character varying(16) DEFAULT 'ACTIVE'::character varying NOT NULL,
    is_primary_source boolean DEFAULT false NOT NULL,
    verified_by_id uuid,
    verified_at timestamp with time zone,
    deactivated_at timestamp with time zone,
    deactivated_by_id uuid,
    deactivation_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ext_mapping_status CHECK (((mapping_status)::text = ANY (ARRAY[('ACTIVE'::character varying)::text, ('INACTIVE'::character varying)::text, ('DEPRECATED'::character varying)::text, ('MERGED'::character varying)::text])))
);

ALTER TABLE ONLY public.external_entity_mappings FORCE ROW LEVEL SECURITY;


--
-- Name: external_master_mappings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.external_master_mappings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid NOT NULL,
    entity_type character varying(32) NOT NULL,
    external_entity_id character varying(160) NOT NULL,
    external_version character varying(64),
    contract_id uuid,
    plant_id uuid,
    legal_entity_id uuid,
    internal_sku_code character varying(100),
    verified boolean DEFAULT false NOT NULL,
    verified_by_id uuid,
    verified_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_matched_at timestamp with time zone DEFAULT now() NOT NULL,
    source_updated_at timestamp with time zone,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    internal_service_code character varying(100),
    mapping_status character varying(16) DEFAULT 'ACTIVE'::character varying NOT NULL,
    is_primary_source boolean DEFAULT false NOT NULL,
    deactivated_at timestamp with time zone,
    deactivated_by_id uuid,
    deactivation_reason text,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ext_master_map_entity_type CHECK (((entity_type)::text = ANY (ARRAY[('CONTRACT'::character varying)::text, ('PLANT'::character varying)::text, ('LEGAL_ENTITY'::character varying)::text, ('MATERIAL_SKU'::character varying)::text, ('SERVICE_CODE'::character varying)::text]))),
    CONSTRAINT ck_ext_master_map_status CHECK (((mapping_status)::text = ANY (ARRAY[('ACTIVE'::character varying)::text, ('INACTIVE'::character varying)::text, ('DEPRECATED'::character varying)::text, ('MERGED'::character varying)::text]))),
    CONSTRAINT ck_ext_master_map_target_arc CHECK (((((entity_type)::text = 'CONTRACT'::text) AND (contract_id IS NOT NULL) AND (plant_id IS NULL) AND (legal_entity_id IS NULL) AND (internal_sku_code IS NULL) AND (internal_service_code IS NULL)) OR (((entity_type)::text = 'PLANT'::text) AND (plant_id IS NOT NULL) AND (contract_id IS NULL) AND (legal_entity_id IS NULL) AND (internal_sku_code IS NULL) AND (internal_service_code IS NULL)) OR (((entity_type)::text = 'LEGAL_ENTITY'::text) AND (legal_entity_id IS NOT NULL) AND (contract_id IS NULL) AND (plant_id IS NULL) AND (internal_sku_code IS NULL) AND (internal_service_code IS NULL)) OR (((entity_type)::text = 'MATERIAL_SKU'::text) AND (internal_sku_code IS NOT NULL) AND (contract_id IS NULL) AND (plant_id IS NULL) AND (legal_entity_id IS NULL) AND (internal_service_code IS NULL)) OR (((entity_type)::text = 'SERVICE_CODE'::text) AND (internal_service_code IS NOT NULL) AND (contract_id IS NULL) AND (plant_id IS NULL) AND (legal_entity_id IS NULL) AND (internal_sku_code IS NULL))))
);

ALTER TABLE ONLY public.external_master_mappings FORCE ROW LEVEL SECURITY;


--
-- Name: goods_receipt_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goods_receipt_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    goods_receipt_id uuid NOT NULL,
    purchase_order_line_id uuid NOT NULL,
    line_number integer NOT NULL,
    external_line_id character varying(120),
    material_sku character varying(100) NOT NULL,
    source_uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    uom_conversion_factor numeric(18,6) DEFAULT 1.000000 NOT NULL,
    received_qty numeric(18,4) NOT NULL,
    source_reported_accepted_qty numeric(18,4),
    source_reported_rejected_qty numeric(18,4),
    lot_batch_number character varying(100),
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT ck_grn_lines_received_pos CHECK ((received_qty > (0)::numeric)),
    CONSTRAINT ck_grn_lines_src_acc_nonneg CHECK (((source_reported_accepted_qty IS NULL) OR (source_reported_accepted_qty >= (0)::numeric))),
    CONSTRAINT ck_grn_lines_src_rej_nonneg CHECK (((source_reported_rejected_qty IS NULL) OR (source_reported_rejected_qty >= (0)::numeric))),
    CONSTRAINT ck_grn_lines_uom_factor_pos CHECK ((uom_conversion_factor > (0)::numeric))
);

ALTER TABLE ONLY public.goods_receipt_lines FORCE ROW LEVEL SECURITY;


--
-- Name: goods_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.goods_receipts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    purchase_order_id uuid NOT NULL,
    plant_id uuid,
    document_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    grn_number character varying(100) NOT NULL,
    po_number_ref character varying(100) NOT NULL,
    receipt_date date NOT NULL,
    warehouse_dock character varying(120),
    delivery_note_ref character varying(120),
    carrier_ref character varying(120),
    receipt_status character varying(32) DEFAULT 'POSTED'::character varying NOT NULL,
    source_inspection_status character varying(32) DEFAULT 'PENDING_INSPECTION'::character varying NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT ck_grn_receipt_status CHECK (((receipt_status)::text = ANY (ARRAY[('POSTED'::character varying)::text, ('REVERSED'::character varying)::text, ('CANCELLED'::character varying)::text]))),
    CONSTRAINT ck_grn_source_insp_status CHECK (((source_inspection_status)::text = ANY (ARRAY[('PENDING_INSPECTION'::character varying)::text, ('PASSED'::character varying)::text, ('QUALITY_HOLD'::character varying)::text, ('INSPECTION_FAILED'::character varying)::text, ('NOT_REQUIRED'::character varying)::text])))
);

ALTER TABLE ONLY public.goods_receipts FORCE ROW LEVEL SECURITY;


--
-- Name: idempotency_keys; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.idempotency_keys (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    idempotency_key character varying(128) NOT NULL,
    endpoint character varying(255) NOT NULL,
    request_hash character varying(64) NOT NULL,
    status_code integer NOT NULL,
    response_body jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.idempotency_keys FORCE ROW LEVEL SECURITY;


--
-- Name: ingestion_batches; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ingestion_batches (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid NOT NULL,
    batch_code character varying(64) NOT NULL,
    ingestion_mode character varying(32) NOT NULL,
    entity_scope character varying(64) NOT NULL,
    status character varying(32) DEFAULT 'RUNNING'::character varying NOT NULL,
    watermark_from timestamp with time zone,
    watermark_to timestamp with time zone,
    records_received integer DEFAULT 0 NOT NULL,
    records_applied integer DEFAULT 0 NOT NULL,
    records_skipped_duplicate integer DEFAULT 0 NOT NULL,
    records_quarantined integer DEFAULT 0 NOT NULL,
    records_failed integer DEFAULT 0 NOT NULL,
    initiated_by_id uuid,
    error_summary text,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    CONSTRAINT ck_ingestion_batches_counts_nonneg CHECK (((records_received >= 0) AND (records_applied >= 0) AND (records_skipped_duplicate >= 0) AND (records_quarantined >= 0) AND (records_failed >= 0))),
    CONSTRAINT ck_ingestion_batches_mode CHECK (((ingestion_mode)::text = ANY (ARRAY[('WEBHOOK_MICROBATCH'::character varying)::text, ('SCHEDULED_POLL'::character varying)::text, ('HISTORICAL_BACKFILL'::character varying)::text, ('MANUAL_UPLOAD'::character varying)::text, ('QUARANTINE_REPLAY'::character varying)::text]))),
    CONSTRAINT ck_ingestion_batches_status CHECK (((status)::text = ANY (ARRAY[('QUEUED'::character varying)::text, ('RUNNING'::character varying)::text, ('SUCCEEDED'::character varying)::text, ('PARTIAL_SUCCESS'::character varying)::text, ('FAILED'::character varying)::text, ('CANCELLED'::character varying)::text])))
);

ALTER TABLE ONLY public.ingestion_batches FORCE ROW LEVEL SECURITY;


--
-- Name: ingestion_dead_letters; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ingestion_dead_letters (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    job_id uuid NOT NULL,
    attempt_id uuid,
    connector_code character varying(64) NOT NULL,
    entity_type character varying(64) NOT NULL,
    source_event_id character varying(160),
    source_record_id character varying(160),
    failure_classification character varying(48) DEFAULT 'PERMANENT_FAILURE'::character varying NOT NULL,
    error_code character varying(64) NOT NULL,
    error_message text NOT NULL,
    attempt_count integer DEFAULT 1 NOT NULL,
    original_payload_sha256 character varying(64),
    retry_eligible boolean DEFAULT true NOT NULL,
    resolution_state character varying(24) DEFAULT 'OPEN'::character varying NOT NULL,
    replay_history_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    replayed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ing_dlq_attempts_nonneg CHECK ((attempt_count >= 0)),
    CONSTRAINT ck_ing_dlq_state CHECK (((resolution_state)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('REPLAYED'::character varying)::text, ('RESOLVED'::character varying)::text, ('DISMISSED'::character varying)::text])))
);

ALTER TABLE ONLY public.ingestion_dead_letters FORCE ROW LEVEL SECURITY;


--
-- Name: ingestion_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ingestion_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid NOT NULL,
    external_event_id character varying(160) NOT NULL,
    source_entity_type character varying(48) NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    event_type character varying(64) NOT NULL,
    payload_sha256 character varying(64) NOT NULL,
    raw_payload jsonb NOT NULL,
    source_occurred_at timestamp with time zone,
    received_at timestamp with time zone DEFAULT now() NOT NULL,
    batch_id uuid,
    processing_status character varying(32) DEFAULT 'RECEIVED'::character varying NOT NULL,
    retry_count integer DEFAULT 0 NOT NULL,
    next_retry_at timestamp with time zone,
    error_code character varying(64),
    error_message text,
    processed_at timestamp with time zone,
    envelope_schema_version character varying(16) DEFAULT '1.0'::character varying NOT NULL,
    trace_id character varying(64) DEFAULT ''::character varying NOT NULL,
    processing_outcome character varying(32),
    CONSTRAINT ck_ingestion_events_outcome CHECK (((processing_outcome IS NULL) OR ((processing_outcome)::text = ANY (ARRAY[('INSERTED'::character varying)::text, ('UPDATED'::character varying)::text, ('STALE_UPDATE_IGNORED'::character varying)::text, ('DUPLICATE_IGNORED'::character varying)::text, ('QUARANTINED'::character varying)::text, ('NO_OP'::character varying)::text])))),
    CONSTRAINT ck_ingestion_events_retry_nonneg CHECK ((retry_count >= 0)),
    CONSTRAINT ck_ingestion_events_status CHECK (((processing_status)::text = ANY (ARRAY[('RECEIVED'::character varying)::text, ('PROCESSING'::character varying)::text, ('PROCESSED'::character varying)::text, ('DUPLICATE_IGNORED'::character varying)::text, ('QUARANTINED'::character varying)::text, ('FAILED'::character varying)::text])))
);

ALTER TABLE ONLY public.ingestion_events FORCE ROW LEVEL SECURITY;


--
-- Name: ingestion_idempotency_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ingestion_idempotency_receipts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid,
    source_system character varying(64) NOT NULL,
    source_event_id character varying(160),
    entity_type character varying(64) NOT NULL,
    source_record_id character varying(160) NOT NULL,
    source_record_version character varying(64) NOT NULL,
    source_updated_at timestamp with time zone,
    original_payload_sha256 character varying(64) NOT NULL,
    normalizer_version character varying(32) NOT NULL,
    pipeline_version character varying(32) NOT NULL,
    idempotency_key character varying(64) NOT NULL,
    canonical_id character varying(160),
    status character varying(32) DEFAULT 'APPLIED'::character varying NOT NULL,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ing_idemp_status CHECK (((status)::text = ANY (ARRAY[('APPLIED'::character varying)::text, ('SUPERSEDED_VERSION'::character varying)::text, ('OUT_OF_ORDER_IGNORED'::character varying)::text])))
);

ALTER TABLE ONLY public.ingestion_idempotency_receipts FORCE ROW LEVEL SECURITY;


--
-- Name: ingestion_job_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ingestion_job_attempts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    job_id uuid NOT NULL,
    attempt_number integer NOT NULL,
    worker_id character varying(120) NOT NULL,
    lease_acquired_at timestamp with time zone DEFAULT now() NOT NULL,
    lease_expires_at timestamp with time zone,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    finished_at timestamp with time zone,
    outcome character varying(32) DEFAULT 'RUNNING'::character varying NOT NULL,
    retry_classification character varying(40),
    reclaimed_from_worker_id character varying(120),
    cursor_before character varying(512),
    cursor_after character varying(512),
    error_code character varying(64),
    error_message text,
    CONSTRAINT ck_ing_attempts_num_pos CHECK ((attempt_number >= 1)),
    CONSTRAINT ck_ing_attempts_outcome CHECK (((outcome)::text = ANY (ARRAY[('RUNNING'::character varying)::text, ('SUCCEEDED'::character varying)::text, ('SUCCEEDED_WITH_WARNINGS'::character varying)::text, ('FAILED'::character varying)::text, ('RETRY_SCHEDULED'::character varying)::text, ('CANCELLED'::character varying)::text, ('ABANDONED_LEASE_EXPIRED'::character varying)::text])))
);

ALTER TABLE ONLY public.ingestion_job_attempts FORCE ROW LEVEL SECURITY;


--
-- Name: ingestion_jobs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.ingestion_jobs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid,
    connector_code character varying(64) NOT NULL,
    entity_type character varying(64) NOT NULL,
    mode character varying(32) DEFAULT 'MANUAL_SYNC'::character varying NOT NULL,
    state character varying(32) DEFAULT 'CREATED'::character varying NOT NULL,
    pipeline_version character varying(32) DEFAULT '1.0.0'::character varying NOT NULL,
    trace_id character varying(120),
    created_by_id uuid,
    created_by_name character varying(200) DEFAULT 'System'::character varying NOT NULL,
    claimed_by_worker_id character varying(120),
    lease_expires_at timestamp with time zone,
    heartbeat_at timestamp with time zone,
    attempt_count integer DEFAULT 0 NOT NULL,
    max_retries integer DEFAULT 3 NOT NULL,
    next_retry_at timestamp with time zone,
    cancellation_requested boolean DEFAULT false NOT NULL,
    cancellation_requested_at timestamp with time zone,
    cursor_token character varying(512),
    records_retrieved integer DEFAULT 0 NOT NULL,
    records_normalized integer DEFAULT 0 NOT NULL,
    records_duplicate integer DEFAULT 0 NOT NULL,
    records_out_of_order integer DEFAULT 0 NOT NULL,
    documents_processed integer DEFAULT 0 NOT NULL,
    validation_failures integer DEFAULT 0 NOT NULL,
    quarantined_files integer DEFAULT 0 NOT NULL,
    correlations_created integer DEFAULT 0 NOT NULL,
    last_error_code character varying(64),
    last_error_message text,
    started_at timestamp with time zone,
    completed_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_ing_jobs_mode CHECK (((mode)::text = ANY (ARRAY[('INCREMENTAL_SYNC'::character varying)::text, ('MANUAL_SYNC'::character varying)::text, ('BACKFILL'::character varying)::text, ('WEBHOOK_EVENT'::character varying)::text]))),
    CONSTRAINT ck_ing_jobs_retry_nonneg CHECK (((attempt_count >= 0) AND (max_retries >= 0))),
    CONSTRAINT ck_ing_jobs_state CHECK (((state)::text = ANY (ARRAY[('CREATED'::character varying)::text, ('QUEUED'::character varying)::text, ('RUNNING'::character varying)::text, ('RETRIEVING'::character varying)::text, ('VALIDATING'::character varying)::text, ('NORMALIZING'::character varying)::text, ('PERSISTING'::character varying)::text, ('COMPLETED'::character varying)::text, ('COMPLETED_WITH_WARNINGS'::character varying)::text, ('FAILED'::character varying)::text, ('RETRY_PENDING'::character varying)::text, ('CANCELLED'::character varying)::text])))
);

ALTER TABLE ONLY public.ingestion_jobs FORCE ROW LEVEL SECURITY;


--
-- Name: legal_entities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.legal_entities (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    country character varying(100) NOT NULL,
    tax_registration character varying(100) NOT NULL,
    functional_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.legal_entities FORCE ROW LEVEL SECURITY;


--
-- Name: login_attempts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.login_attempts (
    id uuid NOT NULL,
    email character varying(255) NOT NULL,
    client_ip character varying(64) DEFAULT 'unknown'::character varying NOT NULL,
    succeeded boolean DEFAULT false NOT NULL,
    attempted_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: non_conformance_reports; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.non_conformance_reports (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    purchase_order_id uuid,
    goods_receipt_id uuid,
    quality_inspection_id uuid,
    plant_id uuid,
    linked_case_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    ncr_number character varying(100) NOT NULL,
    severity character varying(32) DEFAULT 'HIGH'::character varying NOT NULL,
    defect_category character varying(100) NOT NULL,
    defect_details text NOT NULL,
    uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    rejected_qty numeric(18,4) NOT NULL,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    source_estimated_scrap_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    ncr_status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    opened_date date NOT NULL,
    closed_date date,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT ck_ncr_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_ncr_rejected_nonneg CHECK ((rejected_qty >= (0)::numeric)),
    CONSTRAINT ck_ncr_scrap_nonneg CHECK ((source_estimated_scrap_amount >= (0)::numeric)),
    CONSTRAINT ck_ncr_severity CHECK (((severity)::text = ANY (ARRAY[('LOW'::character varying)::text, ('MEDIUM'::character varying)::text, ('HIGH'::character varying)::text, ('CRITICAL'::character varying)::text]))),
    CONSTRAINT ck_ncr_status CHECK (((ncr_status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('UNDER_INVESTIGATION'::character varying)::text, ('AWAITING_SUPPLIER'::character varying)::text, ('CAPA_IN_PROGRESS'::character varying)::text, ('RESOLVED'::character varying)::text, ('CLOSED'::character varying)::text])))
);

ALTER TABLE ONLY public.non_conformance_reports FORCE ROW LEVEL SECURITY;


--
-- Name: obligation_state_transitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.obligation_state_transitions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    obligation_id uuid NOT NULL,
    previous_state character varying(32) NOT NULL,
    new_state character varying(32) NOT NULL,
    actor_id uuid,
    actor_role character varying(80) NOT NULL,
    reason text NOT NULL,
    comments text DEFAULT ''::text NOT NULL,
    evidence_references_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_obl_trans_new_state CHECK (((new_state)::text = ANY (ARRAY[('DETECTED'::character varying)::text, ('EXTRACTED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('ACTIVE'::character varying)::text, ('SUSPENDED'::character varying)::text, ('FULFILLED'::character varying)::text, ('BREACHED'::character varying)::text, ('EXPIRED'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('REJECTED'::character varying)::text, ('WITHDRAWN'::character varying)::text]))),
    CONSTRAINT ck_obl_trans_prev_state CHECK (((previous_state)::text = ANY (ARRAY[('DETECTED'::character varying)::text, ('EXTRACTED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('ACTIVE'::character varying)::text, ('SUSPENDED'::character varying)::text, ('FULFILLED'::character varying)::text, ('BREACHED'::character varying)::text, ('EXPIRED'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('REJECTED'::character varying)::text, ('WITHDRAWN'::character varying)::text])))
);

ALTER TABLE ONLY public.obligation_state_transitions FORCE ROW LEVEL SECURITY;


--
-- Name: obligations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.obligations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    contract_version_id uuid,
    clause_ref character varying(64) NOT NULL,
    title character varying(255) NOT NULL,
    category character varying(100) NOT NULL,
    threshold character varying(255) NOT NULL,
    actual_performance character varying(255) DEFAULT 'Pending baseline'::character varying NOT NULL,
    verification_frequency character varying(64) DEFAULT 'Monthly'::character varying NOT NULL,
    financial_penalty_rule text DEFAULT ''::text NOT NULL,
    activation_state character varying(64) DEFAULT 'DRAFT_AI_EXTRACTED'::character varying NOT NULL,
    compliance_status character varying(64) DEFAULT 'Pending Verification'::character varying NOT NULL,
    estimated_exposure numeric(18,4) DEFAULT 0.0000 NOT NULL,
    verified_by_id uuid,
    verified_by_name character varying(200),
    verified_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    lifecycle_state character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    authority_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    review_status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    origin_type character varying(32) DEFAULT 'AI_EXTRACTED'::character varying NOT NULL,
    responsible_party character varying(160) DEFAULT ''::character varying NOT NULL,
    beneficiary character varying(160) DEFAULT ''::character varying NOT NULL,
    expected_action text DEFAULT ''::text NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    expected_quantity numeric(18,4),
    expected_value numeric(18,4),
    currency character varying(8),
    unit_of_measurement character varying(40),
    start_date date,
    due_date date,
    expiry_date date,
    severity character varying(16) DEFAULT 'MEDIUM'::character varying NOT NULL,
    is_mandatory boolean DEFAULT true NOT NULL,
    source_document_ref character varying(160),
    extraction_run_id character varying(160),
    extraction_candidate_id character varying(160),
    proposed_by_id uuid,
    superseded_by_obligation_id uuid,
    supersedes_obligation_id uuid,
    provenance_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    correction_history_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    approval_rationale text,
    version_stamp integer DEFAULT 1 NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_obligations_authority_status CHECK (((authority_status)::text = ANY (ARRAY[('AUTHORITATIVE'::character varying)::text, ('PENDING_EXECUTION'::character varying)::text, ('PENDING_EFFECTIVE_DATE'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('CONFLICTED'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('EXPIRED'::character varying)::text, ('UNVERIFIED'::character varying)::text]))),
    CONSTRAINT ck_obligations_exposure_nonneg CHECK ((estimated_exposure >= (0)::numeric)),
    CONSTRAINT ck_obligations_lifecycle_state CHECK (((lifecycle_state)::text = ANY (ARRAY[('DETECTED'::character varying)::text, ('EXTRACTED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('APPROVED'::character varying)::text, ('ACTIVE'::character varying)::text, ('SUSPENDED'::character varying)::text, ('FULFILLED'::character varying)::text, ('BREACHED'::character varying)::text, ('EXPIRED'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('REJECTED'::character varying)::text, ('WITHDRAWN'::character varying)::text]))),
    CONSTRAINT ck_obligations_sod_proposer_verifier CHECK (((verified_by_id IS NULL) OR (proposed_by_id IS NULL) OR (verified_by_id <> proposed_by_id)))
);

ALTER TABLE ONLY public.obligations FORCE ROW LEVEL SECURITY;


--
-- Name: organization_settings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.organization_settings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    price_variance_tolerance_pct numeric(10,4) DEFAULT 1.5000 NOT NULL,
    quantity_shortfall_tolerance_pct numeric(10,4) DEFAULT 2.0000 NOT NULL,
    auto_escalate_threshold_usd numeric(18,4) DEFAULT 25000.0000 NOT NULL,
    dual_approval_threshold_usd numeric(18,4) DEFAULT 50000.0000 NOT NULL,
    default_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    erp_sync_schedule character varying(64) DEFAULT 'Every 4 Hours'::character varying NOT NULL,
    notify_procurement_leads boolean DEFAULT true NOT NULL,
    notify_plant_controllers boolean DEFAULT true NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.organization_settings FORCE ROW LEVEL SECURITY;


--
-- Name: organizations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.organizations (
    id uuid NOT NULL,
    code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    default_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    default_timezone character varying(64) DEFAULT 'America/Chicago'::character varying NOT NULL,
    retention_years integer DEFAULT 7 NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: payment_references; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.payment_references (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    invoice_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    payment_ref character varying(120) NOT NULL,
    payment_date date,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    paid_amount numeric(18,4) NOT NULL,
    payment_method character varying(48) DEFAULT 'ACH'::character varying NOT NULL,
    payment_status character varying(32) DEFAULT 'SCHEDULED'::character varying NOT NULL,
    bank_reference character varying(120),
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT ck_pay_ref_amount_nonneg CHECK ((paid_amount >= (0)::numeric)),
    CONSTRAINT ck_pay_ref_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_pay_ref_status CHECK (((payment_status)::text = ANY (ARRAY[('SCHEDULED'::character varying)::text, ('HELD'::character varying)::text, ('PROCESSING'::character varying)::text, ('PAID'::character varying)::text, ('REVERSED'::character varying)::text, ('CANCELLED'::character varying)::text])))
);

ALTER TABLE ONLY public.payment_references FORCE ROW LEVEL SECURITY;


--
-- Name: plants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.plants (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    legal_entity_id uuid NOT NULL,
    code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    timezone character varying(64) DEFAULT 'America/Chicago'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.plants FORCE ROW LEVEL SECURITY;


--
-- Name: purchase_order_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.purchase_order_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    purchase_order_id uuid NOT NULL,
    line_number integer NOT NULL,
    external_line_id character varying(120),
    material_sku character varying(100) NOT NULL,
    material_description character varying(255) NOT NULL,
    source_uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    uom_conversion_factor numeric(18,6) DEFAULT 1.000000 NOT NULL,
    ordered_qty numeric(18,4) NOT NULL,
    po_unit_price numeric(18,4) NOT NULL,
    source_line_total numeric(18,4) NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    inspection_required boolean DEFAULT true NOT NULL,
    expected_delivery_date date,
    line_status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    line_type character varying(16) DEFAULT 'GOODS'::character varying NOT NULL,
    billing_model character varying(32),
    service_code character varying(100),
    CONSTRAINT ck_po_lines_billing_model CHECK (((billing_model IS NULL) OR ((billing_model)::text = ANY (ARRAY[('FIXED_FEE'::character varying)::text, ('TIME_AND_MATERIALS'::character varying)::text, ('MILESTONE'::character varying)::text, ('RECURRING_AMC'::character varying)::text, ('UNIT_RATE'::character varying)::text])))),
    CONSTRAINT ck_po_lines_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_po_lines_price_nonneg CHECK ((po_unit_price >= (0)::numeric)),
    CONSTRAINT ck_po_lines_qty_pos CHECK ((ordered_qty > (0)::numeric)),
    CONSTRAINT ck_po_lines_status CHECK (((line_status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('PARTIALLY_DELIVERED'::character varying)::text, ('DELIVERED'::character varying)::text, ('CLOSED'::character varying)::text, ('CANCELLED'::character varying)::text]))),
    CONSTRAINT ck_po_lines_total_nonneg CHECK ((source_line_total >= (0)::numeric)),
    CONSTRAINT ck_po_lines_type CHECK (((line_type)::text = ANY (ARRAY[('GOODS'::character varying)::text, ('SERVICE'::character varying)::text]))),
    CONSTRAINT ck_po_lines_uom_factor_pos CHECK ((uom_conversion_factor > (0)::numeric))
);

ALTER TABLE ONLY public.purchase_order_lines FORCE ROW LEVEL SECURITY;


--
-- Name: purchase_orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.purchase_orders (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    plant_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    po_number character varying(100) NOT NULL,
    po_status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    source_total_amount numeric(18,4) NOT NULL,
    order_date date NOT NULL,
    expected_delivery_date date,
    buyer_name character varying(200),
    payment_terms character varying(64),
    incoterms character varying(32),
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    order_category character varying(16) DEFAULT 'GOODS'::character varying NOT NULL,
    CONSTRAINT ck_po_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_po_order_category CHECK (((order_category)::text = ANY (ARRAY[('GOODS'::character varying)::text, ('SERVICE'::character varying)::text, ('MIXED'::character varying)::text]))),
    CONSTRAINT ck_po_status CHECK (((po_status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('ACKNOWLEDGED'::character varying)::text, ('PARTIALLY_DELIVERED'::character varying)::text, ('DELIVERED'::character varying)::text, ('DELAYED'::character varying)::text, ('CLOSED'::character varying)::text, ('CANCELLED'::character varying)::text]))),
    CONSTRAINT ck_po_total_nonneg CHECK ((source_total_amount >= (0)::numeric))
);

ALTER TABLE ONLY public.purchase_orders FORCE ROW LEVEL SECURITY;


--
-- Name: quality_inspections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.quality_inspections (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    purchase_order_id uuid NOT NULL,
    goods_receipt_id uuid NOT NULL,
    goods_receipt_line_id uuid,
    plant_id uuid,
    certificate_document_id uuid,
    supersedes_inspection_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    inspection_lot_number character varying(100) NOT NULL,
    material_sku character varying(100) NOT NULL,
    source_uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    uom character varying(32) DEFAULT 'EA'::character varying NOT NULL,
    inspected_qty numeric(18,4) NOT NULL,
    accepted_qty numeric(18,4) DEFAULT 0.0000 NOT NULL,
    rejected_qty numeric(18,4) DEFAULT 0.0000 NOT NULL,
    measured_spec character varying(255),
    required_spec character varying(255),
    inspector_name character varying(200),
    inspection_date date NOT NULL,
    disposition character varying(32) DEFAULT 'PENDING_INSPECTION'::character varying NOT NULL,
    certificate_ref character varying(120),
    is_latest boolean DEFAULT true NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    CONSTRAINT ck_qms_insp_disposition CHECK (((disposition)::text = ANY (ARRAY[('PENDING_INSPECTION'::character varying)::text, ('PASSED'::character varying)::text, ('QUALITY_HOLD'::character varying)::text, ('INSPECTION_FAILED'::character varying)::text, ('SUPERSEDED'::character varying)::text]))),
    CONSTRAINT ck_qms_insp_no_self_supersede CHECK (((supersedes_inspection_id IS NULL) OR (supersedes_inspection_id <> id))),
    CONSTRAINT ck_qms_insp_qty_bounds CHECK (((inspected_qty >= (0)::numeric) AND (accepted_qty >= (0)::numeric) AND (rejected_qty >= (0)::numeric) AND ((accepted_qty + rejected_qty) <= inspected_qty)))
);

ALTER TABLE ONLY public.quality_inspections FORCE ROW LEVEL SECURITY;


--
-- Name: quarantined_records; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.quarantined_records (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid NOT NULL,
    ingestion_event_id uuid,
    source_entity_type character varying(48) NOT NULL,
    external_record_id character varying(160) NOT NULL,
    quarantine_reason_code character varying(64) NOT NULL,
    reason_detail text NOT NULL,
    validation_errors jsonb DEFAULT '[]'::jsonb NOT NULL,
    raw_payload jsonb NOT NULL,
    resolution_status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    resolved_supplier_id uuid,
    resolved_contract_id uuid,
    resolved_by_id uuid,
    resolved_at timestamp with time zone,
    reprocessed_batch_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    resolution_note text,
    CONSTRAINT ck_quarantined_resolution_status CHECK (((resolution_status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('MAPPED_PENDING_REPLAY'::character varying)::text, ('REPROCESSED'::character varying)::text, ('SUPPRESSED'::character varying)::text])))
);

ALTER TABLE ONLY public.quarantined_records FORCE ROW LEVEL SECURITY;


--
-- Name: recovery_claims; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.recovery_claims (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    case_id uuid NOT NULL,
    claim_ref character varying(64) NOT NULL,
    mechanism character varying(64) NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    claim_amount numeric(18,4) NOT NULL,
    adjustment_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    recovered_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    status character varying(64) DEFAULT 'Identified'::character varying NOT NULL,
    settlement_ref character varying(120),
    is_simulated boolean DEFAULT true NOT NULL,
    due_date date NOT NULL,
    finance_owner character varying(200) DEFAULT 'Richard Sterling'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_recovery_claim_positive CHECK ((claim_amount > (0)::numeric)),
    CONSTRAINT ck_recovery_recovered_nonneg CHECK ((recovered_amount >= (0)::numeric))
);

ALTER TABLE ONLY public.recovery_claims FORCE ROW LEVEL SECURITY;


--
-- Name: revoked_tokens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.revoked_tokens (
    jti uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    expires_at timestamp with time zone NOT NULL,
    revoked_at timestamp with time zone DEFAULT now() NOT NULL,
    reason character varying(120) DEFAULT 'user_logout'::character varying NOT NULL
);

ALTER TABLE ONLY public.revoked_tokens FORCE ROW LEVEL SECURITY;


--
-- Name: service_entry_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_entry_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    service_entry_sheet_id uuid NOT NULL,
    purchase_order_line_id uuid,
    rate_card_id uuid,
    milestone_id uuid,
    line_number integer NOT NULL,
    external_line_id character varying(120),
    service_code character varying(100) NOT NULL,
    role_or_skill_tier character varying(100),
    description character varying(255) NOT NULL,
    source_uom character varying(32) DEFAULT 'HR'::character varying NOT NULL,
    uom character varying(32) DEFAULT 'HR'::character varying NOT NULL,
    uom_conversion_factor numeric(18,6) DEFAULT 1.000000 NOT NULL,
    submitted_qty numeric(18,4) NOT NULL,
    accepted_qty numeric(18,4) DEFAULT 0.0000 NOT NULL,
    rejected_qty numeric(18,4) DEFAULT 0.0000 NOT NULL,
    pending_qty numeric(18,4) DEFAULT 0.0000 NOT NULL,
    source_unit_rate numeric(18,4) NOT NULL,
    source_line_amount numeric(18,4) NOT NULL,
    normalized_line_amount numeric(18,4) NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_ses_line_amounts_nonneg CHECK (((source_unit_rate >= (0)::numeric) AND (source_line_amount >= (0)::numeric) AND (normalized_line_amount >= (0)::numeric))),
    CONSTRAINT ck_svc_ses_line_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_svc_ses_line_disjoint_qty_sum CHECK ((((accepted_qty + rejected_qty) + pending_qty) = submitted_qty)),
    CONSTRAINT ck_svc_ses_line_qtys_nonneg CHECK (((accepted_qty >= (0)::numeric) AND (rejected_qty >= (0)::numeric) AND (pending_qty >= (0)::numeric))),
    CONSTRAINT ck_svc_ses_line_sub_pos CHECK ((submitted_qty > (0)::numeric)),
    CONSTRAINT ck_svc_ses_line_uom_factor_pos CHECK ((uom_conversion_factor > (0)::numeric))
);

ALTER TABLE ONLY public.service_entry_lines FORCE ROW LEVEL SECURITY;


--
-- Name: service_entry_sheets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_entry_sheets (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    purchase_order_id uuid,
    work_order_id uuid,
    plant_id uuid,
    completion_certificate_doc_id uuid,
    supersedes_ses_id uuid,
    source_system_id uuid NOT NULL,
    ingested_event_id uuid,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    ses_number character varying(100) NOT NULL,
    service_period_start date NOT NULL,
    service_period_end date NOT NULL,
    submitted_at timestamp with time zone,
    acceptance_status character varying(32) DEFAULT 'PENDING_ACCEPTANCE'::character varying NOT NULL,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    source_submitted_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    source_accepted_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    source_rejected_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    source_pending_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    accepted_by_name character varying(200),
    accepted_at timestamp with time zone,
    rejection_reason text,
    is_latest boolean DEFAULT true NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_ses_acceptance_status CHECK (((acceptance_status)::text = ANY (ARRAY[('SUBMITTED'::character varying)::text, ('PENDING_ACCEPTANCE'::character varying)::text, ('PARTIALLY_ACCEPTED'::character varying)::text, ('ACCEPTED'::character varying)::text, ('REJECTED'::character varying)::text, ('REVERSED'::character varying)::text, ('SUPERSEDED'::character varying)::text]))),
    CONSTRAINT ck_svc_ses_accepted_requires_ts CHECK ((((acceptance_status)::text <> 'ACCEPTED'::text) OR (accepted_at IS NOT NULL))),
    CONSTRAINT ck_svc_ses_amounts_nonneg CHECK (((source_submitted_amount >= (0)::numeric) AND (source_accepted_amount >= (0)::numeric) AND (source_rejected_amount >= (0)::numeric) AND (source_pending_amount >= (0)::numeric))),
    CONSTRAINT ck_svc_ses_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_svc_ses_no_self_supersede CHECK (((supersedes_ses_id IS NULL) OR (supersedes_ses_id <> id))),
    CONSTRAINT ck_svc_ses_period_bounds CHECK ((service_period_end >= service_period_start))
);

ALTER TABLE ONLY public.service_entry_sheets FORCE ROW LEVEL SECURITY;


--
-- Name: service_incidents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_incidents (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    work_order_id uuid,
    plant_id uuid,
    repeat_of_incident_id uuid,
    source_system_id uuid NOT NULL,
    ingested_event_id uuid,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    incident_number character varying(100) NOT NULL,
    incident_category character varying(100) DEFAULT 'EQUIPMENT_BREAKDOWN'::character varying NOT NULL,
    asset_tag character varying(120),
    service_location character varying(200),
    severity character varying(24) DEFAULT 'P2_HIGH'::character varying NOT NULL,
    opened_at timestamp with time zone NOT NULL,
    acknowledged_at timestamp with time zone,
    responded_at timestamp with time zone,
    resolved_at timestamp with time zone,
    closed_at timestamp with time zone,
    downtime_minutes numeric(14,4) DEFAULT 0.0000 NOT NULL,
    excused_downtime_minutes numeric(14,4) DEFAULT 0.0000 NOT NULL,
    fault_attribution character varying(32) DEFAULT 'UNASSIGNED'::character varying NOT NULL,
    reopen_count integer DEFAULT 0 NOT NULL,
    incident_status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    root_cause_summary text DEFAULT ''::text NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_inc_attribution CHECK (((fault_attribution)::text = ANY (ARRAY[('SUPPLIER_ATTRIBUTABLE'::character varying)::text, ('CUSTOMER_ATTRIBUTABLE'::character varying)::text, ('THIRD_PARTY'::character varying)::text, ('FORCE_MAJEURE'::character varying)::text, ('UNASSIGNED'::character varying)::text]))),
    CONSTRAINT ck_svc_inc_downtime_bounds CHECK (((downtime_minutes >= (0)::numeric) AND (excused_downtime_minutes >= (0)::numeric) AND (excused_downtime_minutes <= downtime_minutes))),
    CONSTRAINT ck_svc_inc_no_self_repeat CHECK (((repeat_of_incident_id IS NULL) OR (repeat_of_incident_id <> id))),
    CONSTRAINT ck_svc_inc_reopen_nonneg CHECK ((reopen_count >= 0)),
    CONSTRAINT ck_svc_inc_severity CHECK (((severity)::text = ANY (ARRAY[('P1_CRITICAL'::character varying)::text, ('P2_HIGH'::character varying)::text, ('P3_MEDIUM'::character varying)::text, ('P4_LOW'::character varying)::text]))),
    CONSTRAINT ck_svc_inc_status CHECK (((incident_status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('ACKNOWLEDGED'::character varying)::text, ('RESPONDED'::character varying)::text, ('RESOLVED'::character varying)::text, ('REOPENED'::character varying)::text, ('CLOSED'::character varying)::text, ('CANCELLED'::character varying)::text])))
);

ALTER TABLE ONLY public.service_incidents FORCE ROW LEVEL SECURITY;


--
-- Name: service_milestones; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_milestones (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    purchase_order_id uuid,
    purchase_order_line_id uuid,
    work_order_id uuid,
    deliverable_doc_id uuid,
    source_system_id uuid NOT NULL,
    ingested_event_id uuid,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    milestone_code character varying(64) NOT NULL,
    title character varying(255) NOT NULL,
    description text DEFAULT ''::text NOT NULL,
    sequence_order integer DEFAULT 1 NOT NULL,
    planned_due_date date NOT NULL,
    actual_delivered_date date,
    submitted_at timestamp with time zone,
    weight_pct numeric(7,4),
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    planned_amount numeric(18,4) NOT NULL,
    milestone_status character varying(32) DEFAULT 'PLANNED'::character varying NOT NULL,
    acceptance_status character varying(32) DEFAULT 'PENDING'::character varying NOT NULL,
    accepted_by_name character varying(200),
    accepted_at timestamp with time zone,
    rejection_reason text,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_ms_acceptance_status CHECK (((acceptance_status)::text = ANY (ARRAY[('PENDING'::character varying)::text, ('ACCEPTED'::character varying)::text, ('REJECTED'::character varying)::text, ('WAIVED'::character varying)::text]))),
    CONSTRAINT ck_svc_ms_accepted_requires_ts CHECK ((((acceptance_status)::text <> 'ACCEPTED'::text) OR (accepted_at IS NOT NULL))),
    CONSTRAINT ck_svc_ms_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_svc_ms_planned_nonneg CHECK ((planned_amount >= (0)::numeric)),
    CONSTRAINT ck_svc_ms_status CHECK (((milestone_status)::text = ANY (ARRAY[('PLANNED'::character varying)::text, ('IN_PROGRESS'::character varying)::text, ('SUBMITTED'::character varying)::text, ('ACCEPTED'::character varying)::text, ('REJECTED'::character varying)::text, ('DELAYED'::character varying)::text, ('WAIVED'::character varying)::text]))),
    CONSTRAINT ck_svc_ms_weight_bounds CHECK (((weight_pct IS NULL) OR ((weight_pct >= (0)::numeric) AND (weight_pct <= (100)::numeric))))
);

ALTER TABLE ONLY public.service_milestones FORCE ROW LEVEL SECURITY;


--
-- Name: service_rate_cards; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_rate_cards (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    contract_version_id uuid,
    plant_id uuid,
    source_system_id uuid,
    ingested_event_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    rate_card_code character varying(64) NOT NULL,
    service_code character varying(100) NOT NULL,
    service_category character varying(64) NOT NULL,
    description character varying(255) NOT NULL,
    role_or_skill_tier character varying(100),
    pricing_model character varying(32) DEFAULT 'HOURLY'::character varying NOT NULL,
    billing_unit character varying(32) DEFAULT 'HR'::character varying NOT NULL,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    contracted_rate numeric(18,4) NOT NULL,
    overtime_multiplier numeric(8,4) DEFAULT 1.0000 NOT NULL,
    weekend_holiday_multiplier numeric(8,4) DEFAULT 1.0000 NOT NULL,
    max_tolerance_pct numeric(7,4) DEFAULT 0.0000 NOT NULL,
    nte_cap_amount numeric(18,4),
    effective_from date NOT NULL,
    effective_to date,
    activation_state character varying(32) DEFAULT 'DRAFT_AI_EXTRACTED'::character varying NOT NULL,
    verified_by_id uuid,
    verified_at timestamp with time zone,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_rc_activation_state CHECK (((activation_state)::text = ANY (ARRAY[('DRAFT_AI_EXTRACTED'::character varying)::text, ('VERIFIED_ACTIVE'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('INACTIVE'::character varying)::text]))),
    CONSTRAINT ck_svc_rc_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_svc_rc_effective_dates CHECK (((effective_to IS NULL) OR (effective_to >= effective_from))),
    CONSTRAINT ck_svc_rc_nte_nonneg CHECK (((nte_cap_amount IS NULL) OR (nte_cap_amount >= (0)::numeric))),
    CONSTRAINT ck_svc_rc_ot_mult_min CHECK ((overtime_multiplier >= (1)::numeric)),
    CONSTRAINT ck_svc_rc_pricing_model CHECK (((pricing_model)::text = ANY (ARRAY[('FIXED_PRICE'::character varying)::text, ('HOURLY'::character varying)::text, ('DAILY'::character varying)::text, ('PER_VISIT'::character varying)::text, ('PER_UNIT'::character varying)::text, ('MILESTONE'::character varying)::text, ('RECURRING_RETAINER'::character varying)::text]))),
    CONSTRAINT ck_svc_rc_rate_nonneg CHECK ((contracted_rate >= (0)::numeric)),
    CONSTRAINT ck_svc_rc_tol_bounds CHECK (((max_tolerance_pct >= (0)::numeric) AND (max_tolerance_pct <= (100)::numeric))),
    CONSTRAINT ck_svc_rc_wknd_mult_min CHECK ((weekend_holiday_multiplier >= (1)::numeric))
);

ALTER TABLE ONLY public.service_rate_cards FORCE ROW LEVEL SECURITY;


--
-- Name: service_sla_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_sla_definitions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    contract_version_id uuid,
    obligation_id uuid,
    source_system_id uuid,
    ingested_event_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    sla_code character varying(64) NOT NULL,
    metric_name character varying(200) NOT NULL,
    metric_type character varying(48) NOT NULL,
    severity_scope character varying(24) DEFAULT 'ALL'::character varying NOT NULL,
    comparison_operator character varying(8) DEFAULT 'LTE'::character varying NOT NULL,
    target_value numeric(18,4) NOT NULL,
    measurement_unit character varying(32) DEFAULT 'HOURS'::character varying NOT NULL,
    measurement_window character varying(24) DEFAULT 'MONTHLY'::character varying NOT NULL,
    time_basis character varying(24) DEFAULT 'CALENDAR_HOURS'::character varying NOT NULL,
    response_threshold_hours numeric(10,4),
    resolution_threshold_hours numeric(10,4),
    applicable_service_scope text DEFAULT ''::text NOT NULL,
    exclusion_policy_ref character varying(200),
    penalty_model character varying(32) DEFAULT 'NONE'::character varying NOT NULL,
    credit_rate_pct numeric(7,4),
    fixed_credit_amount numeric(18,4),
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    max_credit_cap_pct numeric(7,4),
    grace_breaches_allowed integer DEFAULT 0 NOT NULL,
    tiered_credit_schedule jsonb DEFAULT '[]'::jsonb NOT NULL,
    effective_from date NOT NULL,
    effective_to date,
    activation_state character varying(32) DEFAULT 'DRAFT_AI_EXTRACTED'::character varying NOT NULL,
    verified_by_id uuid,
    verified_at timestamp with time zone,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_sla_def_activation_state CHECK (((activation_state)::text = ANY (ARRAY[('DRAFT_AI_EXTRACTED'::character varying)::text, ('VERIFIED_ACTIVE'::character varying)::text, ('SUPERSEDED'::character varying)::text, ('INACTIVE'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_cap_pct_bounds CHECK (((max_credit_cap_pct IS NULL) OR ((max_credit_cap_pct >= (0)::numeric) AND (max_credit_cap_pct <= (100)::numeric)))),
    CONSTRAINT ck_svc_sla_def_credit_pct_bounds CHECK (((credit_rate_pct IS NULL) OR ((credit_rate_pct >= (0)::numeric) AND (credit_rate_pct <= (100)::numeric)))),
    CONSTRAINT ck_svc_sla_def_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_effective_dates CHECK (((effective_to IS NULL) OR (effective_to >= effective_from))),
    CONSTRAINT ck_svc_sla_def_fixed_credit_nonneg CHECK (((fixed_credit_amount IS NULL) OR (fixed_credit_amount >= (0)::numeric))),
    CONSTRAINT ck_svc_sla_def_grace_nonneg CHECK ((grace_breaches_allowed >= 0)),
    CONSTRAINT ck_svc_sla_def_metric_type CHECK (((metric_type)::text = ANY (ARRAY[('RESPONSE_TIME_HOURS'::character varying)::text, ('RESOLUTION_TIME_HOURS'::character varying)::text, ('AVAILABILITY_PCT'::character varying)::text, ('PM_COMPLETION_PCT'::character varying)::text, ('ON_TIME_ARRIVAL_PCT'::character varying)::text, ('DEFECT_REWORK_RATE_PCT'::character varying)::text, ('HEADCOUNT_FILL_PCT'::character varying)::text, ('MILESTONE_ON_TIME'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_operator CHECK (((comparison_operator)::text = ANY (ARRAY[('LTE'::character varying)::text, ('GTE'::character varying)::text, ('LT'::character varying)::text, ('GT'::character varying)::text, ('EQ'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_penalty_model CHECK (((penalty_model)::text = ANY (ARRAY[('NONE'::character varying)::text, ('FIXED_AMOUNT'::character varying)::text, ('PCT_OF_PERIOD_FEE'::character varying)::text, ('PCT_OF_WORK_ORDER'::character varying)::text, ('TIERED_SCHEDULE'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_res_nonneg CHECK (((resolution_threshold_hours IS NULL) OR (resolution_threshold_hours >= (0)::numeric))),
    CONSTRAINT ck_svc_sla_def_resp_nonneg CHECK (((response_threshold_hours IS NULL) OR (response_threshold_hours >= (0)::numeric))),
    CONSTRAINT ck_svc_sla_def_severity_scope CHECK (((severity_scope)::text = ANY (ARRAY[('ALL'::character varying)::text, ('P1_CRITICAL'::character varying)::text, ('P2_HIGH'::character varying)::text, ('P3_MEDIUM'::character varying)::text, ('P4_LOW'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_time_basis CHECK (((time_basis)::text = ANY (ARRAY[('CALENDAR_HOURS'::character varying)::text, ('BUSINESS_HOURS'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_def_window CHECK (((measurement_window)::text = ANY (ARRAY[('PER_INCIDENT'::character varying)::text, ('PER_WORK_ORDER'::character varying)::text, ('MONTHLY'::character varying)::text, ('QUARTERLY'::character varying)::text, ('ANNUAL'::character varying)::text])))
);

ALTER TABLE ONLY public.service_sla_definitions FORCE ROW LEVEL SECURITY;


--
-- Name: service_sla_measurements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_sla_measurements (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    sla_definition_id uuid NOT NULL,
    work_order_id uuid,
    incident_id uuid,
    plant_id uuid,
    evidence_doc_id uuid,
    supersedes_measurement_id uuid,
    source_system_id uuid NOT NULL,
    ingested_event_id uuid,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    measurement_code character varying(100) NOT NULL,
    period_start date NOT NULL,
    period_end date NOT NULL,
    measured_value numeric(18,4) NOT NULL,
    target_value_snapshot numeric(18,4),
    measurement_unit character varying(32) DEFAULT 'HOURS'::character varying NOT NULL,
    measurement_basis character varying(24) DEFAULT 'CALENDAR_HOURS'::character varying NOT NULL,
    sample_size integer DEFAULT 1 NOT NULL,
    source_reported_result character varying(24) DEFAULT 'PENDING'::character varying NOT NULL,
    verification_status character varying(24) DEFAULT 'UNVERIFIED'::character varying NOT NULL,
    is_latest boolean DEFAULT true NOT NULL,
    waiver_or_excuse_note text,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_sla_m_basis CHECK (((measurement_basis)::text = ANY (ARRAY[('CALENDAR_HOURS'::character varying)::text, ('BUSINESS_HOURS'::character varying)::text, ('COUNT'::character varying)::text, ('PERCENTAGE'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_m_no_self_supersede CHECK (((supersedes_measurement_id IS NULL) OR (supersedes_measurement_id <> id))),
    CONSTRAINT ck_svc_sla_m_period_bounds CHECK ((period_end >= period_start)),
    CONSTRAINT ck_svc_sla_m_sample_nonneg CHECK ((sample_size >= 0)),
    CONSTRAINT ck_svc_sla_m_src_result CHECK (((source_reported_result)::text = ANY (ARRAY[('MET'::character varying)::text, ('BREACHED'::character varying)::text, ('EXCUSED'::character varying)::text, ('PENDING'::character varying)::text, ('UNKNOWN'::character varying)::text]))),
    CONSTRAINT ck_svc_sla_m_verif_status CHECK (((verification_status)::text = ANY (ARRAY[('UNVERIFIED'::character varying)::text, ('VERIFIED'::character varying)::text, ('DISPUTED'::character varying)::text, ('EXCUSED'::character varying)::text, ('WAIVED'::character varying)::text, ('SUPERSEDED'::character varying)::text])))
);

ALTER TABLE ONLY public.service_sla_measurements FORCE ROW LEVEL SECURITY;


--
-- Name: service_timesheets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_timesheets (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    purchase_order_id uuid,
    work_order_id uuid,
    service_entry_sheet_id uuid,
    service_entry_line_id uuid,
    rate_card_id uuid,
    plant_id uuid,
    source_system_id uuid NOT NULL,
    ingested_event_id uuid,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    timesheet_ref character varying(100) NOT NULL,
    worker_external_id character varying(100) NOT NULL,
    worker_role_tier character varying(100) NOT NULL,
    work_date date NOT NULL,
    shift_start_at timestamp with time zone,
    shift_end_at timestamp with time zone,
    billing_unit character varying(32) DEFAULT 'HR'::character varying NOT NULL,
    regular_hours numeric(10,4) DEFAULT 0.0000 NOT NULL,
    overtime_hours numeric(10,4) DEFAULT 0.0000 NOT NULL,
    holiday_hours numeric(10,4) DEFAULT 0.0000 NOT NULL,
    submitted_hours numeric(10,4) DEFAULT 0.0000 NOT NULL,
    approved_hours numeric(10,4) DEFAULT 0.0000 NOT NULL,
    approval_status character varying(32) DEFAULT 'SUBMITTED'::character varying NOT NULL,
    approved_by_name character varying(200),
    approved_at timestamp with time zone,
    attendance_evidence_verified boolean DEFAULT false NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_ts_approval_status CHECK (((approval_status)::text = ANY (ARRAY[('SUBMITTED'::character varying)::text, ('APPROVED'::character varying)::text, ('REJECTED'::character varying)::text, ('DISPUTED'::character varying)::text, ('SUPERSEDED'::character varying)::text]))),
    CONSTRAINT ck_svc_ts_approved_le_sub CHECK ((approved_hours <= submitted_hours)),
    CONSTRAINT ck_svc_ts_daily_cap CHECK ((submitted_hours <= 24.0000)),
    CONSTRAINT ck_svc_ts_hours_nonneg CHECK (((regular_hours >= (0)::numeric) AND (overtime_hours >= (0)::numeric) AND (holiday_hours >= (0)::numeric) AND (submitted_hours >= (0)::numeric) AND (approved_hours >= (0)::numeric))),
    CONSTRAINT ck_svc_ts_submitted_sum CHECK ((submitted_hours = ((regular_hours + overtime_hours) + holiday_hours)))
);

ALTER TABLE ONLY public.service_timesheets FORCE ROW LEVEL SECURITY;


--
-- Name: service_work_orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.service_work_orders (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    purchase_order_id uuid,
    purchase_order_line_id uuid,
    plant_id uuid,
    parent_work_order_id uuid,
    source_system_id uuid NOT NULL,
    ingested_event_id uuid,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    work_order_number character varying(100) NOT NULL,
    service_code character varying(100),
    service_category character varying(64) DEFAULT 'EQUIPMENT_MAINTENANCE'::character varying NOT NULL,
    work_order_type character varying(32) DEFAULT 'PREVENTIVE'::character varying NOT NULL,
    billing_model character varying(32) DEFAULT 'TIME_AND_MATERIALS'::character varying NOT NULL,
    priority character varying(24) DEFAULT 'P3_MEDIUM'::character varying NOT NULL,
    asset_tag character varying(120),
    service_location character varying(200),
    service_scope text NOT NULL,
    scheduled_start_at timestamp with time zone,
    scheduled_end_at timestamp with time zone,
    actual_start_at timestamp with time zone,
    actual_completed_at timestamp with time zone,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    estimated_amount numeric(18,4),
    is_rework boolean DEFAULT false NOT NULL,
    work_order_status character varying(32) DEFAULT 'SCHEDULED'::character varying NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_svc_wo_billing_model CHECK (((billing_model)::text = ANY (ARRAY[('FIXED_FEE'::character varying)::text, ('TIME_AND_MATERIALS'::character varying)::text, ('MILESTONE'::character varying)::text, ('RECURRING_AMC'::character varying)::text, ('UNIT_RATE'::character varying)::text]))),
    CONSTRAINT ck_svc_wo_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_svc_wo_est_nonneg CHECK (((estimated_amount IS NULL) OR (estimated_amount >= (0)::numeric))),
    CONSTRAINT ck_svc_wo_no_self_parent CHECK (((parent_work_order_id IS NULL) OR (parent_work_order_id <> id))),
    CONSTRAINT ck_svc_wo_priority CHECK (((priority)::text = ANY (ARRAY[('P1_CRITICAL'::character varying)::text, ('P2_HIGH'::character varying)::text, ('P3_MEDIUM'::character varying)::text, ('P4_LOW'::character varying)::text]))),
    CONSTRAINT ck_svc_wo_status CHECK (((work_order_status)::text = ANY (ARRAY[('SCHEDULED'::character varying)::text, ('DISPATCHED'::character varying)::text, ('IN_PROGRESS'::character varying)::text, ('PARTIALLY_COMPLETED'::character varying)::text, ('COMPLETED'::character varying)::text, ('ACCEPTED'::character varying)::text, ('REJECTED'::character varying)::text, ('CANCELLED'::character varying)::text]))),
    CONSTRAINT ck_svc_wo_type CHECK (((work_order_type)::text = ANY (ARRAY[('PREVENTIVE'::character varying)::text, ('CORRECTIVE'::character varying)::text, ('EMERGENCY'::character varying)::text, ('INSTALLATION'::character varying)::text, ('MANAGED_RECURRING'::character varying)::text, ('MILESTONE_PROJECT'::character varying)::text, ('MANPOWER'::character varying)::text, ('LOGISTICS'::character varying)::text])))
);

ALTER TABLE ONLY public.service_work_orders FORCE ROW LEVEL SECURITY;


--
-- Name: source_retrieval_audit; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.source_retrieval_audit (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid,
    job_id uuid NOT NULL,
    attempt_id uuid,
    connector_code character varying(64) NOT NULL,
    entity_type character varying(64) NOT NULL,
    action character varying(64) NOT NULL,
    actor_name character varying(200) DEFAULT 'System'::character varying NOT NULL,
    cursor_or_page character varying(256),
    records_retrieved integer DEFAULT 0 NOT NULL,
    http_status integer,
    response_digest_sha256 character varying(64),
    outcome character varying(24) NOT NULL,
    details text DEFAULT ''::text NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_src_ret_audit_outcome CHECK (((outcome)::text = ANY (ARRAY[('SUCCESS'::character varying)::text, ('WARNING'::character varying)::text, ('FAILED'::character varying)::text, ('QUARANTINED'::character varying)::text, ('CANCELLED'::character varying)::text])))
);

ALTER TABLE ONLY public.source_retrieval_audit FORCE ROW LEVEL SECURITY;


--
-- Name: source_sync_checkpoints; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.source_sync_checkpoints (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    source_system_id uuid NOT NULL,
    source_entity_type character varying(48) NOT NULL,
    last_watermark_ts timestamp with time zone,
    last_cursor_token character varying(512),
    last_batch_id uuid,
    last_successful_sync_at timestamp with time zone,
    consecutive_failures integer DEFAULT 0 NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_sync_checkpoints_failures_nonneg CHECK ((consecutive_failures >= 0))
);

ALTER TABLE ONLY public.source_sync_checkpoints FORCE ROW LEVEL SECURITY;


--
-- Name: source_systems; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.source_systems (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    system_code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    domain_type character varying(32) NOT NULL,
    vendor_type character varying(64) NOT NULL,
    integration_mode character varying(32) DEFAULT 'SIMULATED'::character varying NOT NULL,
    external_tenant_ref character varying(120),
    is_simulated boolean DEFAULT true NOT NULL,
    connection_status character varying(32) DEFAULT 'CONNECTED'::character varying NOT NULL,
    sync_schedule character varying(64),
    last_sync_at timestamp with time zone,
    config_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    last_error_code character varying(64),
    CONSTRAINT ck_source_systems_connection_status CHECK (((connection_status)::text = ANY (ARRAY[('CONNECTED'::character varying)::text, ('DEGRADED'::character varying)::text, ('DISCONNECTED'::character varying)::text, ('CREDENTIAL_EXPIRED'::character varying)::text, ('DISABLED'::character varying)::text]))),
    CONSTRAINT ck_source_systems_domain_type CHECK (((domain_type)::text = ANY (ARRAY[('ERP'::character varying)::text, ('QMS'::character varying)::text, ('EMAIL'::character varying)::text, ('DMS'::character varying)::text, ('CLM'::character varying)::text, ('WMS'::character varying)::text, ('CMMS'::character varying)::text, ('ITSM'::character varying)::text, ('EAM'::character varying)::text, ('WFM'::character varying)::text, ('TMS'::character varying)::text]))),
    CONSTRAINT ck_source_systems_integration_mode CHECK (((integration_mode)::text = ANY (ARRAY[('SIMULATED'::character varying)::text, ('REST_API'::character varying)::text, ('WEBHOOK'::character varying)::text, ('POLLING'::character varying)::text, ('SFTP'::character varying)::text, ('MANUAL_IMPORT'::character varying)::text])))
);

ALTER TABLE ONLY public.source_systems FORCE ROW LEVEL SECURITY;


--
-- Name: supplier_email_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.supplier_email_messages (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid,
    contract_id uuid,
    purchase_order_id uuid,
    linked_case_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    email_code character varying(64) NOT NULL,
    external_thread_id character varying(160) NOT NULL,
    in_reply_to_ref character varying(160),
    folder character varying(32) DEFAULT 'INBOX'::character varying NOT NULL,
    sender_address character varying(255) NOT NULL,
    sender_name character varying(200),
    recipient_addresses jsonb DEFAULT '[]'::jsonb NOT NULL,
    cc_addresses jsonb DEFAULT '[]'::jsonb NOT NULL,
    subject character varying(500) NOT NULL,
    body_preview text DEFAULT ''::text NOT NULL,
    body_text text DEFAULT ''::text NOT NULL,
    sent_at timestamp with time zone NOT NULL,
    is_flagged boolean DEFAULT false NOT NULL,
    evidence_relation character varying(32) DEFAULT 'UNCLASSIFIED'::character varying NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    work_order_id uuid,
    CONSTRAINT ck_email_evidence_relation CHECK (((evidence_relation)::text = ANY (ARRAY[('UNCLASSIFIED'::character varying)::text, ('SUPPORTS_CONTRACT'::character varying)::text, ('CONTRADICTS_CONTRACT'::character varying)::text, ('CLARIFICATION'::character varying)::text, ('INFORMATIONAL'::character varying)::text]))),
    CONSTRAINT ck_email_folder CHECK (((folder)::text = ANY (ARRAY[('INBOX'::character varying)::text, ('SENT'::character varying)::text, ('ARCHIVED'::character varying)::text])))
);

ALTER TABLE ONLY public.supplier_email_messages FORCE ROW LEVEL SECURITY;


--
-- Name: supplier_invoice_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.supplier_invoice_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    invoice_id uuid NOT NULL,
    purchase_order_line_id uuid,
    goods_receipt_line_id uuid,
    line_number integer NOT NULL,
    external_line_id character varying(120),
    charge_type character varying(32) DEFAULT 'GOODS'::character varying NOT NULL,
    material_sku character varying(100),
    description character varying(255) NOT NULL,
    source_uom character varying(32),
    uom character varying(32),
    uom_conversion_factor numeric(18,6) DEFAULT 1.000000 NOT NULL,
    billed_qty numeric(18,4) NOT NULL,
    billed_unit_price numeric(18,4) NOT NULL,
    tax_code character varying(32),
    tax_rate_pct numeric(7,4),
    source_line_subtotal numeric(18,4) NOT NULL,
    source_tax_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    source_line_total numeric(18,4) NOT NULL,
    signed_line_subtotal numeric(18,4) NOT NULL,
    signed_tax_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    signed_line_total numeric(18,4) NOT NULL,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    service_entry_line_id uuid,
    milestone_id uuid,
    rate_card_id uuid,
    CONSTRAINT ck_inv_lines_balance CHECK ((signed_line_total = (signed_line_subtotal + signed_tax_amount))),
    CONSTRAINT ck_inv_lines_charge_type CHECK (((charge_type)::text = ANY (ARRAY[('GOODS'::character varying)::text, ('SERVICE'::character varying)::text, ('SURCHARGE'::character varying)::text, ('FREIGHT'::character varying)::text, ('TAX_ADJUSTMENT'::character varying)::text, ('CREDIT_ADJUSTMENT'::character varying)::text, ('OTHER'::character varying)::text]))),
    CONSTRAINT ck_inv_lines_price_nonneg CHECK ((billed_unit_price >= (0)::numeric)),
    CONSTRAINT ck_inv_lines_qty_nonneg CHECK ((billed_qty >= (0)::numeric)),
    CONSTRAINT ck_inv_lines_tax_rate_bounds CHECK (((tax_rate_pct IS NULL) OR ((tax_rate_pct >= (0)::numeric) AND (tax_rate_pct <= (100)::numeric)))),
    CONSTRAINT ck_inv_lines_uom_factor_pos CHECK ((uom_conversion_factor > (0)::numeric))
);

ALTER TABLE ONLY public.supplier_invoice_lines FORCE ROW LEVEL SECURITY;


--
-- Name: supplier_invoices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.supplier_invoices (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    purchase_order_id uuid,
    related_invoice_id uuid,
    document_id uuid,
    source_system_id uuid NOT NULL,
    external_record_id character varying(160) NOT NULL,
    external_version character varying(64),
    invoice_number character varying(120) NOT NULL,
    document_type character varying(24) DEFAULT 'INVOICE'::character varying NOT NULL,
    po_number_ref character varying(100),
    grn_number_ref character varying(100),
    invoice_date date NOT NULL,
    due_date date,
    source_currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    source_subtotal_amount numeric(18,4) NOT NULL,
    source_tax_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    source_total_amount numeric(18,4) NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    signed_subtotal_amount numeric(18,4) NOT NULL,
    signed_tax_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    rounding_adjustment_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    signed_total_amount numeric(18,4) NOT NULL,
    source_invoice_status character varying(48) DEFAULT 'POSTED'::character varying NOT NULL,
    source_payment_status character varying(48) DEFAULT 'UNPAID'::character varying NOT NULL,
    duplicate_fingerprint character varying(64) NOT NULL,
    source_updated_at timestamp with time zone,
    first_seen_at timestamp with time zone DEFAULT now() NOT NULL,
    last_synced_at timestamp with time zone DEFAULT now() NOT NULL,
    ingested_event_id uuid,
    raw_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    invoice_domain character varying(16) DEFAULT 'GOODS'::character varying NOT NULL,
    work_order_id uuid,
    service_entry_sheet_id uuid,
    service_period_start date,
    service_period_end date,
    CONSTRAINT ck_inv_currency_iso4217 CHECK (((currency)::text = ANY (ARRAY[('AED'::character varying)::text, ('AFN'::character varying)::text, ('ALL'::character varying)::text, ('AMD'::character varying)::text, ('ANG'::character varying)::text, ('AOA'::character varying)::text, ('ARS'::character varying)::text, ('AUD'::character varying)::text, ('AWG'::character varying)::text, ('AZN'::character varying)::text, ('BAM'::character varying)::text, ('BBD'::character varying)::text, ('BDT'::character varying)::text, ('BGN'::character varying)::text, ('BHD'::character varying)::text, ('BIF'::character varying)::text, ('BMD'::character varying)::text, ('BND'::character varying)::text, ('BOB'::character varying)::text, ('BRL'::character varying)::text, ('BSD'::character varying)::text, ('BTN'::character varying)::text, ('BWP'::character varying)::text, ('BYN'::character varying)::text, ('BZD'::character varying)::text, ('CAD'::character varying)::text, ('CDF'::character varying)::text, ('CHF'::character varying)::text, ('CLP'::character varying)::text, ('CNY'::character varying)::text, ('COP'::character varying)::text, ('CRC'::character varying)::text, ('CUP'::character varying)::text, ('CVE'::character varying)::text, ('CZK'::character varying)::text, ('DJF'::character varying)::text, ('DKK'::character varying)::text, ('DOP'::character varying)::text, ('DZD'::character varying)::text, ('EGP'::character varying)::text, ('ERN'::character varying)::text, ('ETB'::character varying)::text, ('EUR'::character varying)::text, ('FJD'::character varying)::text, ('FKP'::character varying)::text, ('GBP'::character varying)::text, ('GEL'::character varying)::text, ('GHS'::character varying)::text, ('GIP'::character varying)::text, ('GMD'::character varying)::text, ('GNF'::character varying)::text, ('GTQ'::character varying)::text, ('GYD'::character varying)::text, ('HKD'::character varying)::text, ('HNL'::character varying)::text, ('HTG'::character varying)::text, ('HUF'::character varying)::text, ('IDR'::character varying)::text, ('ILS'::character varying)::text, ('INR'::character varying)::text, ('IQD'::character varying)::text, ('IRR'::character varying)::text, ('ISK'::character varying)::text, ('JMD'::character varying)::text, ('JOD'::character varying)::text, ('JPY'::character varying)::text, ('KES'::character varying)::text, ('KGS'::character varying)::text, ('KHR'::character varying)::text, ('KMF'::character varying)::text, ('KPW'::character varying)::text, ('KRW'::character varying)::text, ('KWD'::character varying)::text, ('KYD'::character varying)::text, ('KZT'::character varying)::text, ('LAK'::character varying)::text, ('LBP'::character varying)::text, ('LKR'::character varying)::text, ('LRD'::character varying)::text, ('LSL'::character varying)::text, ('LYD'::character varying)::text, ('MAD'::character varying)::text, ('MDL'::character varying)::text, ('MGA'::character varying)::text, ('MKD'::character varying)::text, ('MMK'::character varying)::text, ('MNT'::character varying)::text, ('MOP'::character varying)::text, ('MRU'::character varying)::text, ('MUR'::character varying)::text, ('MVR'::character varying)::text, ('MWK'::character varying)::text, ('MXN'::character varying)::text, ('MYR'::character varying)::text, ('MZN'::character varying)::text, ('NAD'::character varying)::text, ('NGN'::character varying)::text, ('NIO'::character varying)::text, ('NOK'::character varying)::text, ('NPR'::character varying)::text, ('NZD'::character varying)::text, ('OMR'::character varying)::text, ('PAB'::character varying)::text, ('PEN'::character varying)::text, ('PGK'::character varying)::text, ('PHP'::character varying)::text, ('PKR'::character varying)::text, ('PLN'::character varying)::text, ('PYG'::character varying)::text, ('QAR'::character varying)::text, ('RON'::character varying)::text, ('RSD'::character varying)::text, ('RUB'::character varying)::text, ('RWF'::character varying)::text, ('SAR'::character varying)::text, ('SBD'::character varying)::text, ('SCR'::character varying)::text, ('SDG'::character varying)::text, ('SEK'::character varying)::text, ('SGD'::character varying)::text, ('SHP'::character varying)::text, ('SLE'::character varying)::text, ('SOS'::character varying)::text, ('SRD'::character varying)::text, ('SSP'::character varying)::text, ('STN'::character varying)::text, ('SVC'::character varying)::text, ('SYP'::character varying)::text, ('SZL'::character varying)::text, ('THB'::character varying)::text, ('TJS'::character varying)::text, ('TMT'::character varying)::text, ('TND'::character varying)::text, ('TOP'::character varying)::text, ('TRY'::character varying)::text, ('TTD'::character varying)::text, ('TWD'::character varying)::text, ('TZS'::character varying)::text, ('UAH'::character varying)::text, ('UGX'::character varying)::text, ('USD'::character varying)::text, ('UYU'::character varying)::text, ('UZS'::character varying)::text, ('VED'::character varying)::text, ('VES'::character varying)::text, ('VND'::character varying)::text, ('VUV'::character varying)::text, ('WST'::character varying)::text, ('XAF'::character varying)::text, ('XCD'::character varying)::text, ('XOF'::character varying)::text, ('XPF'::character varying)::text, ('YER'::character varying)::text, ('ZAR'::character varying)::text, ('ZMW'::character varying)::text, ('ZWG'::character varying)::text]))),
    CONSTRAINT ck_inv_document_type CHECK (((document_type)::text = ANY (ARRAY[('INVOICE'::character varying)::text, ('CREDIT_NOTE'::character varying)::text, ('DEBIT_NOTE'::character varying)::text]))),
    CONSTRAINT ck_inv_domain CHECK (((invoice_domain)::text = ANY (ARRAY[('GOODS'::character varying)::text, ('SERVICE'::character varying)::text, ('MIXED'::character varying)::text]))),
    CONSTRAINT ck_inv_header_balance CHECK ((signed_total_amount = ((signed_subtotal_amount + signed_tax_amount) + rounding_adjustment_amount))),
    CONSTRAINT ck_inv_payment_status CHECK (((source_payment_status)::text = ANY (ARRAY[('UNPAID'::character varying)::text, ('PAYMENT_SCHEDULED'::character varying)::text, ('PAYMENT_HELD'::character varying)::text, ('PARTIALLY_PAID'::character varying)::text, ('PAID'::character varying)::text, ('CANCELLED'::character varying)::text]))),
    CONSTRAINT ck_inv_related_not_self CHECK (((related_invoice_id IS NULL) OR (related_invoice_id <> id))),
    CONSTRAINT ck_inv_related_only_memo CHECK (((((document_type)::text = 'INVOICE'::text) AND (related_invoice_id IS NULL)) OR ((document_type)::text = ANY (ARRAY[('CREDIT_NOTE'::character varying)::text, ('DEBIT_NOTE'::character varying)::text])))),
    CONSTRAINT ck_inv_service_period_bounds CHECK (((service_period_end IS NULL) OR (service_period_start IS NULL) OR (service_period_end >= service_period_start))),
    CONSTRAINT ck_inv_signed_convention CHECK (((((document_type)::text = ANY (ARRAY[('INVOICE'::character varying)::text, ('DEBIT_NOTE'::character varying)::text])) AND (signed_subtotal_amount >= (0)::numeric) AND (signed_tax_amount >= (0)::numeric) AND (signed_total_amount >= (0)::numeric)) OR (((document_type)::text = 'CREDIT_NOTE'::text) AND (signed_subtotal_amount <= (0)::numeric) AND (signed_tax_amount <= (0)::numeric) AND (signed_total_amount <= (0)::numeric)))),
    CONSTRAINT ck_inv_source_status CHECK (((source_invoice_status)::text = ANY (ARRAY[('POSTED'::character varying)::text, ('MATCHED'::character varying)::text, ('EXCEPTION_FLAGGED'::character varying)::text, ('DISPUTED'::character varying)::text, ('APPROVED'::character varying)::text, ('VOIDED'::character varying)::text, ('CANCELLED'::character varying)::text])))
);

ALTER TABLE ONLY public.supplier_invoices FORCE ROW LEVEL SECURITY;


--
-- Name: suppliers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.suppliers (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    code character varying(64) NOT NULL,
    legal_name character varying(255) NOT NULL,
    duns_number character varying(64),
    tax_id character varying(100),
    category character varying(120),
    tier character varying(64),
    status character varying(64) DEFAULT 'Active'::character varying NOT NULL,
    risk_level character varying(32) DEFAULT 'Low'::character varying NOT NULL,
    country character varying(100),
    region character varying(100),
    headquarters character varying(255),
    plants_served jsonb NOT NULL,
    annual_contracted_spend numeric(18,4) DEFAULT 0.0000 NOT NULL,
    compliance_score_pct numeric(6,2) DEFAULT 98.00 NOT NULL,
    on_time_delivery_pct numeric(6,2) DEFAULT 97.50 NOT NULL,
    quality_acceptance_pct numeric(6,2) DEFAULT 99.00 NOT NULL,
    last_audit_date date NOT NULL,
    primary_contact jsonb NOT NULL,
    account_owner character varying(200),
    iso_certifications jsonb NOT NULL,
    notes text DEFAULT ''::text NOT NULL,
    monitoring_enabled boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    legal_entity_id uuid,
    normalized_name character varying(255),
    record_origin character varying(16) DEFAULT 'MANUAL'::character varying NOT NULL,
    source_system_id uuid,
    external_record_id character varying(160),
    external_version character varying(64),
    source_updated_at timestamp with time zone,
    last_synced_at timestamp with time zone,
    last_source_payload_sha256 character varying(64),
    sync_status character varying(24) DEFAULT 'UNSYNCED'::character varying NOT NULL,
    identity_verification_status character varying(24) DEFAULT 'UNVERIFIED'::character varying NOT NULL,
    candidate_review_status character varying(24) DEFAULT 'NONE'::character varying NOT NULL,
    provenance_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_suppliers_candidate_review_status CHECK (((candidate_review_status)::text = ANY (ARRAY[('NONE'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('RESOLVED'::character varying)::text, ('CONFLICT'::character varying)::text]))),
    CONSTRAINT ck_suppliers_identity_verification_status CHECK (((identity_verification_status)::text = ANY (ARRAY[('UNVERIFIED'::character varying)::text, ('VERIFIED'::character varying)::text, ('CANDIDATE_REVIEW'::character varying)::text, ('REJECTED'::character varying)::text]))),
    CONSTRAINT ck_suppliers_record_origin CHECK (((record_origin)::text = ANY (ARRAY[('MANUAL'::character varying)::text, ('INTEGRATED'::character varying)::text, ('SEED'::character varying)::text]))),
    CONSTRAINT ck_suppliers_spend_nonneg CHECK ((annual_contracted_spend >= (0)::numeric)),
    CONSTRAINT ck_suppliers_sync_status CHECK (((sync_status)::text = ANY (ARRAY[('UNSYNCED'::character varying)::text, ('SYNCED'::character varying)::text, ('STALE_IGNORED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('CONFLICT'::character varying)::text, ('ERROR'::character varying)::text])))
);

ALTER TABLE ONLY public.suppliers FORCE ROW LEVEL SECURITY;


--
-- Name: transactions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.transactions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_id uuid NOT NULL,
    contract_id uuid,
    plant_id uuid,
    business_module character varying(64) NOT NULL,
    txn_type character varying(32) NOT NULL,
    source_system character varying(100) NOT NULL,
    external_txn_id character varying(120) NOT NULL,
    po_number character varying(100),
    txn_date date NOT NULL,
    quantity numeric(18,4) DEFAULT 0.0000 NOT NULL,
    accepted_quantity numeric(18,4) DEFAULT 0.0000 NOT NULL,
    unit_price numeric(18,4) DEFAULT 0.0000 NOT NULL,
    total_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency character varying(8) DEFAULT 'USD'::character varying NOT NULL,
    dedupe_hash character varying(64) NOT NULL,
    raw_metadata jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.transactions FORCE ROW LEVEL SECURITY;


--
-- Name: users; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.users (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    email character varying(255) NOT NULL,
    full_name character varying(200) NOT NULL,
    title character varying(200) NOT NULL,
    role character varying(64) NOT NULL,
    password_hash character varying(255) NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.users FORCE ROW LEVEL SECURITY;


--
-- Name: v4_amendment_approvals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_amendment_approvals (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_amendment_approvals FORCE ROW LEVEL SECURITY;


--
-- Name: v4_amendment_changes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_amendment_changes (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    amendment_id uuid NOT NULL,
    contract_line_id uuid,
    change_type character varying(32) NOT NULL,
    field_path character varying(160) NOT NULL,
    previous_value_json jsonb,
    new_value_json jsonb DEFAULT '{}'::jsonb NOT NULL,
    effective_date date NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_amd_chg_type CHECK (((change_type)::text = ANY (ARRAY[('PRICE_CHANGE'::character varying)::text, ('SCOPE_CHANGE'::character varying)::text, ('TERM_EXTENSION'::character varying)::text, ('SLA_CHANGE'::character varying)::text, ('PARTY_CHANGE'::character varying)::text, ('TERMINATION'::character varying)::text, ('OTHER'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_amendment_changes FORCE ROW LEVEL SECURITY;


--
-- Name: v4_amendment_signatories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_amendment_signatories (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    amendment_id uuid NOT NULL,
    signatory_name character varying(200) NOT NULL,
    signatory_title character varying(160) NOT NULL,
    party_side character varying(32) NOT NULL,
    authority_verified boolean DEFAULT false NOT NULL,
    doa_limit_amount numeric(18,4),
    signed_at timestamp with time zone,
    evidence_document_version_id uuid,
    CONSTRAINT ck_v4_amd_sig_side CHECK (((party_side)::text = ANY (ARRAY[('BUYER'::character varying)::text, ('SUPPLIER'::character varying)::text, ('THIRD_PARTY'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_amendment_signatories FORCE ROW LEVEL SECURITY;


--
-- Name: v4_approval_matrices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_approval_matrices (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    matrix_code character varying(64) NOT NULL,
    name character varying(160) NOT NULL,
    domain_scope character varying(32) DEFAULT 'RECOVERY_CLAIM'::character varying NOT NULL,
    min_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    max_amount numeric(18,4),
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    required_role_key character varying(80) NOT NULL,
    require_sod boolean DEFAULT true NOT NULL,
    sla_hours integer DEFAULT 48 NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT ck_v4_app_mat_min_nonneg CHECK ((min_amount >= (0)::numeric)),
    CONSTRAINT ck_v4_app_mat_range CHECK (((max_amount IS NULL) OR (max_amount >= min_amount)))
);

ALTER TABLE ONLY public.v4_approval_matrices FORCE ROW LEVEL SECURITY;


--
-- Name: v4_beneficial_ownership_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_beneficial_ownership_links (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_beneficial_ownership_links FORCE ROW LEVEL SECURITY;


--
-- Name: v4_business_units; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_business_units (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    corporate_org_id uuid NOT NULL,
    unit_code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    cost_center character varying(64),
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_business_units FORCE ROW LEVEL SECURITY;


--
-- Name: v4_case_findings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_case_findings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    case_id uuid NOT NULL,
    finding_id uuid NOT NULL,
    link_reason character varying(200) DEFAULT 'ESCALATED_FINDING'::character varying NOT NULL,
    linked_by_actor character varying(120) DEFAULT 'SYSTEM'::character varying NOT NULL,
    linked_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_case_findings FORCE ROW LEVEL SECURITY;


--
-- Name: v4_case_sla_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_case_sla_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_case_sla_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_case_sla_policies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_case_sla_policies (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_case_sla_policies FORCE ROW LEVEL SECURITY;


--
-- Name: v4_case_tasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_case_tasks (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_case_tasks FORCE ROW LEVEL SECURITY;


--
-- Name: v4_commercial_schedules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_commercial_schedules (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_commercial_schedules FORCE ROW LEVEL SECURITY;


--
-- Name: v4_commodities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_commodities (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_commodities FORCE ROW LEVEL SECURITY;


--
-- Name: v4_communication_channels; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_communication_channels (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_communication_channels FORCE ROW LEVEL SECURITY;


--
-- Name: v4_communication_consents; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_communication_consents (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_communication_consents FORCE ROW LEVEL SECURITY;


--
-- Name: v4_communication_delivery_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_communication_delivery_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_communication_delivery_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_communication_messages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_communication_messages (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    thread_id uuid NOT NULL,
    direction character varying(16) NOT NULL,
    sender_address character varying(200) NOT NULL,
    recipient_addresses_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    body_text text NOT NULL,
    delivery_status character varying(32) DEFAULT 'SENT'::character varying NOT NULL,
    sent_at timestamp with time zone DEFAULT now() NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_comm_msg_dir CHECK (((direction)::text = ANY (ARRAY[('OUTBOUND'::character varying)::text, ('INBOUND'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_communication_messages FORCE ROW LEVEL SECURITY;


--
-- Name: v4_communication_templates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_communication_templates (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_communication_templates FORCE ROW LEVEL SECURITY;


--
-- Name: v4_communication_threads; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_communication_threads (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    thread_code character varying(80) NOT NULL,
    case_id uuid,
    supplier_legal_entity_id uuid,
    subject character varying(240) NOT NULL,
    channel character varying(32) DEFAULT 'EMAIL'::character varying NOT NULL,
    status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_communication_threads FORCE ROW LEVEL SECURITY;


--
-- Name: v4_configuration_approvals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_configuration_approvals (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_configuration_approvals FORCE ROW LEVEL SECURITY;


--
-- Name: v4_configuration_sets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_configuration_sets (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_configuration_sets FORCE ROW LEVEL SECURITY;


--
-- Name: v4_connector_mappings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_connector_mappings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_connector_mappings FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_delivery_terms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_delivery_terms (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_delivery_terms FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_line_scopes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_line_scopes (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_line_scopes FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    line_number integer NOT NULL,
    line_type character varying(32) DEFAULT 'GOODS'::character varying NOT NULL,
    item_code character varying(80) NOT NULL,
    description text NOT NULL,
    uom_code character varying(16) DEFAULT 'EA'::character varying NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    contracted_quantity numeric(18,4),
    unit_price numeric(18,4) NOT NULL,
    line_cap_amount numeric(18,4),
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_ctr_line_price_nonneg CHECK ((unit_price >= (0)::numeric)),
    CONSTRAINT ck_v4_ctr_line_type CHECK (((line_type)::text = ANY (ARRAY[('GOODS'::character varying)::text, ('RECURRING_SERVICE'::character varying)::text, ('MILESTONE_SERVICE'::character varying)::text, ('SUBSCRIPTION'::character varying)::text, ('CAPACITY'::character varying)::text, ('HYBRID_BUNDLE'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_contract_lines FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_obligation_refs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_obligation_refs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_obligation_refs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_parties; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_parties (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_id uuid NOT NULL,
    party_role character varying(32) NOT NULL,
    supplier_legal_entity_id uuid,
    corporate_org_id uuid,
    is_primary boolean DEFAULT false NOT NULL,
    effective_from date DEFAULT CURRENT_DATE NOT NULL,
    effective_to date,
    CONSTRAINT ck_v4_ctr_party_exclusive_arc CHECK (((((supplier_legal_entity_id IS NOT NULL))::integer + ((corporate_org_id IS NOT NULL))::integer) = 1)),
    CONSTRAINT ck_v4_ctr_party_role CHECK (((party_role)::text = ANY (ARRAY[('BUYER'::character varying)::text, ('SUPPLIER'::character varying)::text, ('GUARANTOR'::character varying)::text, ('CONSORTIUM_LEAD'::character varying)::text, ('SUBCONTRACTOR'::character varying)::text, ('DISTRIBUTOR'::character varying)::text, ('AGENT'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_contract_parties FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_payment_terms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_payment_terms (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_payment_terms FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_price_components; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_price_components (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_price_components FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_pricing_terms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_pricing_terms (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_line_id uuid NOT NULL,
    contract_version_id uuid,
    pricing_model character varying(32) DEFAULT 'FIXED_UNIT'::character varying NOT NULL,
    unit_price numeric(18,4) NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    min_qty numeric(18,4),
    max_qty numeric(18,4),
    valid_from date NOT NULL,
    valid_to date,
    CONSTRAINT ck_v4_ctr_pt_half_open CHECK (((valid_to IS NULL) OR (valid_to > valid_from))),
    CONSTRAINT ck_v4_ctr_pt_price_nonneg CHECK ((unit_price >= (0)::numeric))
);

ALTER TABLE ONLY public.v4_contract_pricing_terms FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_quality_terms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_quality_terms (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_quality_terms FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_relationships; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_relationships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_relationships FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_renewal_options; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_renewal_options (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_renewal_options FORCE ROW LEVEL SECURITY;


--
-- Name: v4_contract_scopes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_contract_scopes (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_contract_scopes FORCE ROW LEVEL SECURITY;


--
-- Name: v4_corporate_organisations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_corporate_organisations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    org_code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    parent_org_id uuid,
    country_code character varying(2) DEFAULT 'US'::character varying NOT NULL,
    default_currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_corporate_organisations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_corrective_action_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_corrective_action_items (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_corrective_action_items FORCE ROW LEVEL SECURITY;


--
-- Name: v4_corrective_action_plans; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_corrective_action_plans (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_corrective_action_plans FORCE ROW LEVEL SECURITY;


--
-- Name: v4_corrective_actions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_corrective_actions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_corrective_actions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_cost_allocations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_cost_allocations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_cost_allocations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_cost_centres; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_cost_centres (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_cost_centres FORCE ROW LEVEL SECURITY;


--
-- Name: v4_credit_applications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_credit_applications (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    credit_entitlement_id uuid NOT NULL,
    credit_note_number character varying(80) NOT NULL,
    applied_amount numeric(18,4) NOT NULL,
    applied_date date DEFAULT CURRENT_DATE NOT NULL,
    payment_reference character varying(120),
    recorded_by_actor character varying(120) DEFAULT 'SYSTEM'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_cred_app_pos CHECK ((applied_amount > (0)::numeric))
);

ALTER TABLE ONLY public.v4_credit_applications FORCE ROW LEVEL SECURITY;


--
-- Name: v4_credit_debit_note_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_credit_debit_note_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_credit_debit_note_lines FORCE ROW LEVEL SECURITY;


--
-- Name: v4_credit_entitlements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_credit_entitlements (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    entitlement_code character varying(80) NOT NULL,
    supplier_legal_entity_id uuid,
    contract_id uuid,
    finding_id uuid,
    entitled_amount numeric(18,4) NOT NULL,
    applied_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    due_date date NOT NULL,
    status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_cred_ent_applied_bounds CHECK (((applied_amount >= (0)::numeric) AND (applied_amount <= entitled_amount))),
    CONSTRAINT ck_v4_cred_ent_pos CHECK ((entitled_amount > (0)::numeric)),
    CONSTRAINT ck_v4_cred_ent_status CHECK (((status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('REQUESTED'::character varying)::text, ('PARTIALLY_APPLIED'::character varying)::text, ('APPLIED'::character varying)::text, ('OVERDUE'::character varying)::text, ('DISPUTED'::character varying)::text, ('CLOSED'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_credit_entitlements FORCE ROW LEVEL SECURITY;


--
-- Name: v4_credit_recovery_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_credit_recovery_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_credit_recovery_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_customs_valuations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_customs_valuations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_customs_valuations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_data_lineage_edges; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_data_lineage_edges (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_data_lineage_edges FORCE ROW LEVEL SECURITY;


--
-- Name: v4_data_quality_issues; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_data_quality_issues (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_data_quality_issues FORCE ROW LEVEL SECURITY;


--
-- Name: v4_delivery_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_delivery_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_delivery_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_document_access_policies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_document_access_policies (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_document_access_policies FORCE ROW LEVEL SECURITY;


--
-- Name: v4_document_processing_issues; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_document_processing_issues (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_document_processing_issues FORCE ROW LEVEL SECURITY;


--
-- Name: v4_document_relations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_document_relations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_document_relations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_document_sections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_document_sections (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_document_sections FORCE ROW LEVEL SECURITY;


--
-- Name: v4_document_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_document_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    document_id uuid NOT NULL,
    version_number integer DEFAULT 1 NOT NULL,
    storage_uri character varying(500) NOT NULL,
    sha256_checksum character varying(64) NOT NULL,
    mime_type character varying(120) DEFAULT 'application/pdf'::character varying NOT NULL,
    byte_size integer DEFAULT 0 NOT NULL,
    is_current boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_doc_ver_num_pos CHECK ((version_number >= 1)),
    CONSTRAINT ck_v4_doc_ver_size_nonneg CHECK ((byte_size >= 0))
);

ALTER TABLE ONLY public.v4_document_versions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_downtime_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_downtime_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_downtime_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evaluation_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evaluation_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    run_code character varying(80) NOT NULL,
    engine_version character varying(32) DEFAULT '4.0.0'::character varying NOT NULL,
    rule_set_version character varying(32) DEFAULT 'v4-core'::character varying NOT NULL,
    status character varying(32) DEFAULT 'COMPLETED'::character varying NOT NULL,
    started_at timestamp with time zone DEFAULT now() NOT NULL,
    completed_at timestamp with time zone,
    summary_json jsonb DEFAULT '{}'::jsonb NOT NULL
);

ALTER TABLE ONLY public.v4_evaluation_runs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evaluation_targets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evaluation_targets (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_evaluation_targets FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evidence_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evidence_assessments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_evidence_assessments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evidence_conflicts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evidence_conflicts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_evidence_conflicts FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evidence_provenance_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evidence_provenance_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_evidence_provenance_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evidence_requirements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evidence_requirements (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_evidence_requirements FORCE ROW LEVEL SECURITY;


--
-- Name: v4_evidence_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_evidence_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_evidence_versions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_financial_adjustments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_financial_adjustments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_financial_adjustments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_finding_evidence_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_finding_evidence_links (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_finding_evidence_links FORCE ROW LEVEL SECURITY;


--
-- Name: v4_findings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_findings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    evaluation_run_id uuid NOT NULL,
    finding_code character varying(80) NOT NULL,
    rule_id character varying(64) NOT NULL,
    scenario_code character varying(32) DEFAULT 'C01'::character varying NOT NULL,
    severity character varying(24) DEFAULT 'HIGH'::character varying NOT NULL,
    status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    supplier_legal_entity_id uuid,
    contract_id uuid,
    financial_exposure_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    explanation text NOT NULL,
    evidence_refs_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_finding_exp_nonneg CHECK ((financial_exposure_amount >= (0)::numeric))
);

ALTER TABLE ONLY public.v4_findings FORCE ROW LEVEL SECURITY;


--
-- Name: v4_functional_locations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_functional_locations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_functional_locations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_fx_calculations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_fx_calculations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_fx_calculations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_fx_rate_sets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_fx_rate_sets (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    provider_source character varying(80) NOT NULL,
    rate_type character varying(32) DEFAULT 'SPOT_FIXING'::character varying NOT NULL,
    base_currency_code character varying(3) NOT NULL,
    quote_currency_code character varying(3) NOT NULL,
    fixing_date date NOT NULL,
    exchange_rate numeric(18,8) NOT NULL,
    source_version character varying(64) NOT NULL,
    published_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_fx_rate_pos CHECK ((exchange_rate > (0)::numeric))
);

ALTER TABLE ONLY public.v4_fx_rate_sets FORCE ROW LEVEL SECURITY;


--
-- Name: v4_geographies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_geographies (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_geographies FORCE ROW LEVEL SECURITY;


--
-- Name: v4_goods_catalog_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_goods_catalog_items (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_goods_catalog_items FORCE ROW LEVEL SECURITY;


--
-- Name: v4_group_memberships; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_group_memberships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    user_id uuid NOT NULL,
    group_id uuid NOT NULL,
    valid_from date DEFAULT CURRENT_DATE NOT NULL,
    valid_to date
);

ALTER TABLE ONLY public.v4_group_memberships FORCE ROW LEVEL SECURITY;


--
-- Name: v4_identity_merge_candidates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_identity_merge_candidates (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    entity_domain character varying(48) DEFAULT 'SUPPLIER_LEGAL_ENTITY'::character varying NOT NULL,
    source_entity_id uuid NOT NULL,
    target_entity_id uuid NOT NULL,
    match_score numeric(5,4) NOT NULL,
    match_reasons_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    status character varying(32) DEFAULT 'PENDING_REVIEW'::character varying NOT NULL,
    proposed_by_actor character varying(120) DEFAULT 'SYSTEM'::character varying NOT NULL,
    reviewed_by_actor_id uuid,
    reviewed_at timestamp with time zone,
    decision_reason text,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_merge_distinct_entities CHECK ((source_entity_id <> target_entity_id)),
    CONSTRAINT ck_v4_merge_score_range CHECK (((match_score >= (0)::numeric) AND (match_score <= (1)::numeric))),
    CONSTRAINT ck_v4_merge_status CHECK (((status)::text = ANY (ARRAY[('PENDING_REVIEW'::character varying)::text, ('APPROVED_MERGE'::character varying)::text, ('REJECTED'::character varying)::text, ('MERGED'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_identity_merge_candidates FORCE ROW LEVEL SECURITY;


--
-- Name: v4_identity_merge_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_identity_merge_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_identity_merge_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_impact_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_impact_assessments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_impact_assessments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_indexation_rules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_indexation_rules (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_indexation_rules FORCE ROW LEVEL SECURITY;


--
-- Name: v4_inspection_measurements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_inspection_measurements (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_inspection_measurements FORCE ROW LEVEL SECURITY;


--
-- Name: v4_inspection_plans; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_inspection_plans (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_inspection_plans FORCE ROW LEVEL SECURITY;


--
-- Name: v4_invoice_holds; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_invoice_holds (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_invoice_holds FORCE ROW LEVEL SECURITY;


--
-- Name: v4_invoice_tax_lines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_invoice_tax_lines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_invoice_tax_lines FORCE ROW LEVEL SECURITY;


--
-- Name: v4_kpi_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_kpi_definitions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_kpi_definitions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_legal_holds; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_legal_holds (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_legal_holds FORCE ROW LEVEL SECURITY;


--
-- Name: v4_maintenance_acceptances; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_maintenance_acceptances (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_maintenance_acceptances FORCE ROW LEVEL SECURITY;


--
-- Name: v4_maintenance_assets; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_maintenance_assets (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    asset_code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    plant_id uuid,
    asset_category character varying(64) DEFAULT 'PRODUCTION_LINE'::character varying NOT NULL,
    criticality character varying(24) DEFAULT 'HIGH'::character varying NOT NULL,
    status character varying(32) DEFAULT 'OPERATIONAL'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_maintenance_assets FORCE ROW LEVEL SECURITY;


--
-- Name: v4_maintenance_plan_tasks; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_maintenance_plan_tasks (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_maintenance_plan_tasks FORCE ROW LEVEL SECURITY;


--
-- Name: v4_metric_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_metric_snapshots (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_metric_snapshots FORCE ROW LEVEL SECURITY;


--
-- Name: v4_monitoring_alerts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_monitoring_alerts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    monitoring_rule_id uuid NOT NULL,
    subject_entity_type character varying(48) NOT NULL,
    subject_entity_id uuid NOT NULL,
    due_date date NOT NULL,
    status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    alert_message text NOT NULL,
    triggered_at timestamp with time zone DEFAULT now() NOT NULL,
    resolved_at timestamp with time zone,
    CONSTRAINT ck_v4_mon_alert_status CHECK (((status)::text = ANY (ARRAY[('OPEN'::character varying)::text, ('ACKNOWLEDGED'::character varying)::text, ('ESCALATED'::character varying)::text, ('RESOLVED'::character varying)::text, ('DISMISSED'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_monitoring_alerts FORCE ROW LEVEL SECURITY;


--
-- Name: v4_monitoring_events; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_monitoring_events (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_monitoring_events FORCE ROW LEVEL SECURITY;


--
-- Name: v4_monitoring_rules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_monitoring_rules (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    rule_code character varying(64) NOT NULL,
    name character varying(160) NOT NULL,
    monitor_type character varying(32) NOT NULL,
    lead_time_days integer DEFAULT 30 NOT NULL,
    severity character varying(24) DEFAULT 'MEDIUM'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_mon_rule_type CHECK (((monitor_type)::text = ANY (ARRAY[('CONTRACT_EXPIRY'::character varying)::text, ('CERT_EXPIRY'::character varying)::text, ('CREDIT_OVERDUE'::character varying)::text, ('DELIVERY_DELAY'::character varying)::text, ('OBLIGATION_DEADLINE'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_monitoring_rules FORCE ROW LEVEL SECURITY;


--
-- Name: v4_monitoring_subscriptions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_monitoring_subscriptions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_monitoring_subscriptions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_applicability_instances; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_applicability_instances (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_applicability_instances FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_deadline_instances; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_deadline_instances (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_deadline_instances FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_deadlines; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_deadlines (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_deadlines FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_dependencies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_dependencies (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_dependencies FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_evidence_requirements; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_evidence_requirements (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_evidence_requirements FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_scopes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_scopes (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_scopes FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_source_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_source_links (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_source_links FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_triggers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_triggers (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_triggers FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_types; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_types (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_obligation_types FORCE ROW LEVEL SECURITY;


--
-- Name: v4_obligation_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_obligation_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    obligation_id uuid NOT NULL,
    version_number integer DEFAULT 1 NOT NULL,
    contract_version_id uuid,
    obligation_text text NOT NULL,
    metric_target_json jsonb DEFAULT '{}'::jsonb NOT NULL,
    valid_from date DEFAULT CURRENT_DATE NOT NULL,
    valid_to date,
    source_document_version_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_obl_ver_num_pos CHECK ((version_number >= 1))
);

ALTER TABLE ONLY public.v4_obligation_versions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_organisation_site_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_organisation_site_assignments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_organisation_site_assignments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_origin_determinations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_origin_determinations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_origin_determinations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_part_supplier_qualifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_part_supplier_qualifications (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_part_supplier_qualifications FORCE ROW LEVEL SECURITY;


--
-- Name: v4_platform_groups; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_platform_groups (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    group_key character varying(80) NOT NULL,
    name character varying(160) NOT NULL,
    description text,
    is_active boolean DEFAULT true NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_platform_groups FORCE ROW LEVEL SECURITY;


--
-- Name: v4_platform_permissions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_platform_permissions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    permission_key character varying(120) NOT NULL,
    resource character varying(64) NOT NULL,
    action character varying(64) NOT NULL,
    description text
);

ALTER TABLE ONLY public.v4_platform_permissions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_platform_roles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_platform_roles (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    role_key character varying(80) NOT NULL,
    name character varying(160) NOT NULL,
    scope_type character varying(32) DEFAULT 'TENANT'::character varying NOT NULL,
    is_system_role boolean DEFAULT false NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_platform_roles FORCE ROW LEVEL SECURITY;


--
-- Name: v4_pm_plans; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_pm_plans (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    plan_code character varying(64) NOT NULL,
    asset_id uuid NOT NULL,
    contract_line_id uuid,
    frequency_days integer DEFAULT 90 NOT NULL,
    required_tasks_json jsonb DEFAULT '[]'::jsonb NOT NULL,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT ck_v4_pm_freq_pos CHECK ((frequency_days >= 1))
);

ALTER TABLE ONLY public.v4_pm_plans FORCE ROW LEVEL SECURITY;


--
-- Name: v4_procurement_categories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_procurement_categories (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_procurement_categories FORCE ROW LEVEL SECURITY;


--
-- Name: v4_product_programs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_product_programs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_product_programs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_purchase_order_change_orders; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_purchase_order_change_orders (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_purchase_order_change_orders FORCE ROW LEVEL SECURITY;


--
-- Name: v4_purchase_order_schedules; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_purchase_order_schedules (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_purchase_order_schedules FORCE ROW LEVEL SECURITY;


--
-- Name: v4_purchase_requisitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_purchase_requisitions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_purchase_requisitions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_quality_certificates; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_quality_certificates (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_quality_certificates FORCE ROW LEVEL SECURITY;


--
-- Name: v4_quality_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_quality_profiles (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_quality_profiles FORCE ROW LEVEL SECURITY;


--
-- Name: v4_rebate_programs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_rebate_programs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_rebate_programs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_ref_countries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_ref_countries (
    code character varying(2) NOT NULL,
    alpha3_code character varying(3) NOT NULL,
    name character varying(120) NOT NULL,
    region_code character varying(32) DEFAULT 'GLOBAL'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: v4_ref_currencies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_ref_currencies (
    code character varying(3) NOT NULL,
    name character varying(120) NOT NULL,
    minor_unit integer DEFAULT 2 NOT NULL,
    symbol character varying(8) DEFAULT '$'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: v4_ref_incoterms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_ref_incoterms (
    code character varying(8) NOT NULL,
    name character varying(160) NOT NULL,
    version_year integer DEFAULT 2020 NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: v4_ref_languages; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_ref_languages (
    code character varying(8) NOT NULL,
    name character varying(120) NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: v4_ref_units_of_measure; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_ref_units_of_measure (
    code character varying(16) NOT NULL,
    name character varying(120) NOT NULL,
    category character varying(32) DEFAULT 'QUANTITY'::character varying NOT NULL,
    is_active boolean DEFAULT true NOT NULL
);


--
-- Name: v4_renewal_notice_calendars; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_renewal_notice_calendars (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_renewal_notice_calendars FORCE ROW LEVEL SECURITY;


--
-- Name: v4_replacement_commercial_links; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_replacement_commercial_links (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_replacement_commercial_links FORCE ROW LEVEL SECURITY;


--
-- Name: v4_replacement_receipts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_replacement_receipts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_replacement_receipts FORCE ROW LEVEL SECURITY;


--
-- Name: v4_replacement_requests; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_replacement_requests (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_replacement_requests FORCE ROW LEVEL SECURITY;


--
-- Name: v4_report_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_report_definitions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_report_definitions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_report_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_report_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_report_runs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_retention_policies; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_retention_policies (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_retention_policies FORCE ROW LEVEL SECURITY;


--
-- Name: v4_returns_and_rejections; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_returns_and_rejections (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_returns_and_rejections FORCE ROW LEVEL SECURITY;


--
-- Name: v4_risk_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_risk_assessments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_risk_assessments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_risk_exposure_snapshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_risk_exposure_snapshots (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    screening_id uuid NOT NULL,
    exposed_contracts_count integer DEFAULT 0 NOT NULL,
    exposed_open_po_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    propagated_to_affiliates boolean DEFAULT false NOT NULL,
    computed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_risk_exp_amt_nonneg CHECK ((exposed_open_po_amount >= (0)::numeric)),
    CONSTRAINT ck_v4_risk_exp_cnt_nonneg CHECK ((exposed_contracts_count >= 0))
);

ALTER TABLE ONLY public.v4_risk_exposure_snapshots FORCE ROW LEVEL SECURITY;


--
-- Name: v4_risk_indicators; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_risk_indicators (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_risk_indicators FORCE ROW LEVEL SECURITY;


--
-- Name: v4_role_bindings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_role_bindings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    principal_type character varying(32) NOT NULL,
    user_id uuid,
    group_id uuid,
    service_account_id uuid,
    role_id uuid NOT NULL,
    scope_type character varying(32) DEFAULT 'TENANT'::character varying NOT NULL,
    scope_id uuid,
    valid_from date DEFAULT CURRENT_DATE NOT NULL,
    valid_to date,
    CONSTRAINT ck_v4_role_bindings_exclusive_principal_arc CHECK ((((((user_id IS NOT NULL))::integer + ((group_id IS NOT NULL))::integer) + ((service_account_id IS NOT NULL))::integer) = 1)),
    CONSTRAINT ck_v4_role_bindings_principal_type CHECK (((principal_type)::text = ANY (ARRAY[('USER'::character varying)::text, ('GROUP'::character varying)::text, ('SERVICE_ACCOUNT'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_role_bindings FORCE ROW LEVEL SECURITY;


--
-- Name: v4_rule_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_rule_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_rule_versions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_sanctions_screenings; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_sanctions_screenings (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    screening_code character varying(80) NOT NULL,
    supplier_legal_entity_id uuid NOT NULL,
    list_provider character varying(80) NOT NULL,
    list_version character varying(64) NOT NULL,
    match_score numeric(5,4) NOT NULL,
    matched_name character varying(240) NOT NULL,
    review_status character varying(32) DEFAULT 'PENDING_HUMAN_REVIEW'::character varying NOT NULL,
    reviewed_by_actor_id uuid,
    review_notes text,
    screened_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_sanc_score_range CHECK (((match_score >= (0)::numeric) AND (match_score <= (1)::numeric))),
    CONSTRAINT ck_v4_sanc_status CHECK (((review_status)::text = ANY (ARRAY[('PENDING_HUMAN_REVIEW'::character varying)::text, ('CONFIRMED_MATCH'::character varying)::text, ('FALSE_POSITIVE'::character varying)::text, ('ESCALATED'::character varying)::text])))
);

ALTER TABLE ONLY public.v4_sanctions_screenings FORCE ROW LEVEL SECURITY;


--
-- Name: v4_scenario_definitions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_scenario_definitions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_scenario_definitions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_scenario_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_scenario_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_scenario_runs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_screening_reviews; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_screening_reviews (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_screening_reviews FORCE ROW LEVEL SECURITY;


--
-- Name: v4_screening_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_screening_runs (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_screening_runs FORCE ROW LEVEL SECURITY;


--
-- Name: v4_screening_sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_screening_sources (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_screening_sources FORCE ROW LEVEL SECURITY;


--
-- Name: v4_screening_subjects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_screening_subjects (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_screening_subjects FORCE ROW LEVEL SECURITY;


--
-- Name: v4_service_accounts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_service_accounts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    account_key character varying(80) NOT NULL,
    name character varying(160) NOT NULL,
    credential_ref character varying(200) NOT NULL,
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    last_rotated_at timestamp with time zone,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_service_accounts FORCE ROW LEVEL SECURITY;


--
-- Name: v4_service_catalog_items; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_service_catalog_items (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_service_catalog_items FORCE ROW LEVEL SECURITY;


--
-- Name: v4_site_addresses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_site_addresses (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_site_addresses FORCE ROW LEVEL SECURITY;


--
-- Name: v4_site_calendars; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_site_calendars (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    plant_id uuid,
    calendar_code character varying(64) NOT NULL,
    name character varying(160) NOT NULL,
    timezone character varying(64) DEFAULT 'UTC'::character varying NOT NULL,
    work_days_json jsonb DEFAULT '["MON", "TUE", "WED", "THU", "FRI"]'::jsonb NOT NULL,
    is_default boolean DEFAULT false NOT NULL
);

ALTER TABLE ONLY public.v4_site_calendars FORCE ROW LEVEL SECURITY;


--
-- Name: v4_site_holidays; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_site_holidays (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    calendar_id uuid NOT NULL,
    holiday_date date NOT NULL,
    name character varying(160) NOT NULL,
    is_recurring boolean DEFAULT false NOT NULL
);

ALTER TABLE ONLY public.v4_site_holidays FORCE ROW LEVEL SECURITY;


--
-- Name: v4_site_relationships; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_site_relationships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_site_relationships FORCE ROW LEVEL SECURITY;


--
-- Name: v4_source_objects; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_source_objects (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_source_objects FORCE ROW LEVEL SECURITY;


--
-- Name: v4_source_record_versions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_source_record_versions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_source_record_versions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_spend_facts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_spend_facts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    period_month character varying(7) NOT NULL,
    corporate_org_id uuid,
    supplier_legal_entity_id uuid,
    contract_id uuid,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    po_committed_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    grn_accepted_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    invoiced_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    credited_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    paid_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    reconciliation_version integer DEFAULT 1 NOT NULL,
    computed_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_spend_facts FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_addresses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_addresses (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_addresses FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_buyer_relationships; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_buyer_relationships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_buyer_relationships FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_capabilities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_capabilities (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_capabilities FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_categories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_categories (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_categories FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_category_assignments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_category_assignments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_category_assignments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_certifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_certifications (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_certifications FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_contacts; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_contacts (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_contacts FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_financial_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_financial_profiles (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_financial_profiles FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_groups; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_groups (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    group_code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    headquarters_country_code character varying(2) DEFAULT 'US'::character varying NOT NULL,
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_groups FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_identifiers; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_identifiers (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_legal_entity_id uuid NOT NULL,
    id_type character varying(48) NOT NULL,
    jurisdiction_code character varying(16) DEFAULT 'US'::character varying NOT NULL,
    id_value character varying(120) NOT NULL,
    verification_status character varying(32) DEFAULT 'UNVERIFIED'::character varying NOT NULL,
    source_system character varying(64) DEFAULT 'MANUAL'::character varying NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_identifiers FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_legal_entities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_legal_entities (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_group_id uuid NOT NULL,
    legacy_supplier_id uuid,
    entity_code character varying(64) NOT NULL,
    legal_name character varying(240) NOT NULL,
    country_code character varying(2) DEFAULT 'US'::character varying NOT NULL,
    jurisdictional_tax_id character varying(80),
    duns_number character varying(32),
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_legal_entities FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_relationships; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_relationships (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_relationships FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_responses; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_responses (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_responses FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_risk_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_risk_profiles (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_risk_profiles FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_scorecards; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_scorecards (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_scorecards FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_site_approvals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_site_approvals (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_site_id uuid NOT NULL,
    plant_id uuid,
    approval_scope character varying(120) DEFAULT 'GENERAL'::character varying NOT NULL,
    certificate_type character varying(64) DEFAULT 'IATF_16949'::character varying NOT NULL,
    certificate_number character varying(120),
    valid_from date DEFAULT CURRENT_DATE NOT NULL,
    valid_to date,
    status character varying(32) DEFAULT 'APPROVED'::character varying NOT NULL,
    CONSTRAINT ck_v4_sup_app_valid_range CHECK (((valid_to IS NULL) OR (valid_to >= valid_from)))
);

ALTER TABLE ONLY public.v4_supplier_site_approvals FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_sites; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_sites (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    supplier_legal_entity_id uuid NOT NULL,
    site_code character varying(64) NOT NULL,
    name character varying(200) NOT NULL,
    site_type character varying(32) DEFAULT 'MANUFACTURING'::character varying NOT NULL,
    country_code character varying(2) DEFAULT 'US'::character varying NOT NULL,
    city character varying(120),
    timezone character varying(64) DEFAULT 'UTC'::character varying NOT NULL,
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_sites FORCE ROW LEVEL SECURITY;


--
-- Name: v4_supplier_status_history; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_supplier_status_history (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_supplier_status_history FORCE ROW LEVEL SECURITY;


--
-- Name: v4_tariff_measures; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_tariff_measures (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    measure_code character varying(80) NOT NULL,
    hs_code character varying(24) NOT NULL,
    origin_country_code character varying(2) NOT NULL,
    destination_country_code character varying(2) NOT NULL,
    duty_rate_pct numeric(8,4) NOT NULL,
    provider_source character varying(80) NOT NULL,
    source_version character varying(64) NOT NULL,
    valid_from date NOT NULL,
    valid_to date,
    CONSTRAINT ck_v4_tariff_half_open CHECK (((valid_to IS NULL) OR (valid_to > valid_from))),
    CONSTRAINT ck_v4_tariff_rate_nonneg CHECK ((duty_rate_pct >= (0)::numeric))
);

ALTER TABLE ONLY public.v4_tariff_measures FORCE ROW LEVEL SECURITY;


--
-- Name: v4_tenant_regions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_tenant_regions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_tenant_regions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_tenants; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_tenants (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    tenant_key character varying(80) NOT NULL,
    name character varying(200) NOT NULL,
    status character varying(32) DEFAULT 'ACTIVE'::character varying NOT NULL,
    residency_region character varying(32) DEFAULT 'US-EAST'::character varying NOT NULL,
    deployment_tier character varying(32) DEFAULT 'SHARED_RLS'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_tenants FORCE ROW LEVEL SECURITY;


--
-- Name: v4_tolerance_profiles; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_tolerance_profiles (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    profile_code character varying(64) NOT NULL,
    name character varying(160) NOT NULL,
    domain_scope character varying(32) DEFAULT 'GOODS'::character varying NOT NULL,
    price_variance_pct numeric(8,4) DEFAULT 0.0000 NOT NULL,
    qty_variance_pct numeric(8,4) DEFAULT 0.0000 NOT NULL,
    amount_threshold numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    effective_from date DEFAULT CURRENT_DATE NOT NULL,
    effective_to date,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT ck_v4_tol_amt_nonneg CHECK ((amount_threshold >= (0)::numeric)),
    CONSTRAINT ck_v4_tol_price_nonneg CHECK ((price_variance_pct >= (0)::numeric)),
    CONSTRAINT ck_v4_tol_qty_nonneg CHECK ((qty_variance_pct >= (0)::numeric))
);

ALTER TABLE ONLY public.v4_tolerance_profiles FORCE ROW LEVEL SECURITY;


--
-- Name: v4_trade_assessments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_trade_assessments (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_trade_assessments FORCE ROW LEVEL SECURITY;


--
-- Name: v4_trade_classifications; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_trade_classifications (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_trade_classifications FORCE ROW LEVEL SECURITY;


--
-- Name: v4_trade_cost_components; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_trade_cost_components (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_trade_cost_components FORCE ROW LEVEL SECURITY;


--
-- Name: v4_trade_entries; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_trade_entries (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_trade_entries FORCE ROW LEVEL SECURITY;


--
-- Name: v4_trade_rule_sources; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_trade_rule_sources (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_trade_rule_sources FORCE ROW LEVEL SECURITY;


--
-- Name: v4_units_of_measure; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_units_of_measure (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_units_of_measure FORCE ROW LEVEL SECURITY;


--
-- Name: v4_uom_conversions; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_uom_conversions (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_uom_conversions FORCE ROW LEVEL SECURITY;


--
-- Name: v4_warranty_claims; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_warranty_claims (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    claim_code character varying(80) NOT NULL,
    warranty_term_id uuid NOT NULL,
    supplier_legal_entity_id uuid,
    defect_description text NOT NULL,
    replacement_po_number character varying(80),
    billed_invoice_number character varying(80),
    duplicate_charge_detected boolean DEFAULT false NOT NULL,
    claimed_amount numeric(18,4) DEFAULT 0.0000 NOT NULL,
    currency_code character varying(3) DEFAULT 'USD'::character varying NOT NULL,
    status character varying(32) DEFAULT 'OPEN'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT ck_v4_warr_claim_amt_nonneg CHECK ((claimed_amount >= (0)::numeric))
);

ALTER TABLE ONLY public.v4_warranty_claims FORCE ROW LEVEL SECURITY;


--
-- Name: v4_warranty_terms; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_warranty_terms (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    contract_line_id uuid NOT NULL,
    warranty_months integer DEFAULT 24 NOT NULL,
    coverage_scope character varying(160) DEFAULT 'DEFECTS_IN_MATERIAL_AND_WORKMANSHIP'::character varying NOT NULL,
    remedy_type character varying(48) DEFAULT 'FREE_REPLACEMENT'::character varying NOT NULL,
    labor_covered boolean DEFAULT true NOT NULL,
    parts_covered boolean DEFAULT true NOT NULL,
    CONSTRAINT ck_v4_warr_months_pos CHECK ((warranty_months >= 1))
);

ALTER TABLE ONLY public.v4_warranty_terms FORCE ROW LEVEL SECURITY;


--
-- Name: v4_work_order_operations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_work_order_operations (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    record_code character varying(80) NOT NULL,
    name character varying(240) NOT NULL,
    status character varying(32) NOT NULL,
    parent_entity_id uuid,
    related_contract_id uuid,
    related_supplier_id uuid,
    correlation_link_id uuid,
    currency_code character varying(3),
    amount_value numeric(18,4),
    quantity_value numeric(18,4),
    rate_or_score numeric(18,6),
    effective_from date,
    effective_to date,
    source_system character varying(64),
    external_ref character varying(128),
    description text,
    attributes_json jsonb NOT NULL,
    is_active boolean NOT NULL,
    created_by_actor_id uuid,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    updated_at timestamp with time zone DEFAULT now() NOT NULL
);

ALTER TABLE ONLY public.v4_work_order_operations FORCE ROW LEVEL SECURITY;


--
-- Name: v4_work_order_task_results; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.v4_work_order_task_results (
    id uuid NOT NULL,
    organization_id uuid NOT NULL,
    work_order_id uuid NOT NULL,
    pm_plan_id uuid,
    task_code character varying(64) NOT NULL,
    task_name character varying(200) NOT NULL,
    technical_completed boolean DEFAULT false NOT NULL,
    contractual_accepted boolean DEFAULT false NOT NULL,
    completed_at timestamp with time zone,
    accepted_by_actor character varying(120),
    evidence_document_version_id uuid
);

ALTER TABLE ONLY public.v4_work_order_task_results FORCE ROW LEVEL SECURITY;


--
-- Name: approval_workflows approval_workflows_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_workflows
    ADD CONSTRAINT approval_workflows_pkey PRIMARY KEY (id);


--
-- Name: assurance_cases assurance_cases_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT assurance_cases_pkey PRIMARY KEY (id);


--
-- Name: assurance_checks assurance_checks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_checks
    ADD CONSTRAINT assurance_checks_pkey PRIMARY KEY (id);


--
-- Name: assurance_runs assurance_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT assurance_runs_pkey PRIMARY KEY (id);


--
-- Name: audit_logs audit_logs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);


--
-- Name: contract_amendments contract_amendments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT contract_amendments_pkey PRIMARY KEY (id);


--
-- Name: contract_authority_resolutions contract_authority_resolutions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_authority_resolutions
    ADD CONSTRAINT contract_authority_resolutions_pkey PRIMARY KEY (id);


--
-- Name: contract_clauses contract_clauses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_clauses
    ADD CONSTRAINT contract_clauses_pkey PRIMARY KEY (id);


--
-- Name: contract_conflicts contract_conflicts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_conflicts
    ADD CONSTRAINT contract_conflicts_pkey PRIMARY KEY (id);


--
-- Name: contract_versions contract_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT contract_versions_pkey PRIMARY KEY (id);


--
-- Name: contracts contracts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT contracts_pkey PRIMARY KEY (id);


--
-- Name: correlation_links correlation_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT correlation_links_pkey PRIMARY KEY (id);


--
-- Name: cross_source_correlation_audit cross_source_correlation_audit_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_audit
    ADD CONSTRAINT cross_source_correlation_audit_pkey PRIMARY KEY (id);


--
-- Name: cross_source_correlation_history cross_source_correlation_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_history
    ADD CONSTRAINT cross_source_correlation_history_pkey PRIMARY KEY (id);


--
-- Name: cross_source_correlations cross_source_correlations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT cross_source_correlations_pkey PRIMARY KEY (id);


--
-- Name: document_extracted_facts document_extracted_facts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT document_extracted_facts_pkey PRIMARY KEY (id);


--
-- Name: document_extraction_runs document_extraction_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extraction_runs
    ADD CONSTRAINT document_extraction_runs_pkey PRIMARY KEY (id);


--
-- Name: document_fact_corrections document_fact_corrections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT document_fact_corrections_pkey PRIMARY KEY (id);


--
-- Name: document_obligation_candidates document_obligation_candidates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT document_obligation_candidates_pkey PRIMARY KEY (id);


--
-- Name: document_review_decisions document_review_decisions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_review_decisions
    ADD CONSTRAINT document_review_decisions_pkey PRIMARY KEY (id);


--
-- Name: documents documents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_pkey PRIMARY KEY (id);


--
-- Name: email_attachments email_attachments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_attachments
    ADD CONSTRAINT email_attachments_pkey PRIMARY KEY (id);


--
-- Name: evidence_items evidence_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT evidence_items_pkey PRIMARY KEY (id);


--
-- Name: external_entity_mappings external_entity_mappings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT external_entity_mappings_pkey PRIMARY KEY (id);


--
-- Name: external_master_mappings external_master_mappings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT external_master_mappings_pkey PRIMARY KEY (id);


--
-- Name: goods_receipt_lines goods_receipt_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipt_lines
    ADD CONSTRAINT goods_receipt_lines_pkey PRIMARY KEY (id);


--
-- Name: goods_receipts goods_receipts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT goods_receipts_pkey PRIMARY KEY (id);


--
-- Name: idempotency_keys idempotency_keys_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT idempotency_keys_pkey PRIMARY KEY (id);


--
-- Name: ingestion_batches ingestion_batches_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_batches
    ADD CONSTRAINT ingestion_batches_pkey PRIMARY KEY (id);


--
-- Name: ingestion_dead_letters ingestion_dead_letters_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_dead_letters
    ADD CONSTRAINT ingestion_dead_letters_pkey PRIMARY KEY (id);


--
-- Name: ingestion_events ingestion_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_events
    ADD CONSTRAINT ingestion_events_pkey PRIMARY KEY (id);


--
-- Name: ingestion_idempotency_receipts ingestion_idempotency_receipts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_idempotency_receipts
    ADD CONSTRAINT ingestion_idempotency_receipts_pkey PRIMARY KEY (id);


--
-- Name: ingestion_job_attempts ingestion_job_attempts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_job_attempts
    ADD CONSTRAINT ingestion_job_attempts_pkey PRIMARY KEY (id);


--
-- Name: ingestion_jobs ingestion_jobs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_jobs
    ADD CONSTRAINT ingestion_jobs_pkey PRIMARY KEY (id);


--
-- Name: legal_entities legal_entities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.legal_entities
    ADD CONSTRAINT legal_entities_pkey PRIMARY KEY (id);


--
-- Name: login_attempts login_attempts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.login_attempts
    ADD CONSTRAINT login_attempts_pkey PRIMARY KEY (id);


--
-- Name: non_conformance_reports non_conformance_reports_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT non_conformance_reports_pkey PRIMARY KEY (id);


--
-- Name: obligation_state_transitions obligation_state_transitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligation_state_transitions
    ADD CONSTRAINT obligation_state_transitions_pkey PRIMARY KEY (id);


--
-- Name: obligations obligations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT obligations_pkey PRIMARY KEY (id);


--
-- Name: organization_settings organization_settings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.organization_settings
    ADD CONSTRAINT organization_settings_pkey PRIMARY KEY (id);


--
-- Name: organizations organizations_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.organizations
    ADD CONSTRAINT organizations_code_key UNIQUE (code);


--
-- Name: organizations organizations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.organizations
    ADD CONSTRAINT organizations_pkey PRIMARY KEY (id);


--
-- Name: payment_references payment_references_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT payment_references_pkey PRIMARY KEY (id);


--
-- Name: plants plants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.plants
    ADD CONSTRAINT plants_pkey PRIMARY KEY (id);


--
-- Name: purchase_order_lines purchase_order_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_order_lines
    ADD CONSTRAINT purchase_order_lines_pkey PRIMARY KEY (id);


--
-- Name: purchase_orders purchase_orders_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT purchase_orders_pkey PRIMARY KEY (id);


--
-- Name: quality_inspections quality_inspections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT quality_inspections_pkey PRIMARY KEY (id);


--
-- Name: quarantined_records quarantined_records_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT quarantined_records_pkey PRIMARY KEY (id);


--
-- Name: recovery_claims recovery_claims_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recovery_claims
    ADD CONSTRAINT recovery_claims_pkey PRIMARY KEY (id);


--
-- Name: revoked_tokens revoked_tokens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.revoked_tokens
    ADD CONSTRAINT revoked_tokens_pkey PRIMARY KEY (jti);


--
-- Name: service_entry_lines service_entry_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT service_entry_lines_pkey PRIMARY KEY (id);


--
-- Name: service_entry_sheets service_entry_sheets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT service_entry_sheets_pkey PRIMARY KEY (id);


--
-- Name: service_incidents service_incidents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT service_incidents_pkey PRIMARY KEY (id);


--
-- Name: service_milestones service_milestones_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT service_milestones_pkey PRIMARY KEY (id);


--
-- Name: service_rate_cards service_rate_cards_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT service_rate_cards_pkey PRIMARY KEY (id);


--
-- Name: service_sla_definitions service_sla_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT service_sla_definitions_pkey PRIMARY KEY (id);


--
-- Name: service_sla_measurements service_sla_measurements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT service_sla_measurements_pkey PRIMARY KEY (id);


--
-- Name: service_timesheets service_timesheets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT service_timesheets_pkey PRIMARY KEY (id);


--
-- Name: service_work_orders service_work_orders_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT service_work_orders_pkey PRIMARY KEY (id);


--
-- Name: source_retrieval_audit source_retrieval_audit_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_retrieval_audit
    ADD CONSTRAINT source_retrieval_audit_pkey PRIMARY KEY (id);


--
-- Name: source_sync_checkpoints source_sync_checkpoints_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_sync_checkpoints
    ADD CONSTRAINT source_sync_checkpoints_pkey PRIMARY KEY (id);


--
-- Name: source_systems source_systems_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_systems
    ADD CONSTRAINT source_systems_pkey PRIMARY KEY (id);


--
-- Name: supplier_email_messages supplier_email_messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT supplier_email_messages_pkey PRIMARY KEY (id);


--
-- Name: supplier_invoice_lines supplier_invoice_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT supplier_invoice_lines_pkey PRIMARY KEY (id);


--
-- Name: supplier_invoices supplier_invoices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT supplier_invoices_pkey PRIMARY KEY (id);


--
-- Name: suppliers suppliers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suppliers
    ADD CONSTRAINT suppliers_pkey PRIMARY KEY (id);


--
-- Name: transactions transactions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_pkey PRIMARY KEY (id);


--
-- Name: approval_workflows uq_approvals_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_workflows
    ADD CONSTRAINT uq_approvals_org_code UNIQUE (organization_id, workflow_code);


--
-- Name: assurance_checks uq_assurance_checks_org_dedupe; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_checks
    ADD CONSTRAINT uq_assurance_checks_org_dedupe UNIQUE (organization_id, dedupe_key);


--
-- Name: assurance_checks uq_assurance_checks_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_checks
    ADD CONSTRAINT uq_assurance_checks_org_id UNIQUE (organization_id, id);


--
-- Name: assurance_runs uq_assurance_runs_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT uq_assurance_runs_org_code UNIQUE (organization_id, run_code);


--
-- Name: assurance_runs uq_assurance_runs_org_dedupe; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT uq_assurance_runs_org_dedupe UNIQUE (organization_id, dedupe_key);


--
-- Name: assurance_runs uq_assurance_runs_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT uq_assurance_runs_org_id UNIQUE (organization_id, id);


--
-- Name: assurance_cases uq_cases_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT uq_cases_org_id UNIQUE (organization_id, id);


--
-- Name: assurance_cases uq_cases_org_number; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT uq_cases_org_number UNIQUE (organization_id, case_number);


--
-- Name: contract_amendments uq_contract_amendments_org_ctr_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT uq_contract_amendments_org_ctr_code UNIQUE (organization_id, contract_id, amendment_code);


--
-- Name: contract_amendments uq_contract_amendments_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT uq_contract_amendments_org_id UNIQUE (organization_id, id);


--
-- Name: contract_clauses uq_contract_clauses_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_clauses
    ADD CONSTRAINT uq_contract_clauses_org_id UNIQUE (organization_id, id);


--
-- Name: contract_versions uq_contract_versions_org_ctr_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT uq_contract_versions_org_ctr_id UNIQUE (organization_id, contract_id, id);


--
-- Name: contract_versions uq_contract_versions_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT uq_contract_versions_org_id UNIQUE (organization_id, id);


--
-- Name: contract_versions uq_contract_versions_seq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT uq_contract_versions_seq UNIQUE (organization_id, contract_id, sequence_number);


--
-- Name: contract_versions uq_contract_versions_ver; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT uq_contract_versions_ver UNIQUE (organization_id, contract_id, version_number);


--
-- Name: contracts uq_contracts_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT uq_contracts_org_id UNIQUE (organization_id, id);


--
-- Name: contracts uq_contracts_org_number; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT uq_contracts_org_number UNIQUE (organization_id, contract_number);


--
-- Name: correlation_links uq_corr_links_org_edge; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT uq_corr_links_org_edge UNIQUE (organization_id, from_entity_type, from_entity_id, to_entity_type, to_entity_id, relationship_type);


--
-- Name: cross_source_correlation_audit uq_cs_corr_audit_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_audit
    ADD CONSTRAINT uq_cs_corr_audit_org_id UNIQUE (organization_id, id);


--
-- Name: cross_source_correlation_history uq_cs_corr_hist_org_corr_seq; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_history
    ADD CONSTRAINT uq_cs_corr_hist_org_corr_seq UNIQUE (organization_id, correlation_id, sequence_no);


--
-- Name: cross_source_correlation_history uq_cs_corr_hist_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_history
    ADD CONSTRAINT uq_cs_corr_hist_org_id UNIQUE (organization_id, id);


--
-- Name: cross_source_correlations uq_cs_corr_org_edge; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT uq_cs_corr_org_edge UNIQUE (organization_id, relationship_type, source_entity_type, source_canonical_id, target_entity_type, target_canonical_id);


--
-- Name: cross_source_correlations uq_cs_corr_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT uq_cs_corr_org_id UNIQUE (organization_id, id);


--
-- Name: cross_source_correlations uq_cs_corr_org_idemp; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT uq_cs_corr_org_idemp UNIQUE (organization_id, idempotency_key);


--
-- Name: contract_authority_resolutions uq_ctr_auth_res_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_authority_resolutions
    ADD CONSTRAINT uq_ctr_auth_res_org_id UNIQUE (organization_id, id);


--
-- Name: contract_conflicts uq_ctr_conflicts_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_conflicts
    ADD CONSTRAINT uq_ctr_conflicts_org_id UNIQUE (organization_id, id);


--
-- Name: document_extracted_facts uq_doc_ext_facts_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT uq_doc_ext_facts_org_id UNIQUE (organization_id, id);


--
-- Name: document_extraction_runs uq_doc_ext_runs_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extraction_runs
    ADD CONSTRAINT uq_doc_ext_runs_org_id UNIQUE (organization_id, id);


--
-- Name: document_fact_corrections uq_doc_fact_corr_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT uq_doc_fact_corr_org_id UNIQUE (organization_id, id);


--
-- Name: document_obligation_candidates uq_doc_obl_cand_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT uq_doc_obl_cand_org_id UNIQUE (organization_id, id);


--
-- Name: document_review_decisions uq_doc_rev_dec_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_review_decisions
    ADD CONSTRAINT uq_doc_rev_dec_org_id UNIQUE (organization_id, id);


--
-- Name: documents uq_documents_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT uq_documents_org_code UNIQUE (organization_id, document_code);


--
-- Name: documents uq_documents_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT uq_documents_org_id UNIQUE (organization_id, id);


--
-- Name: email_attachments uq_email_attachments_org_msg_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_attachments
    ADD CONSTRAINT uq_email_attachments_org_msg_ext UNIQUE (organization_id, email_message_id, external_attachment_id);


--
-- Name: supplier_email_messages uq_email_messages_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT uq_email_messages_org_code UNIQUE (organization_id, email_code);


--
-- Name: supplier_email_messages uq_email_messages_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT uq_email_messages_org_id UNIQUE (organization_id, id);


--
-- Name: supplier_email_messages uq_email_messages_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT uq_email_messages_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: external_entity_mappings uq_ext_mapping_org_sys_vendor; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT uq_ext_mapping_org_sys_vendor UNIQUE (organization_id, source_system, external_vendor_id);


--
-- Name: external_master_mappings uq_ext_master_map_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT uq_ext_master_map_org_id UNIQUE (organization_id, id);


--
-- Name: external_master_mappings uq_ext_master_map_org_src_type_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT uq_ext_master_map_org_src_type_ext UNIQUE (organization_id, source_system_id, entity_type, external_entity_id);


--
-- Name: goods_receipts uq_goods_receipts_org_grn_number; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT uq_goods_receipts_org_grn_number UNIQUE (organization_id, grn_number);


--
-- Name: goods_receipts uq_goods_receipts_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT uq_goods_receipts_org_id UNIQUE (organization_id, id);


--
-- Name: goods_receipts uq_goods_receipts_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT uq_goods_receipts_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: goods_receipt_lines uq_grn_lines_org_grn_linenum; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipt_lines
    ADD CONSTRAINT uq_grn_lines_org_grn_linenum UNIQUE (organization_id, goods_receipt_id, line_number);


--
-- Name: goods_receipt_lines uq_grn_lines_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipt_lines
    ADD CONSTRAINT uq_grn_lines_org_id UNIQUE (organization_id, id);


--
-- Name: idempotency_keys uq_idempotency_org_key_ep; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT uq_idempotency_org_key_ep UNIQUE (organization_id, idempotency_key, endpoint);


--
-- Name: ingestion_job_attempts uq_ing_attempts_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_job_attempts
    ADD CONSTRAINT uq_ing_attempts_org_id UNIQUE (organization_id, id);


--
-- Name: ingestion_job_attempts uq_ing_attempts_org_job_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_job_attempts
    ADD CONSTRAINT uq_ing_attempts_org_job_num UNIQUE (organization_id, job_id, attempt_number);


--
-- Name: ingestion_dead_letters uq_ing_dlq_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_dead_letters
    ADD CONSTRAINT uq_ing_dlq_org_id UNIQUE (organization_id, id);


--
-- Name: ingestion_idempotency_receipts uq_ing_idemp_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_idempotency_receipts
    ADD CONSTRAINT uq_ing_idemp_org_id UNIQUE (organization_id, id);


--
-- Name: ingestion_idempotency_receipts uq_ing_idemp_org_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_idempotency_receipts
    ADD CONSTRAINT uq_ing_idemp_org_key UNIQUE (organization_id, idempotency_key);


--
-- Name: ingestion_batches uq_ingestion_batches_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_batches
    ADD CONSTRAINT uq_ingestion_batches_org_code UNIQUE (organization_id, batch_code);


--
-- Name: ingestion_batches uq_ingestion_batches_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_batches
    ADD CONSTRAINT uq_ingestion_batches_org_id UNIQUE (organization_id, id);


--
-- Name: ingestion_events uq_ingestion_events_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_events
    ADD CONSTRAINT uq_ingestion_events_org_id UNIQUE (organization_id, id);


--
-- Name: ingestion_events uq_ingestion_events_org_src_evt; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_events
    ADD CONSTRAINT uq_ingestion_events_org_src_evt UNIQUE (organization_id, source_system_id, external_event_id);


--
-- Name: ingestion_jobs uq_ingestion_jobs_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_jobs
    ADD CONSTRAINT uq_ingestion_jobs_org_id UNIQUE (organization_id, id);


--
-- Name: supplier_invoice_lines uq_invoice_lines_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT uq_invoice_lines_org_id UNIQUE (organization_id, id);


--
-- Name: supplier_invoice_lines uq_invoice_lines_org_inv_linenum; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT uq_invoice_lines_org_inv_linenum UNIQUE (organization_id, invoice_id, line_number);


--
-- Name: legal_entities uq_legal_entities_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.legal_entities
    ADD CONSTRAINT uq_legal_entities_org_code UNIQUE (organization_id, code);


--
-- Name: legal_entities uq_legal_entities_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.legal_entities
    ADD CONSTRAINT uq_legal_entities_org_id UNIQUE (organization_id, id);


--
-- Name: non_conformance_reports uq_ncrs_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT uq_ncrs_org_id UNIQUE (organization_id, id);


--
-- Name: non_conformance_reports uq_ncrs_org_number; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT uq_ncrs_org_number UNIQUE (organization_id, ncr_number);


--
-- Name: non_conformance_reports uq_ncrs_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT uq_ncrs_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: obligation_state_transitions uq_obl_transitions_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligation_state_transitions
    ADD CONSTRAINT uq_obl_transitions_org_id UNIQUE (organization_id, id);


--
-- Name: obligations uq_obligations_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT uq_obligations_org_id UNIQUE (organization_id, id);


--
-- Name: organization_settings uq_org_settings_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.organization_settings
    ADD CONSTRAINT uq_org_settings_org_id UNIQUE (organization_id);


--
-- Name: payment_references uq_payment_refs_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT uq_payment_refs_org_id UNIQUE (organization_id, id);


--
-- Name: payment_references uq_payment_refs_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT uq_payment_refs_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: plants uq_plants_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.plants
    ADD CONSTRAINT uq_plants_org_code UNIQUE (organization_id, code);


--
-- Name: plants uq_plants_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.plants
    ADD CONSTRAINT uq_plants_org_id UNIQUE (organization_id, id);


--
-- Name: purchase_order_lines uq_po_lines_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_order_lines
    ADD CONSTRAINT uq_po_lines_org_id UNIQUE (organization_id, id);


--
-- Name: purchase_order_lines uq_po_lines_org_po_linenum; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_order_lines
    ADD CONSTRAINT uq_po_lines_org_po_linenum UNIQUE (organization_id, purchase_order_id, line_number);


--
-- Name: purchase_orders uq_purchase_orders_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT uq_purchase_orders_org_id UNIQUE (organization_id, id);


--
-- Name: purchase_orders uq_purchase_orders_org_po_number; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT uq_purchase_orders_org_po_number UNIQUE (organization_id, po_number);


--
-- Name: purchase_orders uq_purchase_orders_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT uq_purchase_orders_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: quality_inspections uq_quality_inspections_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT uq_quality_inspections_org_id UNIQUE (organization_id, id);


--
-- Name: quality_inspections uq_quality_inspections_org_lot; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT uq_quality_inspections_org_lot UNIQUE (organization_id, inspection_lot_number);


--
-- Name: quality_inspections uq_quality_inspections_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT uq_quality_inspections_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: quarantined_records uq_quarantined_records_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT uq_quarantined_records_org_id UNIQUE (organization_id, id);


--
-- Name: recovery_claims uq_recovery_claims_org_ref; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recovery_claims
    ADD CONSTRAINT uq_recovery_claims_org_ref UNIQUE (organization_id, claim_ref);


--
-- Name: service_entry_lines uq_service_entry_lines_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT uq_service_entry_lines_org_id UNIQUE (organization_id, id);


--
-- Name: service_entry_lines uq_service_entry_lines_org_ses_linenum; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT uq_service_entry_lines_org_ses_linenum UNIQUE (organization_id, service_entry_sheet_id, line_number);


--
-- Name: service_entry_sheets uq_service_entry_sheets_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT uq_service_entry_sheets_org_id UNIQUE (organization_id, id);


--
-- Name: service_entry_sheets uq_service_entry_sheets_org_ses_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT uq_service_entry_sheets_org_ses_num UNIQUE (organization_id, ses_number);


--
-- Name: service_entry_sheets uq_service_entry_sheets_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT uq_service_entry_sheets_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: service_incidents uq_service_incidents_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT uq_service_incidents_org_id UNIQUE (organization_id, id);


--
-- Name: service_incidents uq_service_incidents_org_inc_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT uq_service_incidents_org_inc_num UNIQUE (organization_id, incident_number);


--
-- Name: service_incidents uq_service_incidents_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT uq_service_incidents_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: service_milestones uq_service_milestones_org_ctr_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT uq_service_milestones_org_ctr_code UNIQUE (organization_id, contract_id, milestone_code);


--
-- Name: service_milestones uq_service_milestones_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT uq_service_milestones_org_id UNIQUE (organization_id, id);


--
-- Name: service_milestones uq_service_milestones_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT uq_service_milestones_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: service_rate_cards uq_service_rate_cards_org_ctr_code_eff; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT uq_service_rate_cards_org_ctr_code_eff UNIQUE (organization_id, contract_id, rate_card_code, effective_from);


--
-- Name: service_rate_cards uq_service_rate_cards_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT uq_service_rate_cards_org_id UNIQUE (organization_id, id);


--
-- Name: service_sla_definitions uq_service_sla_defs_org_ctr_code_eff; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT uq_service_sla_defs_org_ctr_code_eff UNIQUE (organization_id, contract_id, sla_code, effective_from);


--
-- Name: service_sla_definitions uq_service_sla_defs_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT uq_service_sla_defs_org_id UNIQUE (organization_id, id);


--
-- Name: service_sla_measurements uq_service_sla_meas_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT uq_service_sla_meas_org_id UNIQUE (organization_id, id);


--
-- Name: service_sla_measurements uq_service_sla_meas_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT uq_service_sla_meas_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: service_timesheets uq_service_timesheets_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT uq_service_timesheets_org_id UNIQUE (organization_id, id);


--
-- Name: service_timesheets uq_service_timesheets_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT uq_service_timesheets_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: service_work_orders uq_service_work_orders_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT uq_service_work_orders_org_id UNIQUE (organization_id, id);


--
-- Name: service_work_orders uq_service_work_orders_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT uq_service_work_orders_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: service_work_orders uq_service_work_orders_org_wo_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT uq_service_work_orders_org_wo_num UNIQUE (organization_id, work_order_number);


--
-- Name: source_systems uq_source_systems_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_systems
    ADD CONSTRAINT uq_source_systems_org_code UNIQUE (organization_id, system_code);


--
-- Name: source_systems uq_source_systems_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_systems
    ADD CONSTRAINT uq_source_systems_org_id UNIQUE (organization_id, id);


--
-- Name: source_retrieval_audit uq_src_ret_audit_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_retrieval_audit
    ADD CONSTRAINT uq_src_ret_audit_org_id UNIQUE (organization_id, id);


--
-- Name: supplier_invoices uq_supplier_invoices_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT uq_supplier_invoices_org_id UNIQUE (organization_id, id);


--
-- Name: supplier_invoices uq_supplier_invoices_org_src_ext; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT uq_supplier_invoices_org_src_ext UNIQUE (organization_id, source_system_id, external_record_id);


--
-- Name: suppliers uq_suppliers_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suppliers
    ADD CONSTRAINT uq_suppliers_org_code UNIQUE (organization_id, code);


--
-- Name: suppliers uq_suppliers_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suppliers
    ADD CONSTRAINT uq_suppliers_org_id UNIQUE (organization_id, id);


--
-- Name: source_sync_checkpoints uq_sync_checkpoints_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_sync_checkpoints
    ADD CONSTRAINT uq_sync_checkpoints_org_id UNIQUE (organization_id, id);


--
-- Name: source_sync_checkpoints uq_sync_checkpoints_org_src_entity; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_sync_checkpoints
    ADD CONSTRAINT uq_sync_checkpoints_org_src_entity UNIQUE (organization_id, source_system_id, source_entity_type);


--
-- Name: transactions uq_transactions_org_dedupe; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT uq_transactions_org_dedupe UNIQUE (organization_id, dedupe_hash);


--
-- Name: transactions uq_transactions_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT uq_transactions_org_id UNIQUE (organization_id, id);


--
-- Name: users uq_users_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT uq_users_org_id UNIQUE (organization_id, id);


--
-- Name: v4_amendment_approvals uq_v4_amendment_approvals_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_approvals
    ADD CONSTRAINT uq_v4_amendment_approvals_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_approval_matrices uq_v4_app_mat_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_approval_matrices
    ADD CONSTRAINT uq_v4_app_mat_code UNIQUE (organization_id, matrix_code);


--
-- Name: v4_approval_matrices uq_v4_app_mat_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_approval_matrices
    ADD CONSTRAINT uq_v4_app_mat_pk UNIQUE (organization_id, id);


--
-- Name: v4_maintenance_assets uq_v4_asset_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_assets
    ADD CONSTRAINT uq_v4_asset_code UNIQUE (organization_id, asset_code);


--
-- Name: v4_maintenance_assets uq_v4_asset_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_assets
    ADD CONSTRAINT uq_v4_asset_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_beneficial_ownership_links uq_v4_beneficial_ownership_links_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_beneficial_ownership_links
    ADD CONSTRAINT uq_v4_beneficial_ownership_links_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_business_units uq_v4_bu_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_business_units
    ADD CONSTRAINT uq_v4_bu_org_code UNIQUE (organization_id, unit_code);


--
-- Name: v4_business_units uq_v4_bu_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_business_units
    ADD CONSTRAINT uq_v4_bu_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_case_findings uq_v4_case_finding_pair; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_findings
    ADD CONSTRAINT uq_v4_case_finding_pair UNIQUE (organization_id, case_id, finding_id);


--
-- Name: v4_case_sla_events uq_v4_case_sla_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_sla_events
    ADD CONSTRAINT uq_v4_case_sla_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_case_sla_policies uq_v4_case_sla_policies_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_sla_policies
    ADD CONSTRAINT uq_v4_case_sla_policies_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_case_tasks uq_v4_case_tasks_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_tasks
    ADD CONSTRAINT uq_v4_case_tasks_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_communication_threads uq_v4_comm_thread_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_threads
    ADD CONSTRAINT uq_v4_comm_thread_code UNIQUE (organization_id, thread_code);


--
-- Name: v4_communication_threads uq_v4_comm_thread_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_threads
    ADD CONSTRAINT uq_v4_comm_thread_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_commercial_schedules uq_v4_commercial_schedules_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_commercial_schedules
    ADD CONSTRAINT uq_v4_commercial_schedules_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_commodities uq_v4_commodities_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_commodities
    ADD CONSTRAINT uq_v4_commodities_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_communication_channels uq_v4_communication_channels_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_channels
    ADD CONSTRAINT uq_v4_communication_channels_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_communication_consents uq_v4_communication_consents_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_consents
    ADD CONSTRAINT uq_v4_communication_consents_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_communication_delivery_events uq_v4_communication_delivery_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_delivery_events
    ADD CONSTRAINT uq_v4_communication_delivery_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_communication_templates uq_v4_communication_templates_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_templates
    ADD CONSTRAINT uq_v4_communication_templates_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_configuration_approvals uq_v4_configuration_approvals_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_configuration_approvals
    ADD CONSTRAINT uq_v4_configuration_approvals_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_configuration_sets uq_v4_configuration_sets_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_configuration_sets
    ADD CONSTRAINT uq_v4_configuration_sets_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_connector_mappings uq_v4_connector_mappings_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_connector_mappings
    ADD CONSTRAINT uq_v4_connector_mappings_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_delivery_terms uq_v4_contract_delivery_terms_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_delivery_terms
    ADD CONSTRAINT uq_v4_contract_delivery_terms_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_events uq_v4_contract_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_events
    ADD CONSTRAINT uq_v4_contract_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_line_scopes uq_v4_contract_line_scopes_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_line_scopes
    ADD CONSTRAINT uq_v4_contract_line_scopes_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_obligation_refs uq_v4_contract_obligation_refs_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_obligation_refs
    ADD CONSTRAINT uq_v4_contract_obligation_refs_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_payment_terms uq_v4_contract_payment_terms_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_payment_terms
    ADD CONSTRAINT uq_v4_contract_payment_terms_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_price_components uq_v4_contract_price_components_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_price_components
    ADD CONSTRAINT uq_v4_contract_price_components_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_quality_terms uq_v4_contract_quality_terms_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_quality_terms
    ADD CONSTRAINT uq_v4_contract_quality_terms_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_relationships uq_v4_contract_relationships_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_relationships
    ADD CONSTRAINT uq_v4_contract_relationships_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_renewal_options uq_v4_contract_renewal_options_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_renewal_options
    ADD CONSTRAINT uq_v4_contract_renewal_options_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_scopes uq_v4_contract_scopes_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_scopes
    ADD CONSTRAINT uq_v4_contract_scopes_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_corporate_organisations uq_v4_corp_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT uq_v4_corp_org_code UNIQUE (organization_id, org_code);


--
-- Name: v4_corporate_organisations uq_v4_corp_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT uq_v4_corp_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_corrective_action_items uq_v4_corrective_action_items_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_action_items
    ADD CONSTRAINT uq_v4_corrective_action_items_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_corrective_action_plans uq_v4_corrective_action_plans_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_action_plans
    ADD CONSTRAINT uq_v4_corrective_action_plans_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_corrective_actions uq_v4_corrective_actions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_actions
    ADD CONSTRAINT uq_v4_corrective_actions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_cost_allocations uq_v4_cost_allocations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_cost_allocations
    ADD CONSTRAINT uq_v4_cost_allocations_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_cost_centres uq_v4_cost_centres_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_cost_centres
    ADD CONSTRAINT uq_v4_cost_centres_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_credit_entitlements uq_v4_cred_ent_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT uq_v4_cred_ent_code UNIQUE (organization_id, entitlement_code);


--
-- Name: v4_credit_entitlements uq_v4_cred_ent_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT uq_v4_cred_ent_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_credit_debit_note_lines uq_v4_credit_debit_note_lines_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_debit_note_lines
    ADD CONSTRAINT uq_v4_credit_debit_note_lines_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_credit_recovery_events uq_v4_credit_recovery_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_recovery_events
    ADD CONSTRAINT uq_v4_credit_recovery_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_lines uq_v4_ctr_line_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT uq_v4_ctr_line_num UNIQUE (organization_id, contract_id, line_number);


--
-- Name: v4_contract_lines uq_v4_ctr_line_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT uq_v4_ctr_line_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_parties uq_v4_ctr_party_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_parties
    ADD CONSTRAINT uq_v4_ctr_party_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_contract_pricing_terms uq_v4_ctr_pt_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_pricing_terms
    ADD CONSTRAINT uq_v4_ctr_pt_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_customs_valuations uq_v4_customs_valuations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_customs_valuations
    ADD CONSTRAINT uq_v4_customs_valuations_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_data_lineage_edges uq_v4_data_lineage_edges_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_data_lineage_edges
    ADD CONSTRAINT uq_v4_data_lineage_edges_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_data_quality_issues uq_v4_data_quality_issues_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_data_quality_issues
    ADD CONSTRAINT uq_v4_data_quality_issues_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_delivery_events uq_v4_delivery_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_delivery_events
    ADD CONSTRAINT uq_v4_delivery_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_document_versions uq_v4_doc_ver_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_versions
    ADD CONSTRAINT uq_v4_doc_ver_num UNIQUE (organization_id, document_id, version_number);


--
-- Name: v4_document_versions uq_v4_doc_ver_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_versions
    ADD CONSTRAINT uq_v4_doc_ver_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_document_access_policies uq_v4_document_access_policies_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_access_policies
    ADD CONSTRAINT uq_v4_document_access_policies_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_document_processing_issues uq_v4_document_processing_issues_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_processing_issues
    ADD CONSTRAINT uq_v4_document_processing_issues_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_document_relations uq_v4_document_relations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_relations
    ADD CONSTRAINT uq_v4_document_relations_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_document_sections uq_v4_document_sections_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_sections
    ADD CONSTRAINT uq_v4_document_sections_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_downtime_events uq_v4_downtime_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_downtime_events
    ADD CONSTRAINT uq_v4_downtime_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evaluation_runs uq_v4_eval_run_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_runs
    ADD CONSTRAINT uq_v4_eval_run_code UNIQUE (organization_id, run_code);


--
-- Name: v4_evaluation_runs uq_v4_eval_run_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_runs
    ADD CONSTRAINT uq_v4_eval_run_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evaluation_targets uq_v4_evaluation_targets_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_targets
    ADD CONSTRAINT uq_v4_evaluation_targets_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evidence_assessments uq_v4_evidence_assessments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_assessments
    ADD CONSTRAINT uq_v4_evidence_assessments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evidence_conflicts uq_v4_evidence_conflicts_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_conflicts
    ADD CONSTRAINT uq_v4_evidence_conflicts_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evidence_provenance_events uq_v4_evidence_provenance_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_provenance_events
    ADD CONSTRAINT uq_v4_evidence_provenance_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evidence_requirements uq_v4_evidence_requirements_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_requirements
    ADD CONSTRAINT uq_v4_evidence_requirements_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_evidence_versions uq_v4_evidence_versions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_versions
    ADD CONSTRAINT uq_v4_evidence_versions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_financial_adjustments uq_v4_financial_adjustments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_financial_adjustments
    ADD CONSTRAINT uq_v4_financial_adjustments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_findings uq_v4_finding_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT uq_v4_finding_code UNIQUE (organization_id, finding_code);


--
-- Name: v4_finding_evidence_links uq_v4_finding_evidence_links_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_finding_evidence_links
    ADD CONSTRAINT uq_v4_finding_evidence_links_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_findings uq_v4_finding_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT uq_v4_finding_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_functional_locations uq_v4_functional_locations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_functional_locations
    ADD CONSTRAINT uq_v4_functional_locations_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_fx_calculations uq_v4_fx_calculations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_calculations
    ADD CONSTRAINT uq_v4_fx_calculations_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_geographies uq_v4_geographies_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_geographies
    ADD CONSTRAINT uq_v4_geographies_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_group_memberships uq_v4_gm_org_user_grp; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_group_memberships
    ADD CONSTRAINT uq_v4_gm_org_user_grp UNIQUE (organization_id, user_id, group_id);


--
-- Name: v4_goods_catalog_items uq_v4_goods_catalog_items_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_goods_catalog_items
    ADD CONSTRAINT uq_v4_goods_catalog_items_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_platform_groups uq_v4_groups_org_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_groups
    ADD CONSTRAINT uq_v4_groups_org_key UNIQUE (organization_id, group_key);


--
-- Name: v4_platform_groups uq_v4_groups_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_groups
    ADD CONSTRAINT uq_v4_groups_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_identity_merge_events uq_v4_identity_merge_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_identity_merge_events
    ADD CONSTRAINT uq_v4_identity_merge_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_impact_assessments uq_v4_impact_assessments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_impact_assessments
    ADD CONSTRAINT uq_v4_impact_assessments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_indexation_rules uq_v4_indexation_rules_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_indexation_rules
    ADD CONSTRAINT uq_v4_indexation_rules_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_inspection_measurements uq_v4_inspection_measurements_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_inspection_measurements
    ADD CONSTRAINT uq_v4_inspection_measurements_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_inspection_plans uq_v4_inspection_plans_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_inspection_plans
    ADD CONSTRAINT uq_v4_inspection_plans_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_invoice_holds uq_v4_invoice_holds_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_invoice_holds
    ADD CONSTRAINT uq_v4_invoice_holds_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_invoice_tax_lines uq_v4_invoice_tax_lines_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_invoice_tax_lines
    ADD CONSTRAINT uq_v4_invoice_tax_lines_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_kpi_definitions uq_v4_kpi_definitions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_kpi_definitions
    ADD CONSTRAINT uq_v4_kpi_definitions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_legal_holds uq_v4_legal_holds_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_legal_holds
    ADD CONSTRAINT uq_v4_legal_holds_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_maintenance_acceptances uq_v4_maintenance_acceptances_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_acceptances
    ADD CONSTRAINT uq_v4_maintenance_acceptances_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_maintenance_plan_tasks uq_v4_maintenance_plan_tasks_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_plan_tasks
    ADD CONSTRAINT uq_v4_maintenance_plan_tasks_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_metric_snapshots uq_v4_metric_snapshots_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_metric_snapshots
    ADD CONSTRAINT uq_v4_metric_snapshots_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_monitoring_rules uq_v4_mon_rule_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_rules
    ADD CONSTRAINT uq_v4_mon_rule_code UNIQUE (organization_id, rule_code);


--
-- Name: v4_monitoring_rules uq_v4_mon_rule_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_rules
    ADD CONSTRAINT uq_v4_mon_rule_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_monitoring_events uq_v4_monitoring_events_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_events
    ADD CONSTRAINT uq_v4_monitoring_events_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_monitoring_subscriptions uq_v4_monitoring_subscriptions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_subscriptions
    ADD CONSTRAINT uq_v4_monitoring_subscriptions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_versions uq_v4_obl_ver_num; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT uq_v4_obl_ver_num UNIQUE (organization_id, obligation_id, version_number);


--
-- Name: v4_obligation_versions uq_v4_obl_ver_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT uq_v4_obl_ver_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_applicability_instances uq_v4_obligation_applicability_instances_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_applicability_instances
    ADD CONSTRAINT uq_v4_obligation_applicability_instances_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_deadline_instances uq_v4_obligation_deadline_instances_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_deadline_instances
    ADD CONSTRAINT uq_v4_obligation_deadline_instances_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_deadlines uq_v4_obligation_deadlines_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_deadlines
    ADD CONSTRAINT uq_v4_obligation_deadlines_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_dependencies uq_v4_obligation_dependencies_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_dependencies
    ADD CONSTRAINT uq_v4_obligation_dependencies_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_evidence_requirements uq_v4_obligation_evidence_requirements_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_evidence_requirements
    ADD CONSTRAINT uq_v4_obligation_evidence_requirements_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_scopes uq_v4_obligation_scopes_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_scopes
    ADD CONSTRAINT uq_v4_obligation_scopes_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_source_links uq_v4_obligation_source_links_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_source_links
    ADD CONSTRAINT uq_v4_obligation_source_links_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_triggers uq_v4_obligation_triggers_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_triggers
    ADD CONSTRAINT uq_v4_obligation_triggers_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_obligation_types uq_v4_obligation_types_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_types
    ADD CONSTRAINT uq_v4_obligation_types_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_organisation_site_assignments uq_v4_organisation_site_assignments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_organisation_site_assignments
    ADD CONSTRAINT uq_v4_organisation_site_assignments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_origin_determinations uq_v4_origin_determinations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_origin_determinations
    ADD CONSTRAINT uq_v4_origin_determinations_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_part_supplier_qualifications uq_v4_part_supplier_qualifications_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_part_supplier_qualifications
    ADD CONSTRAINT uq_v4_part_supplier_qualifications_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_platform_permissions uq_v4_perms_org_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_permissions
    ADD CONSTRAINT uq_v4_perms_org_key UNIQUE (organization_id, permission_key);


--
-- Name: v4_platform_permissions uq_v4_perms_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_permissions
    ADD CONSTRAINT uq_v4_perms_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_pm_plans uq_v4_pm_plan_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_pm_plans
    ADD CONSTRAINT uq_v4_pm_plan_code UNIQUE (organization_id, plan_code);


--
-- Name: v4_pm_plans uq_v4_pm_plan_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_pm_plans
    ADD CONSTRAINT uq_v4_pm_plan_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_procurement_categories uq_v4_procurement_categories_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_procurement_categories
    ADD CONSTRAINT uq_v4_procurement_categories_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_product_programs uq_v4_product_programs_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_product_programs
    ADD CONSTRAINT uq_v4_product_programs_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_purchase_order_change_orders uq_v4_purchase_order_change_orders_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_order_change_orders
    ADD CONSTRAINT uq_v4_purchase_order_change_orders_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_purchase_order_schedules uq_v4_purchase_order_schedules_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_order_schedules
    ADD CONSTRAINT uq_v4_purchase_order_schedules_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_purchase_requisitions uq_v4_purchase_requisitions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_requisitions
    ADD CONSTRAINT uq_v4_purchase_requisitions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_quality_certificates uq_v4_quality_certificates_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_quality_certificates
    ADD CONSTRAINT uq_v4_quality_certificates_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_quality_profiles uq_v4_quality_profiles_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_quality_profiles
    ADD CONSTRAINT uq_v4_quality_profiles_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_rebate_programs uq_v4_rebate_programs_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_rebate_programs
    ADD CONSTRAINT uq_v4_rebate_programs_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_renewal_notice_calendars uq_v4_renewal_notice_calendars_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_renewal_notice_calendars
    ADD CONSTRAINT uq_v4_renewal_notice_calendars_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_replacement_commercial_links uq_v4_replacement_commercial_links_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_commercial_links
    ADD CONSTRAINT uq_v4_replacement_commercial_links_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_replacement_receipts uq_v4_replacement_receipts_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_receipts
    ADD CONSTRAINT uq_v4_replacement_receipts_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_replacement_requests uq_v4_replacement_requests_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_requests
    ADD CONSTRAINT uq_v4_replacement_requests_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_report_definitions uq_v4_report_definitions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_report_definitions
    ADD CONSTRAINT uq_v4_report_definitions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_report_runs uq_v4_report_runs_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_report_runs
    ADD CONSTRAINT uq_v4_report_runs_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_retention_policies uq_v4_retention_policies_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_retention_policies
    ADD CONSTRAINT uq_v4_retention_policies_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_returns_and_rejections uq_v4_returns_and_rejections_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_returns_and_rejections
    ADD CONSTRAINT uq_v4_returns_and_rejections_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_risk_assessments uq_v4_risk_assessments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_assessments
    ADD CONSTRAINT uq_v4_risk_assessments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_risk_indicators uq_v4_risk_indicators_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_indicators
    ADD CONSTRAINT uq_v4_risk_indicators_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_platform_roles uq_v4_roles_org_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_roles
    ADD CONSTRAINT uq_v4_roles_org_key UNIQUE (organization_id, role_key);


--
-- Name: v4_platform_roles uq_v4_roles_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_roles
    ADD CONSTRAINT uq_v4_roles_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_rule_versions uq_v4_rule_versions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_rule_versions
    ADD CONSTRAINT uq_v4_rule_versions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_sanctions_screenings uq_v4_sanc_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_sanctions_screenings
    ADD CONSTRAINT uq_v4_sanc_code UNIQUE (organization_id, screening_code);


--
-- Name: v4_sanctions_screenings uq_v4_sanc_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_sanctions_screenings
    ADD CONSTRAINT uq_v4_sanc_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_scenario_definitions uq_v4_scenario_definitions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_scenario_definitions
    ADD CONSTRAINT uq_v4_scenario_definitions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_scenario_runs uq_v4_scenario_runs_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_scenario_runs
    ADD CONSTRAINT uq_v4_scenario_runs_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_screening_reviews uq_v4_screening_reviews_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_reviews
    ADD CONSTRAINT uq_v4_screening_reviews_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_screening_runs uq_v4_screening_runs_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_runs
    ADD CONSTRAINT uq_v4_screening_runs_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_screening_sources uq_v4_screening_sources_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_sources
    ADD CONSTRAINT uq_v4_screening_sources_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_screening_subjects uq_v4_screening_subjects_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_subjects
    ADD CONSTRAINT uq_v4_screening_subjects_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_service_catalog_items uq_v4_service_catalog_items_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_catalog_items
    ADD CONSTRAINT uq_v4_service_catalog_items_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_site_addresses uq_v4_site_addresses_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_addresses
    ADD CONSTRAINT uq_v4_site_addresses_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_site_calendars uq_v4_site_cal_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_calendars
    ADD CONSTRAINT uq_v4_site_cal_code UNIQUE (organization_id, calendar_code);


--
-- Name: v4_site_calendars uq_v4_site_cal_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_calendars
    ADD CONSTRAINT uq_v4_site_cal_pk UNIQUE (organization_id, id);


--
-- Name: v4_site_holidays uq_v4_site_hol_date; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_holidays
    ADD CONSTRAINT uq_v4_site_hol_date UNIQUE (organization_id, calendar_id, holiday_date);


--
-- Name: v4_site_relationships uq_v4_site_relationships_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_relationships
    ADD CONSTRAINT uq_v4_site_relationships_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_source_objects uq_v4_source_objects_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_source_objects
    ADD CONSTRAINT uq_v4_source_objects_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_source_record_versions uq_v4_source_record_versions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_source_record_versions
    ADD CONSTRAINT uq_v4_source_record_versions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_groups uq_v4_sup_grp_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_groups
    ADD CONSTRAINT uq_v4_sup_grp_org_code UNIQUE (organization_id, group_code);


--
-- Name: v4_supplier_groups uq_v4_sup_grp_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_groups
    ADD CONSTRAINT uq_v4_sup_grp_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_identifiers uq_v4_sup_ident_scoped; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_identifiers
    ADD CONSTRAINT uq_v4_sup_ident_scoped UNIQUE (organization_id, supplier_legal_entity_id, id_type, jurisdiction_code, id_value);


--
-- Name: v4_supplier_legal_entities uq_v4_sup_le_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT uq_v4_sup_le_org_code UNIQUE (organization_id, entity_code);


--
-- Name: v4_supplier_legal_entities uq_v4_sup_le_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT uq_v4_sup_le_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_site_approvals uq_v4_sup_site_app_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_site_approvals
    ADD CONSTRAINT uq_v4_sup_site_app_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_sites uq_v4_sup_site_org_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_sites
    ADD CONSTRAINT uq_v4_sup_site_org_code UNIQUE (organization_id, site_code);


--
-- Name: v4_supplier_sites uq_v4_sup_site_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_sites
    ADD CONSTRAINT uq_v4_sup_site_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_addresses uq_v4_supplier_addresses_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_addresses
    ADD CONSTRAINT uq_v4_supplier_addresses_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_buyer_relationships uq_v4_supplier_buyer_relationships_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_buyer_relationships
    ADD CONSTRAINT uq_v4_supplier_buyer_relationships_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_capabilities uq_v4_supplier_capabilities_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_capabilities
    ADD CONSTRAINT uq_v4_supplier_capabilities_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_categories uq_v4_supplier_categories_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_categories
    ADD CONSTRAINT uq_v4_supplier_categories_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_category_assignments uq_v4_supplier_category_assignments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_category_assignments
    ADD CONSTRAINT uq_v4_supplier_category_assignments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_certifications uq_v4_supplier_certifications_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_certifications
    ADD CONSTRAINT uq_v4_supplier_certifications_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_contacts uq_v4_supplier_contacts_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_contacts
    ADD CONSTRAINT uq_v4_supplier_contacts_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_financial_profiles uq_v4_supplier_financial_profiles_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_financial_profiles
    ADD CONSTRAINT uq_v4_supplier_financial_profiles_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_relationships uq_v4_supplier_relationships_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_relationships
    ADD CONSTRAINT uq_v4_supplier_relationships_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_responses uq_v4_supplier_responses_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_responses
    ADD CONSTRAINT uq_v4_supplier_responses_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_risk_profiles uq_v4_supplier_risk_profiles_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_risk_profiles
    ADD CONSTRAINT uq_v4_supplier_risk_profiles_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_scorecards uq_v4_supplier_scorecards_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_scorecards
    ADD CONSTRAINT uq_v4_supplier_scorecards_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_supplier_status_history uq_v4_supplier_status_history_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_status_history
    ADD CONSTRAINT uq_v4_supplier_status_history_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_service_accounts uq_v4_svc_accts_org_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_accounts
    ADD CONSTRAINT uq_v4_svc_accts_org_key UNIQUE (organization_id, account_key);


--
-- Name: v4_service_accounts uq_v4_svc_accts_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_accounts
    ADD CONSTRAINT uq_v4_svc_accts_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_tariff_measures uq_v4_tariff_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tariff_measures
    ADD CONSTRAINT uq_v4_tariff_code UNIQUE (organization_id, measure_code);


--
-- Name: v4_tenant_regions uq_v4_tenant_regions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenant_regions
    ADD CONSTRAINT uq_v4_tenant_regions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_tenants uq_v4_tenants_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenants
    ADD CONSTRAINT uq_v4_tenants_key UNIQUE (tenant_key);


--
-- Name: v4_tenants uq_v4_tenants_org_id; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenants
    ADD CONSTRAINT uq_v4_tenants_org_id UNIQUE (organization_id);


--
-- Name: v4_tenants uq_v4_tenants_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenants
    ADD CONSTRAINT uq_v4_tenants_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_tolerance_profiles uq_v4_tol_prof_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tolerance_profiles
    ADD CONSTRAINT uq_v4_tol_prof_code UNIQUE (organization_id, profile_code);


--
-- Name: v4_tolerance_profiles uq_v4_tol_prof_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tolerance_profiles
    ADD CONSTRAINT uq_v4_tol_prof_pk UNIQUE (organization_id, id);


--
-- Name: v4_trade_assessments uq_v4_trade_assessments_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_assessments
    ADD CONSTRAINT uq_v4_trade_assessments_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_trade_classifications uq_v4_trade_classifications_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_classifications
    ADD CONSTRAINT uq_v4_trade_classifications_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_trade_cost_components uq_v4_trade_cost_components_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_cost_components
    ADD CONSTRAINT uq_v4_trade_cost_components_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_trade_entries uq_v4_trade_entries_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_entries
    ADD CONSTRAINT uq_v4_trade_entries_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_trade_rule_sources uq_v4_trade_rule_sources_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_rule_sources
    ADD CONSTRAINT uq_v4_trade_rule_sources_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_units_of_measure uq_v4_units_of_measure_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_units_of_measure
    ADD CONSTRAINT uq_v4_units_of_measure_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_uom_conversions uq_v4_uom_conversions_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_uom_conversions
    ADD CONSTRAINT uq_v4_uom_conversions_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_warranty_claims uq_v4_warr_claim_code; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_claims
    ADD CONSTRAINT uq_v4_warr_claim_code UNIQUE (organization_id, claim_code);


--
-- Name: v4_warranty_terms uq_v4_warr_term_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_terms
    ADD CONSTRAINT uq_v4_warr_term_org_pk UNIQUE (organization_id, id);


--
-- Name: v4_work_order_operations uq_v4_work_order_operations_org_pk; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_operations
    ADD CONSTRAINT uq_v4_work_order_operations_org_pk UNIQUE (organization_id, id);


--
-- Name: users users_email_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_email_key UNIQUE (email);


--
-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);


--
-- Name: v4_amendment_approvals v4_amendment_approvals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_approvals
    ADD CONSTRAINT v4_amendment_approvals_pkey PRIMARY KEY (id);


--
-- Name: v4_amendment_changes v4_amendment_changes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_changes
    ADD CONSTRAINT v4_amendment_changes_pkey PRIMARY KEY (id);


--
-- Name: v4_amendment_signatories v4_amendment_signatories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_signatories
    ADD CONSTRAINT v4_amendment_signatories_pkey PRIMARY KEY (id);


--
-- Name: v4_approval_matrices v4_approval_matrices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_approval_matrices
    ADD CONSTRAINT v4_approval_matrices_pkey PRIMARY KEY (id);


--
-- Name: v4_beneficial_ownership_links v4_beneficial_ownership_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_beneficial_ownership_links
    ADD CONSTRAINT v4_beneficial_ownership_links_pkey PRIMARY KEY (id);


--
-- Name: v4_business_units v4_business_units_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_business_units
    ADD CONSTRAINT v4_business_units_pkey PRIMARY KEY (id);


--
-- Name: v4_case_findings v4_case_findings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_findings
    ADD CONSTRAINT v4_case_findings_pkey PRIMARY KEY (id);


--
-- Name: v4_case_sla_events v4_case_sla_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_sla_events
    ADD CONSTRAINT v4_case_sla_events_pkey PRIMARY KEY (id);


--
-- Name: v4_case_sla_policies v4_case_sla_policies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_sla_policies
    ADD CONSTRAINT v4_case_sla_policies_pkey PRIMARY KEY (id);


--
-- Name: v4_case_tasks v4_case_tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_tasks
    ADD CONSTRAINT v4_case_tasks_pkey PRIMARY KEY (id);


--
-- Name: v4_commercial_schedules v4_commercial_schedules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_commercial_schedules
    ADD CONSTRAINT v4_commercial_schedules_pkey PRIMARY KEY (id);


--
-- Name: v4_commodities v4_commodities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_commodities
    ADD CONSTRAINT v4_commodities_pkey PRIMARY KEY (id);


--
-- Name: v4_communication_channels v4_communication_channels_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_channels
    ADD CONSTRAINT v4_communication_channels_pkey PRIMARY KEY (id);


--
-- Name: v4_communication_consents v4_communication_consents_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_consents
    ADD CONSTRAINT v4_communication_consents_pkey PRIMARY KEY (id);


--
-- Name: v4_communication_delivery_events v4_communication_delivery_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_delivery_events
    ADD CONSTRAINT v4_communication_delivery_events_pkey PRIMARY KEY (id);


--
-- Name: v4_communication_messages v4_communication_messages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_messages
    ADD CONSTRAINT v4_communication_messages_pkey PRIMARY KEY (id);


--
-- Name: v4_communication_templates v4_communication_templates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_templates
    ADD CONSTRAINT v4_communication_templates_pkey PRIMARY KEY (id);


--
-- Name: v4_communication_threads v4_communication_threads_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_threads
    ADD CONSTRAINT v4_communication_threads_pkey PRIMARY KEY (id);


--
-- Name: v4_configuration_approvals v4_configuration_approvals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_configuration_approvals
    ADD CONSTRAINT v4_configuration_approvals_pkey PRIMARY KEY (id);


--
-- Name: v4_configuration_sets v4_configuration_sets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_configuration_sets
    ADD CONSTRAINT v4_configuration_sets_pkey PRIMARY KEY (id);


--
-- Name: v4_connector_mappings v4_connector_mappings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_connector_mappings
    ADD CONSTRAINT v4_connector_mappings_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_delivery_terms v4_contract_delivery_terms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_delivery_terms
    ADD CONSTRAINT v4_contract_delivery_terms_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_events v4_contract_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_events
    ADD CONSTRAINT v4_contract_events_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_line_scopes v4_contract_line_scopes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_line_scopes
    ADD CONSTRAINT v4_contract_line_scopes_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_lines v4_contract_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT v4_contract_lines_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_obligation_refs v4_contract_obligation_refs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_obligation_refs
    ADD CONSTRAINT v4_contract_obligation_refs_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_parties v4_contract_parties_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_parties
    ADD CONSTRAINT v4_contract_parties_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_payment_terms v4_contract_payment_terms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_payment_terms
    ADD CONSTRAINT v4_contract_payment_terms_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_price_components v4_contract_price_components_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_price_components
    ADD CONSTRAINT v4_contract_price_components_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_pricing_terms v4_contract_pricing_terms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_pricing_terms
    ADD CONSTRAINT v4_contract_pricing_terms_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_quality_terms v4_contract_quality_terms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_quality_terms
    ADD CONSTRAINT v4_contract_quality_terms_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_relationships v4_contract_relationships_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_relationships
    ADD CONSTRAINT v4_contract_relationships_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_renewal_options v4_contract_renewal_options_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_renewal_options
    ADD CONSTRAINT v4_contract_renewal_options_pkey PRIMARY KEY (id);


--
-- Name: v4_contract_scopes v4_contract_scopes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_scopes
    ADD CONSTRAINT v4_contract_scopes_pkey PRIMARY KEY (id);


--
-- Name: v4_corporate_organisations v4_corporate_organisations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT v4_corporate_organisations_pkey PRIMARY KEY (id);


--
-- Name: v4_corrective_action_items v4_corrective_action_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_action_items
    ADD CONSTRAINT v4_corrective_action_items_pkey PRIMARY KEY (id);


--
-- Name: v4_corrective_action_plans v4_corrective_action_plans_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_action_plans
    ADD CONSTRAINT v4_corrective_action_plans_pkey PRIMARY KEY (id);


--
-- Name: v4_corrective_actions v4_corrective_actions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_actions
    ADD CONSTRAINT v4_corrective_actions_pkey PRIMARY KEY (id);


--
-- Name: v4_cost_allocations v4_cost_allocations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_cost_allocations
    ADD CONSTRAINT v4_cost_allocations_pkey PRIMARY KEY (id);


--
-- Name: v4_cost_centres v4_cost_centres_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_cost_centres
    ADD CONSTRAINT v4_cost_centres_pkey PRIMARY KEY (id);


--
-- Name: v4_credit_applications v4_credit_applications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_applications
    ADD CONSTRAINT v4_credit_applications_pkey PRIMARY KEY (id);


--
-- Name: v4_credit_debit_note_lines v4_credit_debit_note_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_debit_note_lines
    ADD CONSTRAINT v4_credit_debit_note_lines_pkey PRIMARY KEY (id);


--
-- Name: v4_credit_entitlements v4_credit_entitlements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT v4_credit_entitlements_pkey PRIMARY KEY (id);


--
-- Name: v4_credit_recovery_events v4_credit_recovery_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_recovery_events
    ADD CONSTRAINT v4_credit_recovery_events_pkey PRIMARY KEY (id);


--
-- Name: v4_customs_valuations v4_customs_valuations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_customs_valuations
    ADD CONSTRAINT v4_customs_valuations_pkey PRIMARY KEY (id);


--
-- Name: v4_data_lineage_edges v4_data_lineage_edges_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_data_lineage_edges
    ADD CONSTRAINT v4_data_lineage_edges_pkey PRIMARY KEY (id);


--
-- Name: v4_data_quality_issues v4_data_quality_issues_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_data_quality_issues
    ADD CONSTRAINT v4_data_quality_issues_pkey PRIMARY KEY (id);


--
-- Name: v4_delivery_events v4_delivery_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_delivery_events
    ADD CONSTRAINT v4_delivery_events_pkey PRIMARY KEY (id);


--
-- Name: v4_document_access_policies v4_document_access_policies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_access_policies
    ADD CONSTRAINT v4_document_access_policies_pkey PRIMARY KEY (id);


--
-- Name: v4_document_processing_issues v4_document_processing_issues_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_processing_issues
    ADD CONSTRAINT v4_document_processing_issues_pkey PRIMARY KEY (id);


--
-- Name: v4_document_relations v4_document_relations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_relations
    ADD CONSTRAINT v4_document_relations_pkey PRIMARY KEY (id);


--
-- Name: v4_document_sections v4_document_sections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_sections
    ADD CONSTRAINT v4_document_sections_pkey PRIMARY KEY (id);


--
-- Name: v4_document_versions v4_document_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_versions
    ADD CONSTRAINT v4_document_versions_pkey PRIMARY KEY (id);


--
-- Name: v4_downtime_events v4_downtime_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_downtime_events
    ADD CONSTRAINT v4_downtime_events_pkey PRIMARY KEY (id);


--
-- Name: v4_evaluation_runs v4_evaluation_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_runs
    ADD CONSTRAINT v4_evaluation_runs_pkey PRIMARY KEY (id);


--
-- Name: v4_evaluation_targets v4_evaluation_targets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_targets
    ADD CONSTRAINT v4_evaluation_targets_pkey PRIMARY KEY (id);


--
-- Name: v4_evidence_assessments v4_evidence_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_assessments
    ADD CONSTRAINT v4_evidence_assessments_pkey PRIMARY KEY (id);


--
-- Name: v4_evidence_conflicts v4_evidence_conflicts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_conflicts
    ADD CONSTRAINT v4_evidence_conflicts_pkey PRIMARY KEY (id);


--
-- Name: v4_evidence_provenance_events v4_evidence_provenance_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_provenance_events
    ADD CONSTRAINT v4_evidence_provenance_events_pkey PRIMARY KEY (id);


--
-- Name: v4_evidence_requirements v4_evidence_requirements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_requirements
    ADD CONSTRAINT v4_evidence_requirements_pkey PRIMARY KEY (id);


--
-- Name: v4_evidence_versions v4_evidence_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_versions
    ADD CONSTRAINT v4_evidence_versions_pkey PRIMARY KEY (id);


--
-- Name: v4_financial_adjustments v4_financial_adjustments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_financial_adjustments
    ADD CONSTRAINT v4_financial_adjustments_pkey PRIMARY KEY (id);


--
-- Name: v4_finding_evidence_links v4_finding_evidence_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_finding_evidence_links
    ADD CONSTRAINT v4_finding_evidence_links_pkey PRIMARY KEY (id);


--
-- Name: v4_findings v4_findings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT v4_findings_pkey PRIMARY KEY (id);


--
-- Name: v4_functional_locations v4_functional_locations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_functional_locations
    ADD CONSTRAINT v4_functional_locations_pkey PRIMARY KEY (id);


--
-- Name: v4_fx_calculations v4_fx_calculations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_calculations
    ADD CONSTRAINT v4_fx_calculations_pkey PRIMARY KEY (id);


--
-- Name: v4_fx_rate_sets v4_fx_rate_sets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_rate_sets
    ADD CONSTRAINT v4_fx_rate_sets_pkey PRIMARY KEY (id);


--
-- Name: v4_geographies v4_geographies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_geographies
    ADD CONSTRAINT v4_geographies_pkey PRIMARY KEY (id);


--
-- Name: v4_goods_catalog_items v4_goods_catalog_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_goods_catalog_items
    ADD CONSTRAINT v4_goods_catalog_items_pkey PRIMARY KEY (id);


--
-- Name: v4_group_memberships v4_group_memberships_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_group_memberships
    ADD CONSTRAINT v4_group_memberships_pkey PRIMARY KEY (id);


--
-- Name: v4_identity_merge_candidates v4_identity_merge_candidates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_identity_merge_candidates
    ADD CONSTRAINT v4_identity_merge_candidates_pkey PRIMARY KEY (id);


--
-- Name: v4_identity_merge_events v4_identity_merge_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_identity_merge_events
    ADD CONSTRAINT v4_identity_merge_events_pkey PRIMARY KEY (id);


--
-- Name: v4_impact_assessments v4_impact_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_impact_assessments
    ADD CONSTRAINT v4_impact_assessments_pkey PRIMARY KEY (id);


--
-- Name: v4_indexation_rules v4_indexation_rules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_indexation_rules
    ADD CONSTRAINT v4_indexation_rules_pkey PRIMARY KEY (id);


--
-- Name: v4_inspection_measurements v4_inspection_measurements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_inspection_measurements
    ADD CONSTRAINT v4_inspection_measurements_pkey PRIMARY KEY (id);


--
-- Name: v4_inspection_plans v4_inspection_plans_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_inspection_plans
    ADD CONSTRAINT v4_inspection_plans_pkey PRIMARY KEY (id);


--
-- Name: v4_invoice_holds v4_invoice_holds_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_invoice_holds
    ADD CONSTRAINT v4_invoice_holds_pkey PRIMARY KEY (id);


--
-- Name: v4_invoice_tax_lines v4_invoice_tax_lines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_invoice_tax_lines
    ADD CONSTRAINT v4_invoice_tax_lines_pkey PRIMARY KEY (id);


--
-- Name: v4_kpi_definitions v4_kpi_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_kpi_definitions
    ADD CONSTRAINT v4_kpi_definitions_pkey PRIMARY KEY (id);


--
-- Name: v4_legal_holds v4_legal_holds_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_legal_holds
    ADD CONSTRAINT v4_legal_holds_pkey PRIMARY KEY (id);


--
-- Name: v4_maintenance_acceptances v4_maintenance_acceptances_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_acceptances
    ADD CONSTRAINT v4_maintenance_acceptances_pkey PRIMARY KEY (id);


--
-- Name: v4_maintenance_assets v4_maintenance_assets_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_assets
    ADD CONSTRAINT v4_maintenance_assets_pkey PRIMARY KEY (id);


--
-- Name: v4_maintenance_plan_tasks v4_maintenance_plan_tasks_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_plan_tasks
    ADD CONSTRAINT v4_maintenance_plan_tasks_pkey PRIMARY KEY (id);


--
-- Name: v4_metric_snapshots v4_metric_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_metric_snapshots
    ADD CONSTRAINT v4_metric_snapshots_pkey PRIMARY KEY (id);


--
-- Name: v4_monitoring_alerts v4_monitoring_alerts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_alerts
    ADD CONSTRAINT v4_monitoring_alerts_pkey PRIMARY KEY (id);


--
-- Name: v4_monitoring_events v4_monitoring_events_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_events
    ADD CONSTRAINT v4_monitoring_events_pkey PRIMARY KEY (id);


--
-- Name: v4_monitoring_rules v4_monitoring_rules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_rules
    ADD CONSTRAINT v4_monitoring_rules_pkey PRIMARY KEY (id);


--
-- Name: v4_monitoring_subscriptions v4_monitoring_subscriptions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_subscriptions
    ADD CONSTRAINT v4_monitoring_subscriptions_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_applicability_instances v4_obligation_applicability_instances_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_applicability_instances
    ADD CONSTRAINT v4_obligation_applicability_instances_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_deadline_instances v4_obligation_deadline_instances_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_deadline_instances
    ADD CONSTRAINT v4_obligation_deadline_instances_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_deadlines v4_obligation_deadlines_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_deadlines
    ADD CONSTRAINT v4_obligation_deadlines_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_dependencies v4_obligation_dependencies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_dependencies
    ADD CONSTRAINT v4_obligation_dependencies_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_evidence_requirements v4_obligation_evidence_requirements_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_evidence_requirements
    ADD CONSTRAINT v4_obligation_evidence_requirements_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_scopes v4_obligation_scopes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_scopes
    ADD CONSTRAINT v4_obligation_scopes_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_source_links v4_obligation_source_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_source_links
    ADD CONSTRAINT v4_obligation_source_links_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_triggers v4_obligation_triggers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_triggers
    ADD CONSTRAINT v4_obligation_triggers_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_types v4_obligation_types_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_types
    ADD CONSTRAINT v4_obligation_types_pkey PRIMARY KEY (id);


--
-- Name: v4_obligation_versions v4_obligation_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT v4_obligation_versions_pkey PRIMARY KEY (id);


--
-- Name: v4_organisation_site_assignments v4_organisation_site_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_organisation_site_assignments
    ADD CONSTRAINT v4_organisation_site_assignments_pkey PRIMARY KEY (id);


--
-- Name: v4_origin_determinations v4_origin_determinations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_origin_determinations
    ADD CONSTRAINT v4_origin_determinations_pkey PRIMARY KEY (id);


--
-- Name: v4_part_supplier_qualifications v4_part_supplier_qualifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_part_supplier_qualifications
    ADD CONSTRAINT v4_part_supplier_qualifications_pkey PRIMARY KEY (id);


--
-- Name: v4_platform_groups v4_platform_groups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_groups
    ADD CONSTRAINT v4_platform_groups_pkey PRIMARY KEY (id);


--
-- Name: v4_platform_permissions v4_platform_permissions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_permissions
    ADD CONSTRAINT v4_platform_permissions_pkey PRIMARY KEY (id);


--
-- Name: v4_platform_roles v4_platform_roles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_roles
    ADD CONSTRAINT v4_platform_roles_pkey PRIMARY KEY (id);


--
-- Name: v4_pm_plans v4_pm_plans_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_pm_plans
    ADD CONSTRAINT v4_pm_plans_pkey PRIMARY KEY (id);


--
-- Name: v4_procurement_categories v4_procurement_categories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_procurement_categories
    ADD CONSTRAINT v4_procurement_categories_pkey PRIMARY KEY (id);


--
-- Name: v4_product_programs v4_product_programs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_product_programs
    ADD CONSTRAINT v4_product_programs_pkey PRIMARY KEY (id);


--
-- Name: v4_purchase_order_change_orders v4_purchase_order_change_orders_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_order_change_orders
    ADD CONSTRAINT v4_purchase_order_change_orders_pkey PRIMARY KEY (id);


--
-- Name: v4_purchase_order_schedules v4_purchase_order_schedules_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_order_schedules
    ADD CONSTRAINT v4_purchase_order_schedules_pkey PRIMARY KEY (id);


--
-- Name: v4_purchase_requisitions v4_purchase_requisitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_requisitions
    ADD CONSTRAINT v4_purchase_requisitions_pkey PRIMARY KEY (id);


--
-- Name: v4_quality_certificates v4_quality_certificates_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_quality_certificates
    ADD CONSTRAINT v4_quality_certificates_pkey PRIMARY KEY (id);


--
-- Name: v4_quality_profiles v4_quality_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_quality_profiles
    ADD CONSTRAINT v4_quality_profiles_pkey PRIMARY KEY (id);


--
-- Name: v4_rebate_programs v4_rebate_programs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_rebate_programs
    ADD CONSTRAINT v4_rebate_programs_pkey PRIMARY KEY (id);


--
-- Name: v4_ref_countries v4_ref_countries_alpha3_code_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_ref_countries
    ADD CONSTRAINT v4_ref_countries_alpha3_code_key UNIQUE (alpha3_code);


--
-- Name: v4_ref_countries v4_ref_countries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_ref_countries
    ADD CONSTRAINT v4_ref_countries_pkey PRIMARY KEY (code);


--
-- Name: v4_ref_currencies v4_ref_currencies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_ref_currencies
    ADD CONSTRAINT v4_ref_currencies_pkey PRIMARY KEY (code);


--
-- Name: v4_ref_incoterms v4_ref_incoterms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_ref_incoterms
    ADD CONSTRAINT v4_ref_incoterms_pkey PRIMARY KEY (code);


--
-- Name: v4_ref_languages v4_ref_languages_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_ref_languages
    ADD CONSTRAINT v4_ref_languages_pkey PRIMARY KEY (code);


--
-- Name: v4_ref_units_of_measure v4_ref_units_of_measure_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_ref_units_of_measure
    ADD CONSTRAINT v4_ref_units_of_measure_pkey PRIMARY KEY (code);


--
-- Name: v4_renewal_notice_calendars v4_renewal_notice_calendars_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_renewal_notice_calendars
    ADD CONSTRAINT v4_renewal_notice_calendars_pkey PRIMARY KEY (id);


--
-- Name: v4_replacement_commercial_links v4_replacement_commercial_links_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_commercial_links
    ADD CONSTRAINT v4_replacement_commercial_links_pkey PRIMARY KEY (id);


--
-- Name: v4_replacement_receipts v4_replacement_receipts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_receipts
    ADD CONSTRAINT v4_replacement_receipts_pkey PRIMARY KEY (id);


--
-- Name: v4_replacement_requests v4_replacement_requests_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_requests
    ADD CONSTRAINT v4_replacement_requests_pkey PRIMARY KEY (id);


--
-- Name: v4_report_definitions v4_report_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_report_definitions
    ADD CONSTRAINT v4_report_definitions_pkey PRIMARY KEY (id);


--
-- Name: v4_report_runs v4_report_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_report_runs
    ADD CONSTRAINT v4_report_runs_pkey PRIMARY KEY (id);


--
-- Name: v4_retention_policies v4_retention_policies_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_retention_policies
    ADD CONSTRAINT v4_retention_policies_pkey PRIMARY KEY (id);


--
-- Name: v4_returns_and_rejections v4_returns_and_rejections_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_returns_and_rejections
    ADD CONSTRAINT v4_returns_and_rejections_pkey PRIMARY KEY (id);


--
-- Name: v4_risk_assessments v4_risk_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_assessments
    ADD CONSTRAINT v4_risk_assessments_pkey PRIMARY KEY (id);


--
-- Name: v4_risk_exposure_snapshots v4_risk_exposure_snapshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_exposure_snapshots
    ADD CONSTRAINT v4_risk_exposure_snapshots_pkey PRIMARY KEY (id);


--
-- Name: v4_risk_indicators v4_risk_indicators_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_indicators
    ADD CONSTRAINT v4_risk_indicators_pkey PRIMARY KEY (id);


--
-- Name: v4_role_bindings v4_role_bindings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_role_bindings
    ADD CONSTRAINT v4_role_bindings_pkey PRIMARY KEY (id);


--
-- Name: v4_rule_versions v4_rule_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_rule_versions
    ADD CONSTRAINT v4_rule_versions_pkey PRIMARY KEY (id);


--
-- Name: v4_sanctions_screenings v4_sanctions_screenings_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_sanctions_screenings
    ADD CONSTRAINT v4_sanctions_screenings_pkey PRIMARY KEY (id);


--
-- Name: v4_scenario_definitions v4_scenario_definitions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_scenario_definitions
    ADD CONSTRAINT v4_scenario_definitions_pkey PRIMARY KEY (id);


--
-- Name: v4_scenario_runs v4_scenario_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_scenario_runs
    ADD CONSTRAINT v4_scenario_runs_pkey PRIMARY KEY (id);


--
-- Name: v4_screening_reviews v4_screening_reviews_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_reviews
    ADD CONSTRAINT v4_screening_reviews_pkey PRIMARY KEY (id);


--
-- Name: v4_screening_runs v4_screening_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_runs
    ADD CONSTRAINT v4_screening_runs_pkey PRIMARY KEY (id);


--
-- Name: v4_screening_sources v4_screening_sources_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_sources
    ADD CONSTRAINT v4_screening_sources_pkey PRIMARY KEY (id);


--
-- Name: v4_screening_subjects v4_screening_subjects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_subjects
    ADD CONSTRAINT v4_screening_subjects_pkey PRIMARY KEY (id);


--
-- Name: v4_service_accounts v4_service_accounts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_accounts
    ADD CONSTRAINT v4_service_accounts_pkey PRIMARY KEY (id);


--
-- Name: v4_service_catalog_items v4_service_catalog_items_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_catalog_items
    ADD CONSTRAINT v4_service_catalog_items_pkey PRIMARY KEY (id);


--
-- Name: v4_site_addresses v4_site_addresses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_addresses
    ADD CONSTRAINT v4_site_addresses_pkey PRIMARY KEY (id);


--
-- Name: v4_site_calendars v4_site_calendars_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_calendars
    ADD CONSTRAINT v4_site_calendars_pkey PRIMARY KEY (id);


--
-- Name: v4_site_holidays v4_site_holidays_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_holidays
    ADD CONSTRAINT v4_site_holidays_pkey PRIMARY KEY (id);


--
-- Name: v4_site_relationships v4_site_relationships_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_relationships
    ADD CONSTRAINT v4_site_relationships_pkey PRIMARY KEY (id);


--
-- Name: v4_source_objects v4_source_objects_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_source_objects
    ADD CONSTRAINT v4_source_objects_pkey PRIMARY KEY (id);


--
-- Name: v4_source_record_versions v4_source_record_versions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_source_record_versions
    ADD CONSTRAINT v4_source_record_versions_pkey PRIMARY KEY (id);


--
-- Name: v4_spend_facts v4_spend_facts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_spend_facts
    ADD CONSTRAINT v4_spend_facts_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_addresses v4_supplier_addresses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_addresses
    ADD CONSTRAINT v4_supplier_addresses_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_buyer_relationships v4_supplier_buyer_relationships_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_buyer_relationships
    ADD CONSTRAINT v4_supplier_buyer_relationships_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_capabilities v4_supplier_capabilities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_capabilities
    ADD CONSTRAINT v4_supplier_capabilities_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_categories v4_supplier_categories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_categories
    ADD CONSTRAINT v4_supplier_categories_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_category_assignments v4_supplier_category_assignments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_category_assignments
    ADD CONSTRAINT v4_supplier_category_assignments_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_certifications v4_supplier_certifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_certifications
    ADD CONSTRAINT v4_supplier_certifications_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_contacts v4_supplier_contacts_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_contacts
    ADD CONSTRAINT v4_supplier_contacts_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_financial_profiles v4_supplier_financial_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_financial_profiles
    ADD CONSTRAINT v4_supplier_financial_profiles_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_groups v4_supplier_groups_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_groups
    ADD CONSTRAINT v4_supplier_groups_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_identifiers v4_supplier_identifiers_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_identifiers
    ADD CONSTRAINT v4_supplier_identifiers_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_legal_entities v4_supplier_legal_entities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT v4_supplier_legal_entities_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_relationships v4_supplier_relationships_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_relationships
    ADD CONSTRAINT v4_supplier_relationships_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_responses v4_supplier_responses_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_responses
    ADD CONSTRAINT v4_supplier_responses_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_risk_profiles v4_supplier_risk_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_risk_profiles
    ADD CONSTRAINT v4_supplier_risk_profiles_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_scorecards v4_supplier_scorecards_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_scorecards
    ADD CONSTRAINT v4_supplier_scorecards_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_site_approvals v4_supplier_site_approvals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_site_approvals
    ADD CONSTRAINT v4_supplier_site_approvals_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_sites v4_supplier_sites_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_sites
    ADD CONSTRAINT v4_supplier_sites_pkey PRIMARY KEY (id);


--
-- Name: v4_supplier_status_history v4_supplier_status_history_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_status_history
    ADD CONSTRAINT v4_supplier_status_history_pkey PRIMARY KEY (id);


--
-- Name: v4_tariff_measures v4_tariff_measures_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tariff_measures
    ADD CONSTRAINT v4_tariff_measures_pkey PRIMARY KEY (id);


--
-- Name: v4_tenant_regions v4_tenant_regions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenant_regions
    ADD CONSTRAINT v4_tenant_regions_pkey PRIMARY KEY (id);


--
-- Name: v4_tenants v4_tenants_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenants
    ADD CONSTRAINT v4_tenants_pkey PRIMARY KEY (id);


--
-- Name: v4_tolerance_profiles v4_tolerance_profiles_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tolerance_profiles
    ADD CONSTRAINT v4_tolerance_profiles_pkey PRIMARY KEY (id);


--
-- Name: v4_trade_assessments v4_trade_assessments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_assessments
    ADD CONSTRAINT v4_trade_assessments_pkey PRIMARY KEY (id);


--
-- Name: v4_trade_classifications v4_trade_classifications_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_classifications
    ADD CONSTRAINT v4_trade_classifications_pkey PRIMARY KEY (id);


--
-- Name: v4_trade_cost_components v4_trade_cost_components_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_cost_components
    ADD CONSTRAINT v4_trade_cost_components_pkey PRIMARY KEY (id);


--
-- Name: v4_trade_entries v4_trade_entries_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_entries
    ADD CONSTRAINT v4_trade_entries_pkey PRIMARY KEY (id);


--
-- Name: v4_trade_rule_sources v4_trade_rule_sources_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_rule_sources
    ADD CONSTRAINT v4_trade_rule_sources_pkey PRIMARY KEY (id);


--
-- Name: v4_units_of_measure v4_units_of_measure_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_units_of_measure
    ADD CONSTRAINT v4_units_of_measure_pkey PRIMARY KEY (id);


--
-- Name: v4_uom_conversions v4_uom_conversions_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_uom_conversions
    ADD CONSTRAINT v4_uom_conversions_pkey PRIMARY KEY (id);


--
-- Name: v4_warranty_claims v4_warranty_claims_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_claims
    ADD CONSTRAINT v4_warranty_claims_pkey PRIMARY KEY (id);


--
-- Name: v4_warranty_terms v4_warranty_terms_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_terms
    ADD CONSTRAINT v4_warranty_terms_pkey PRIMARY KEY (id);


--
-- Name: v4_work_order_operations v4_work_order_operations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_operations
    ADD CONSTRAINT v4_work_order_operations_pkey PRIMARY KEY (id);


--
-- Name: v4_work_order_task_results v4_work_order_task_results_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_task_results
    ADD CONSTRAINT v4_work_order_task_results_pkey PRIMARY KEY (id);


--
-- Name: ix_approval_workflows_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_approval_workflows_case_id ON public.approval_workflows USING btree (case_id);


--
-- Name: ix_approval_workflows_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_approval_workflows_organization_id ON public.approval_workflows USING btree (organization_id);


--
-- Name: ix_assurance_cases_contract_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_cases_contract_id ON public.assurance_cases USING btree (contract_id);


--
-- Name: ix_assurance_cases_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_cases_organization_id ON public.assurance_cases USING btree (organization_id);


--
-- Name: ix_assurance_cases_supplier_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_cases_supplier_id ON public.assurance_cases USING btree (supplier_id);


--
-- Name: ix_assurance_checks_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_checks_organization_id ON public.assurance_checks USING btree (organization_id);


--
-- Name: ix_assurance_checks_run_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_checks_run_id ON public.assurance_checks USING btree (run_id);


--
-- Name: ix_assurance_runs_contract_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_contract_id ON public.assurance_runs USING btree (contract_id);


--
-- Name: ix_assurance_runs_org_ctr_ver; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_org_ctr_ver ON public.assurance_runs USING btree (organization_id, contract_version_id);


--
-- Name: ix_assurance_runs_org_fingerprint; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_org_fingerprint ON public.assurance_runs USING btree (organization_id, evidence_fingerprint);


--
-- Name: ix_assurance_runs_org_invoice; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_org_invoice ON public.assurance_runs USING btree (organization_id, invoice_id);


--
-- Name: ix_assurance_runs_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_org_po ON public.assurance_runs USING btree (organization_id, purchase_order_id);


--
-- Name: ix_assurance_runs_org_ses; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_org_ses ON public.assurance_runs USING btree (organization_id, service_entry_sheet_id);


--
-- Name: ix_assurance_runs_org_wo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_org_wo ON public.assurance_runs USING btree (organization_id, work_order_id);


--
-- Name: ix_assurance_runs_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_organization_id ON public.assurance_runs USING btree (organization_id);


--
-- Name: ix_assurance_runs_supplier_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_assurance_runs_supplier_id ON public.assurance_runs USING btree (supplier_id);


--
-- Name: ix_audit_logs_org_created; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_org_created ON public.audit_logs USING btree (organization_id, created_at);


--
-- Name: ix_audit_logs_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_audit_logs_organization_id ON public.audit_logs USING btree (organization_id);


--
-- Name: ix_contract_amendments_org_ctr_state; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contract_amendments_org_ctr_state ON public.contract_amendments USING btree (organization_id, contract_id, amendment_state);


--
-- Name: ix_contract_amendments_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contract_amendments_organization_id ON public.contract_amendments USING btree (organization_id);


--
-- Name: ix_contract_clauses_org_ctr; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contract_clauses_org_ctr ON public.contract_clauses USING btree (organization_id, contract_id);


--
-- Name: ix_contract_versions_contract_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contract_versions_contract_id ON public.contract_versions USING btree (contract_id);


--
-- Name: ix_contract_versions_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contract_versions_organization_id ON public.contract_versions USING btree (organization_id);


--
-- Name: ix_contracts_org_parent; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contracts_org_parent ON public.contracts USING btree (organization_id, parent_contract_id) WHERE (parent_contract_id IS NOT NULL);


--
-- Name: ix_contracts_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contracts_organization_id ON public.contracts USING btree (organization_id);


--
-- Name: ix_contracts_supplier_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_contracts_supplier_id ON public.contracts USING btree (supplier_id);


--
-- Name: ix_corr_links_org_anchor_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_corr_links_org_anchor_po ON public.correlation_links USING btree (organization_id, anchor_po_id);


--
-- Name: ix_corr_links_org_anchor_wo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_corr_links_org_anchor_wo ON public.correlation_links USING btree (organization_id, anchor_work_order_id) WHERE (anchor_work_order_id IS NOT NULL);


--
-- Name: ix_corr_links_org_from; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_corr_links_org_from ON public.correlation_links USING btree (organization_id, from_entity_type, from_entity_id);


--
-- Name: ix_corr_links_org_to; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_corr_links_org_to ON public.correlation_links USING btree (organization_id, to_entity_type, to_entity_id);


--
-- Name: ix_correlation_links_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_correlation_links_organization_id ON public.correlation_links USING btree (organization_id);


--
-- Name: ix_cs_corr_audit_org_corr; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cs_corr_audit_org_corr ON public.cross_source_correlation_audit USING btree (organization_id, correlation_id, created_at);


--
-- Name: ix_cs_corr_hist_org_corr; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cs_corr_hist_org_corr ON public.cross_source_correlation_history USING btree (organization_id, correlation_id, sequence_no);


--
-- Name: ix_cs_corr_org_pending; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cs_corr_org_pending ON public.cross_source_correlations USING btree (organization_id, updated_at) WHERE ((state)::text = ANY (ARRAY[('AI_PROPOSED'::character varying)::text, ('PENDING_REVIEW'::character varying)::text, ('AMBIGUOUS'::character varying)::text]));


--
-- Name: ix_cs_corr_org_src; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cs_corr_org_src ON public.cross_source_correlations USING btree (organization_id, source_entity_type, source_canonical_id);


--
-- Name: ix_cs_corr_org_state; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cs_corr_org_state ON public.cross_source_correlations USING btree (organization_id, state, updated_at);


--
-- Name: ix_cs_corr_org_tgt; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_cs_corr_org_tgt ON public.cross_source_correlations USING btree (organization_id, target_entity_type, target_canonical_id);


--
-- Name: ix_ctr_auth_res_org_ctr; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ctr_auth_res_org_ctr ON public.contract_authority_resolutions USING btree (organization_id, contract_id, resolved_at);


--
-- Name: ix_ctr_conflicts_org_ctr; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ctr_conflicts_org_ctr ON public.contract_conflicts USING btree (organization_id, contract_id, status);


--
-- Name: ix_doc_ext_facts_org_run; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_ext_facts_org_run ON public.document_extracted_facts USING btree (organization_id, extraction_run_id);


--
-- Name: ix_doc_ext_facts_org_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_ext_facts_org_status ON public.document_extracted_facts USING btree (organization_id, reviewer_status);


--
-- Name: ix_doc_ext_runs_org_doc_ts; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_ext_runs_org_doc_ts ON public.document_extraction_runs USING btree (organization_id, document_id, extracted_at);


--
-- Name: ix_doc_ext_runs_org_review_ts; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_ext_runs_org_review_ts ON public.document_extraction_runs USING btree (organization_id, review_status, extracted_at);


--
-- Name: ix_doc_fact_corr_org_fact; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_fact_corr_org_fact ON public.document_fact_corrections USING btree (organization_id, fact_id, submitted_at);


--
-- Name: ix_doc_fact_corr_org_run; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_fact_corr_org_run ON public.document_fact_corrections USING btree (organization_id, extraction_run_id, submitted_at);


--
-- Name: ix_doc_obl_cand_org_run; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_obl_cand_org_run ON public.document_obligation_candidates USING btree (organization_id, extraction_run_id);


--
-- Name: ix_doc_rev_dec_org_target; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_doc_rev_dec_org_target ON public.document_review_decisions USING btree (organization_id, target_type, target_id, decided_at);


--
-- Name: ix_document_extracted_facts_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_extracted_facts_organization_id ON public.document_extracted_facts USING btree (organization_id);


--
-- Name: ix_document_extraction_runs_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_extraction_runs_organization_id ON public.document_extraction_runs USING btree (organization_id);


--
-- Name: ix_document_fact_corrections_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_fact_corrections_organization_id ON public.document_fact_corrections USING btree (organization_id);


--
-- Name: ix_document_obligation_candidates_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_obligation_candidates_organization_id ON public.document_obligation_candidates USING btree (organization_id);


--
-- Name: ix_document_review_decisions_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_document_review_decisions_organization_id ON public.document_review_decisions USING btree (organization_id);


--
-- Name: ix_documents_contract_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_contract_id ON public.documents USING btree (contract_id);


--
-- Name: ix_documents_org_grn; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_org_grn ON public.documents USING btree (organization_id, goods_receipt_id) WHERE (goods_receipt_id IS NOT NULL);


--
-- Name: ix_documents_org_invoice; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_org_invoice ON public.documents USING btree (organization_id, invoice_id) WHERE (invoice_id IS NOT NULL);


--
-- Name: ix_documents_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_org_po ON public.documents USING btree (organization_id, purchase_order_id) WHERE (purchase_order_id IS NOT NULL);


--
-- Name: ix_documents_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_organization_id ON public.documents USING btree (organization_id);


--
-- Name: ix_documents_supplier_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_documents_supplier_id ON public.documents USING btree (supplier_id);


--
-- Name: ix_email_attachments_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_email_attachments_organization_id ON public.email_attachments USING btree (organization_id);


--
-- Name: ix_email_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_email_org_po ON public.supplier_email_messages USING btree (organization_id, purchase_order_id);


--
-- Name: ix_email_org_thread_sent; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_email_org_thread_sent ON public.supplier_email_messages USING btree (organization_id, source_system_id, external_thread_id, sent_at);


--
-- Name: ix_evidence_items_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_evidence_items_case_id ON public.evidence_items USING btree (case_id);


--
-- Name: ix_evidence_items_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_evidence_items_organization_id ON public.evidence_items USING btree (organization_id);


--
-- Name: ix_ext_mapping_org_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ext_mapping_org_status ON public.external_entity_mappings USING btree (organization_id, mapping_status, verified);


--
-- Name: ix_ext_master_map_org_contract; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ext_master_map_org_contract ON public.external_master_mappings USING btree (organization_id, contract_id) WHERE (contract_id IS NOT NULL);


--
-- Name: ix_ext_master_map_org_plant; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ext_master_map_org_plant ON public.external_master_mappings USING btree (organization_id, plant_id) WHERE (plant_id IS NOT NULL);


--
-- Name: ix_ext_master_map_org_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ext_master_map_org_status ON public.external_master_mappings USING btree (organization_id, entity_type, mapping_status, verified);


--
-- Name: ix_external_entity_mappings_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_external_entity_mappings_organization_id ON public.external_entity_mappings USING btree (organization_id);


--
-- Name: ix_external_entity_mappings_supplier_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_external_entity_mappings_supplier_id ON public.external_entity_mappings USING btree (supplier_id);


--
-- Name: ix_external_master_mappings_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_external_master_mappings_organization_id ON public.external_master_mappings USING btree (organization_id);


--
-- Name: ix_goods_receipt_lines_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_goods_receipt_lines_organization_id ON public.goods_receipt_lines USING btree (organization_id);


--
-- Name: ix_goods_receipts_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_goods_receipts_organization_id ON public.goods_receipts USING btree (organization_id);


--
-- Name: ix_grn_lines_org_po_line; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_grn_lines_org_po_line ON public.goods_receipt_lines USING btree (organization_id, purchase_order_line_id);


--
-- Name: ix_grn_org_po_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_grn_org_po_date ON public.goods_receipts USING btree (organization_id, purchase_order_id, receipt_date);


--
-- Name: ix_idempotency_keys_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_idempotency_keys_organization_id ON public.idempotency_keys USING btree (organization_id);


--
-- Name: ix_ing_attempts_org_job; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ing_attempts_org_job ON public.ingestion_job_attempts USING btree (organization_id, job_id, attempt_number);


--
-- Name: ix_ing_dlq_org_job_state; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ing_dlq_org_job_state ON public.ingestion_dead_letters USING btree (organization_id, job_id, resolution_state);


--
-- Name: ix_ing_idemp_org_src_rec; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ing_idemp_org_src_rec ON public.ingestion_idempotency_receipts USING btree (organization_id, source_system, entity_type, source_record_id);


--
-- Name: ix_ing_jobs_claimable; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ing_jobs_claimable ON public.ingestion_jobs USING btree (state, lease_expires_at, next_retry_at, created_at) WHERE ((state)::text = ANY (ARRAY[('QUEUED'::character varying)::text, ('RETRY_PENDING'::character varying)::text, ('RUNNING'::character varying)::text, ('RETRIEVING'::character varying)::text, ('VALIDATING'::character varying)::text, ('NORMALIZING'::character varying)::text, ('PERSISTING'::character varying)::text]));


--
-- Name: ix_ing_jobs_org_state; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ing_jobs_org_state ON public.ingestion_jobs USING btree (organization_id, state, created_at);


--
-- Name: ix_ingestion_batches_org_src_started; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ingestion_batches_org_src_started ON public.ingestion_batches USING btree (organization_id, source_system_id, started_at);


--
-- Name: ix_ingestion_batches_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ingestion_batches_organization_id ON public.ingestion_batches USING btree (organization_id);


--
-- Name: ix_ingestion_events_org_src_rec; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ingestion_events_org_src_rec ON public.ingestion_events USING btree (organization_id, source_system_id, source_entity_type, external_record_id);


--
-- Name: ix_ingestion_events_org_status_retry; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ingestion_events_org_status_retry ON public.ingestion_events USING btree (organization_id, processing_status, next_retry_at);


--
-- Name: ix_ingestion_events_org_trace; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ingestion_events_org_trace ON public.ingestion_events USING btree (organization_id, trace_id);


--
-- Name: ix_ingestion_events_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ingestion_events_organization_id ON public.ingestion_events USING btree (organization_id);


--
-- Name: ix_invoice_lines_org_grn_line; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoice_lines_org_grn_line ON public.supplier_invoice_lines USING btree (organization_id, goods_receipt_line_id);


--
-- Name: ix_invoice_lines_org_po_line; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoice_lines_org_po_line ON public.supplier_invoice_lines USING btree (organization_id, purchase_order_line_id);


--
-- Name: ix_invoices_org_dup_fp; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoices_org_dup_fp ON public.supplier_invoices USING btree (organization_id, duplicate_fingerprint);


--
-- Name: ix_invoices_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoices_org_po ON public.supplier_invoices USING btree (organization_id, purchase_order_id);


--
-- Name: ix_invoices_org_related; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoices_org_related ON public.supplier_invoices USING btree (organization_id, related_invoice_id) WHERE (related_invoice_id IS NOT NULL);


--
-- Name: ix_invoices_org_ses; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoices_org_ses ON public.supplier_invoices USING btree (organization_id, service_entry_sheet_id) WHERE (service_entry_sheet_id IS NOT NULL);


--
-- Name: ix_invoices_org_supplier_num; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoices_org_supplier_num ON public.supplier_invoices USING btree (organization_id, supplier_id, invoice_number);


--
-- Name: ix_invoices_org_wo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_invoices_org_wo ON public.supplier_invoices USING btree (organization_id, work_order_id) WHERE (work_order_id IS NOT NULL);


--
-- Name: ix_legal_entities_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_legal_entities_organization_id ON public.legal_entities USING btree (organization_id);


--
-- Name: ix_login_attempts_email_ip_time; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_login_attempts_email_ip_time ON public.login_attempts USING btree (email, client_ip, attempted_at);


--
-- Name: ix_ncrs_org_inspection; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ncrs_org_inspection ON public.non_conformance_reports USING btree (organization_id, quality_inspection_id);


--
-- Name: ix_ncrs_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_ncrs_org_po ON public.non_conformance_reports USING btree (organization_id, purchase_order_id);


--
-- Name: ix_non_conformance_reports_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_non_conformance_reports_organization_id ON public.non_conformance_reports USING btree (organization_id);


--
-- Name: ix_obl_transitions_org_obl; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_obl_transitions_org_obl ON public.obligation_state_transitions USING btree (organization_id, obligation_id, created_at);


--
-- Name: ix_obligations_contract_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_obligations_contract_id ON public.obligations USING btree (contract_id);


--
-- Name: ix_obligations_org_contract_state; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_obligations_org_contract_state ON public.obligations USING btree (organization_id, contract_id, lifecycle_state);


--
-- Name: ix_obligations_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_obligations_organization_id ON public.obligations USING btree (organization_id);


--
-- Name: ix_organization_settings_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_organization_settings_organization_id ON public.organization_settings USING btree (organization_id);


--
-- Name: ix_payment_references_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_payment_references_organization_id ON public.payment_references USING btree (organization_id);


--
-- Name: ix_payment_refs_org_invoice; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_payment_refs_org_invoice ON public.payment_references USING btree (organization_id, invoice_id);


--
-- Name: ix_plants_legal_entity_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_plants_legal_entity_id ON public.plants USING btree (legal_entity_id);


--
-- Name: ix_plants_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_plants_organization_id ON public.plants USING btree (organization_id);


--
-- Name: ix_po_lines_org_sku; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_po_lines_org_sku ON public.purchase_order_lines USING btree (organization_id, material_sku);


--
-- Name: ix_po_org_contract; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_po_org_contract ON public.purchase_orders USING btree (organization_id, contract_id);


--
-- Name: ix_po_org_supplier_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_po_org_supplier_date ON public.purchase_orders USING btree (organization_id, supplier_id, order_date);


--
-- Name: ix_purchase_order_lines_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_purchase_order_lines_organization_id ON public.purchase_order_lines USING btree (organization_id);


--
-- Name: ix_purchase_orders_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_purchase_orders_organization_id ON public.purchase_orders USING btree (organization_id);


--
-- Name: ix_qms_insp_org_grn_latest; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_qms_insp_org_grn_latest ON public.quality_inspections USING btree (organization_id, goods_receipt_id, is_latest, inspection_date);


--
-- Name: ix_quality_inspections_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_quality_inspections_organization_id ON public.quality_inspections USING btree (organization_id);


--
-- Name: ix_quarantined_org_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_quarantined_org_status ON public.quarantined_records USING btree (organization_id, resolution_status, created_at);


--
-- Name: ix_quarantined_records_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_quarantined_records_organization_id ON public.quarantined_records USING btree (organization_id);


--
-- Name: ix_recovery_claims_case_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recovery_claims_case_id ON public.recovery_claims USING btree (case_id);


--
-- Name: ix_recovery_claims_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_recovery_claims_organization_id ON public.recovery_claims USING btree (organization_id);


--
-- Name: ix_revoked_tokens_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_revoked_tokens_organization_id ON public.revoked_tokens USING btree (organization_id);


--
-- Name: ix_revoked_tokens_user_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_revoked_tokens_user_id ON public.revoked_tokens USING btree (user_id);


--
-- Name: ix_service_entry_lines_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_entry_lines_organization_id ON public.service_entry_lines USING btree (organization_id);


--
-- Name: ix_service_entry_sheets_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_entry_sheets_organization_id ON public.service_entry_sheets USING btree (organization_id);


--
-- Name: ix_service_incidents_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_incidents_organization_id ON public.service_incidents USING btree (organization_id);


--
-- Name: ix_service_milestones_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_milestones_organization_id ON public.service_milestones USING btree (organization_id);


--
-- Name: ix_service_rate_cards_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_rate_cards_organization_id ON public.service_rate_cards USING btree (organization_id);


--
-- Name: ix_service_sla_definitions_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_sla_definitions_organization_id ON public.service_sla_definitions USING btree (organization_id);


--
-- Name: ix_service_sla_measurements_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_sla_measurements_organization_id ON public.service_sla_measurements USING btree (organization_id);


--
-- Name: ix_service_timesheets_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_timesheets_organization_id ON public.service_timesheets USING btree (organization_id);


--
-- Name: ix_service_work_orders_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_service_work_orders_organization_id ON public.service_work_orders USING btree (organization_id);


--
-- Name: ix_source_sync_checkpoints_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_source_sync_checkpoints_organization_id ON public.source_sync_checkpoints USING btree (organization_id);


--
-- Name: ix_source_systems_org_domain; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_source_systems_org_domain ON public.source_systems USING btree (organization_id, domain_type);


--
-- Name: ix_source_systems_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_source_systems_organization_id ON public.source_systems USING btree (organization_id);


--
-- Name: ix_src_ret_audit_org_job; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_src_ret_audit_org_job ON public.source_retrieval_audit USING btree (organization_id, job_id, created_at);


--
-- Name: ix_supplier_email_messages_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_supplier_email_messages_organization_id ON public.supplier_email_messages USING btree (organization_id);


--
-- Name: ix_supplier_invoice_lines_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_supplier_invoice_lines_organization_id ON public.supplier_invoice_lines USING btree (organization_id);


--
-- Name: ix_supplier_invoices_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_supplier_invoices_organization_id ON public.supplier_invoices USING btree (organization_id);


--
-- Name: ix_suppliers_org_duns_number; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_suppliers_org_duns_number ON public.suppliers USING btree (organization_id, duns_number) WHERE (duns_number IS NOT NULL);


--
-- Name: ix_suppliers_org_legal_entity; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_suppliers_org_legal_entity ON public.suppliers USING btree (organization_id, legal_entity_id) WHERE (legal_entity_id IS NOT NULL);


--
-- Name: ix_suppliers_org_normalized_name; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_suppliers_org_normalized_name ON public.suppliers USING btree (organization_id, normalized_name);


--
-- Name: ix_suppliers_org_tax_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_suppliers_org_tax_id ON public.suppliers USING btree (organization_id, tax_id) WHERE (tax_id IS NOT NULL);


--
-- Name: ix_suppliers_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_suppliers_organization_id ON public.suppliers USING btree (organization_id);


--
-- Name: ix_svc_inc_org_asset; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_inc_org_asset ON public.service_incidents USING btree (organization_id, asset_tag, opened_at);


--
-- Name: ix_svc_inc_org_contract_opened; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_inc_org_contract_opened ON public.service_incidents USING btree (organization_id, contract_id, opened_at);


--
-- Name: ix_svc_inc_org_wo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_inc_org_wo ON public.service_incidents USING btree (organization_id, work_order_id);


--
-- Name: ix_svc_ms_org_contract_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ms_org_contract_status ON public.service_milestones USING btree (organization_id, contract_id, milestone_status);


--
-- Name: ix_svc_rc_org_contract_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_rc_org_contract_code ON public.service_rate_cards USING btree (organization_id, contract_id, service_code, effective_from);


--
-- Name: ix_svc_ses_lines_org_milestone; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ses_lines_org_milestone ON public.service_entry_lines USING btree (organization_id, milestone_id);


--
-- Name: ix_svc_ses_lines_org_po_line; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ses_lines_org_po_line ON public.service_entry_lines USING btree (organization_id, purchase_order_line_id);


--
-- Name: ix_svc_ses_org_contract_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ses_org_contract_period ON public.service_entry_sheets USING btree (organization_id, contract_id, service_period_start, service_period_end);


--
-- Name: ix_svc_ses_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ses_org_po ON public.service_entry_sheets USING btree (organization_id, purchase_order_id, is_latest);


--
-- Name: ix_svc_ses_org_wo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ses_org_wo ON public.service_entry_sheets USING btree (organization_id, work_order_id, is_latest);


--
-- Name: ix_svc_sla_defs_org_contract; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_sla_defs_org_contract ON public.service_sla_definitions USING btree (organization_id, contract_id, activation_state);


--
-- Name: ix_svc_sla_meas_org_ctr_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_sla_meas_org_ctr_period ON public.service_sla_measurements USING btree (organization_id, contract_id, sla_definition_id, period_start, period_end, is_latest);


--
-- Name: ix_svc_ts_org_ses; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ts_org_ses ON public.service_timesheets USING btree (organization_id, service_entry_sheet_id);


--
-- Name: ix_svc_ts_org_wo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ts_org_wo ON public.service_timesheets USING btree (organization_id, work_order_id);


--
-- Name: ix_svc_ts_org_worker_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_ts_org_worker_date ON public.service_timesheets USING btree (organization_id, supplier_id, worker_external_id, work_date);


--
-- Name: ix_svc_wo_org_asset; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_wo_org_asset ON public.service_work_orders USING btree (organization_id, asset_tag);


--
-- Name: ix_svc_wo_org_contract; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_wo_org_contract ON public.service_work_orders USING btree (organization_id, contract_id);


--
-- Name: ix_svc_wo_org_po; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_wo_org_po ON public.service_work_orders USING btree (organization_id, purchase_order_id);


--
-- Name: ix_svc_wo_org_supplier_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_svc_wo_org_supplier_status ON public.service_work_orders USING btree (organization_id, supplier_id, work_order_status);


--
-- Name: ix_transactions_contract_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_contract_id ON public.transactions USING btree (contract_id);


--
-- Name: ix_transactions_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_organization_id ON public.transactions USING btree (organization_id);


--
-- Name: ix_transactions_plant_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_plant_id ON public.transactions USING btree (plant_id);


--
-- Name: ix_transactions_supplier_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_transactions_supplier_id ON public.transactions USING btree (supplier_id);


--
-- Name: ix_users_email; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_users_email ON public.users USING btree (email);


--
-- Name: ix_users_organization_id; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_users_organization_id ON public.users USING btree (organization_id);


--
-- Name: ix_v4_amendment_approvals_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_amendment_approvals_org_code ON public.v4_amendment_approvals USING btree (organization_id, record_code);


--
-- Name: ix_v4_beneficial_ownership_links_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_beneficial_ownership_links_org_code ON public.v4_beneficial_ownership_links USING btree (organization_id, record_code);


--
-- Name: ix_v4_case_sla_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_case_sla_events_org_code ON public.v4_case_sla_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_case_sla_policies_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_case_sla_policies_org_code ON public.v4_case_sla_policies USING btree (organization_id, record_code);


--
-- Name: ix_v4_case_tasks_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_case_tasks_org_code ON public.v4_case_tasks USING btree (organization_id, record_code);


--
-- Name: ix_v4_commercial_schedules_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_commercial_schedules_org_code ON public.v4_commercial_schedules USING btree (organization_id, record_code);


--
-- Name: ix_v4_commodities_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_commodities_org_code ON public.v4_commodities USING btree (organization_id, record_code);


--
-- Name: ix_v4_communication_channels_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_communication_channels_org_code ON public.v4_communication_channels USING btree (organization_id, record_code);


--
-- Name: ix_v4_communication_consents_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_communication_consents_org_code ON public.v4_communication_consents USING btree (organization_id, record_code);


--
-- Name: ix_v4_communication_delivery_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_communication_delivery_events_org_code ON public.v4_communication_delivery_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_communication_templates_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_communication_templates_org_code ON public.v4_communication_templates USING btree (organization_id, record_code);


--
-- Name: ix_v4_configuration_approvals_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_configuration_approvals_org_code ON public.v4_configuration_approvals USING btree (organization_id, record_code);


--
-- Name: ix_v4_configuration_sets_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_configuration_sets_org_code ON public.v4_configuration_sets USING btree (organization_id, record_code);


--
-- Name: ix_v4_connector_mappings_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_connector_mappings_org_code ON public.v4_connector_mappings USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_delivery_terms_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_delivery_terms_org_code ON public.v4_contract_delivery_terms USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_events_org_code ON public.v4_contract_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_line_scopes_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_line_scopes_org_code ON public.v4_contract_line_scopes USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_obligation_refs_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_obligation_refs_org_code ON public.v4_contract_obligation_refs USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_payment_terms_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_payment_terms_org_code ON public.v4_contract_payment_terms USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_price_components_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_price_components_org_code ON public.v4_contract_price_components USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_quality_terms_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_quality_terms_org_code ON public.v4_contract_quality_terms USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_relationships_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_relationships_org_code ON public.v4_contract_relationships USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_renewal_options_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_renewal_options_org_code ON public.v4_contract_renewal_options USING btree (organization_id, record_code);


--
-- Name: ix_v4_contract_scopes_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_contract_scopes_org_code ON public.v4_contract_scopes USING btree (organization_id, record_code);


--
-- Name: ix_v4_corrective_action_items_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_corrective_action_items_org_code ON public.v4_corrective_action_items USING btree (organization_id, record_code);


--
-- Name: ix_v4_corrective_action_plans_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_corrective_action_plans_org_code ON public.v4_corrective_action_plans USING btree (organization_id, record_code);


--
-- Name: ix_v4_corrective_actions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_corrective_actions_org_code ON public.v4_corrective_actions USING btree (organization_id, record_code);


--
-- Name: ix_v4_cost_allocations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_cost_allocations_org_code ON public.v4_cost_allocations USING btree (organization_id, record_code);


--
-- Name: ix_v4_cost_centres_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_cost_centres_org_code ON public.v4_cost_centres USING btree (organization_id, record_code);


--
-- Name: ix_v4_credit_debit_note_lines_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_credit_debit_note_lines_org_code ON public.v4_credit_debit_note_lines USING btree (organization_id, record_code);


--
-- Name: ix_v4_credit_recovery_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_credit_recovery_events_org_code ON public.v4_credit_recovery_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_ctr_party_org_ctr; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_ctr_party_org_ctr ON public.v4_contract_parties USING btree (organization_id, contract_id);


--
-- Name: ix_v4_ctr_pt_org_line_dates; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_ctr_pt_org_line_dates ON public.v4_contract_pricing_terms USING btree (organization_id, contract_line_id, valid_from, valid_to);


--
-- Name: ix_v4_customs_valuations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_customs_valuations_org_code ON public.v4_customs_valuations USING btree (organization_id, record_code);


--
-- Name: ix_v4_data_lineage_edges_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_data_lineage_edges_org_code ON public.v4_data_lineage_edges USING btree (organization_id, record_code);


--
-- Name: ix_v4_data_quality_issues_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_data_quality_issues_org_code ON public.v4_data_quality_issues USING btree (organization_id, record_code);


--
-- Name: ix_v4_delivery_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_delivery_events_org_code ON public.v4_delivery_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_document_access_policies_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_document_access_policies_org_code ON public.v4_document_access_policies USING btree (organization_id, record_code);


--
-- Name: ix_v4_document_processing_issues_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_document_processing_issues_org_code ON public.v4_document_processing_issues USING btree (organization_id, record_code);


--
-- Name: ix_v4_document_relations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_document_relations_org_code ON public.v4_document_relations USING btree (organization_id, record_code);


--
-- Name: ix_v4_document_sections_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_document_sections_org_code ON public.v4_document_sections USING btree (organization_id, record_code);


--
-- Name: ix_v4_downtime_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_downtime_events_org_code ON public.v4_downtime_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_evaluation_targets_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_evaluation_targets_org_code ON public.v4_evaluation_targets USING btree (organization_id, record_code);


--
-- Name: ix_v4_evidence_assessments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_evidence_assessments_org_code ON public.v4_evidence_assessments USING btree (organization_id, record_code);


--
-- Name: ix_v4_evidence_conflicts_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_evidence_conflicts_org_code ON public.v4_evidence_conflicts USING btree (organization_id, record_code);


--
-- Name: ix_v4_evidence_provenance_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_evidence_provenance_events_org_code ON public.v4_evidence_provenance_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_evidence_requirements_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_evidence_requirements_org_code ON public.v4_evidence_requirements USING btree (organization_id, record_code);


--
-- Name: ix_v4_evidence_versions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_evidence_versions_org_code ON public.v4_evidence_versions USING btree (organization_id, record_code);


--
-- Name: ix_v4_financial_adjustments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_financial_adjustments_org_code ON public.v4_financial_adjustments USING btree (organization_id, record_code);


--
-- Name: ix_v4_finding_evidence_links_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_finding_evidence_links_org_code ON public.v4_finding_evidence_links USING btree (organization_id, record_code);


--
-- Name: ix_v4_findings_org_scenario_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_findings_org_scenario_status ON public.v4_findings USING btree (organization_id, scenario_code, status);


--
-- Name: ix_v4_functional_locations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_functional_locations_org_code ON public.v4_functional_locations USING btree (organization_id, record_code);


--
-- Name: ix_v4_fx_calculations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_fx_calculations_org_code ON public.v4_fx_calculations USING btree (organization_id, record_code);


--
-- Name: ix_v4_fx_org_pair_date; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_fx_org_pair_date ON public.v4_fx_rate_sets USING btree (organization_id, base_currency_code, quote_currency_code, fixing_date);


--
-- Name: ix_v4_geographies_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_geographies_org_code ON public.v4_geographies USING btree (organization_id, record_code);


--
-- Name: ix_v4_goods_catalog_items_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_goods_catalog_items_org_code ON public.v4_goods_catalog_items USING btree (organization_id, record_code);


--
-- Name: ix_v4_identity_merge_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_identity_merge_events_org_code ON public.v4_identity_merge_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_impact_assessments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_impact_assessments_org_code ON public.v4_impact_assessments USING btree (organization_id, record_code);


--
-- Name: ix_v4_indexation_rules_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_indexation_rules_org_code ON public.v4_indexation_rules USING btree (organization_id, record_code);


--
-- Name: ix_v4_inspection_measurements_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_inspection_measurements_org_code ON public.v4_inspection_measurements USING btree (organization_id, record_code);


--
-- Name: ix_v4_inspection_plans_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_inspection_plans_org_code ON public.v4_inspection_plans USING btree (organization_id, record_code);


--
-- Name: ix_v4_invoice_holds_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_invoice_holds_org_code ON public.v4_invoice_holds USING btree (organization_id, record_code);


--
-- Name: ix_v4_invoice_tax_lines_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_invoice_tax_lines_org_code ON public.v4_invoice_tax_lines USING btree (organization_id, record_code);


--
-- Name: ix_v4_kpi_definitions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_kpi_definitions_org_code ON public.v4_kpi_definitions USING btree (organization_id, record_code);


--
-- Name: ix_v4_legal_holds_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_legal_holds_org_code ON public.v4_legal_holds USING btree (organization_id, record_code);


--
-- Name: ix_v4_maintenance_acceptances_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_maintenance_acceptances_org_code ON public.v4_maintenance_acceptances USING btree (organization_id, record_code);


--
-- Name: ix_v4_maintenance_plan_tasks_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_maintenance_plan_tasks_org_code ON public.v4_maintenance_plan_tasks USING btree (organization_id, record_code);


--
-- Name: ix_v4_merge_cand_org_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_merge_cand_org_status ON public.v4_identity_merge_candidates USING btree (organization_id, status);


--
-- Name: ix_v4_metric_snapshots_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_metric_snapshots_org_code ON public.v4_metric_snapshots USING btree (organization_id, record_code);


--
-- Name: ix_v4_mon_alert_org_status; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_mon_alert_org_status ON public.v4_monitoring_alerts USING btree (organization_id, status);


--
-- Name: ix_v4_monitoring_events_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_monitoring_events_org_code ON public.v4_monitoring_events USING btree (organization_id, record_code);


--
-- Name: ix_v4_monitoring_subscriptions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_monitoring_subscriptions_org_code ON public.v4_monitoring_subscriptions USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_applicability_instances_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_applicability_instances_org_code ON public.v4_obligation_applicability_instances USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_deadline_instances_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_deadline_instances_org_code ON public.v4_obligation_deadline_instances USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_deadlines_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_deadlines_org_code ON public.v4_obligation_deadlines USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_dependencies_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_dependencies_org_code ON public.v4_obligation_dependencies USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_evidence_requirements_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_evidence_requirements_org_code ON public.v4_obligation_evidence_requirements USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_scopes_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_scopes_org_code ON public.v4_obligation_scopes USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_source_links_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_source_links_org_code ON public.v4_obligation_source_links USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_triggers_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_triggers_org_code ON public.v4_obligation_triggers USING btree (organization_id, record_code);


--
-- Name: ix_v4_obligation_types_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_obligation_types_org_code ON public.v4_obligation_types USING btree (organization_id, record_code);


--
-- Name: ix_v4_organisation_site_assignments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_organisation_site_assignments_org_code ON public.v4_organisation_site_assignments USING btree (organization_id, record_code);


--
-- Name: ix_v4_origin_determinations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_origin_determinations_org_code ON public.v4_origin_determinations USING btree (organization_id, record_code);


--
-- Name: ix_v4_part_supplier_qualifications_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_part_supplier_qualifications_org_code ON public.v4_part_supplier_qualifications USING btree (organization_id, record_code);


--
-- Name: ix_v4_procurement_categories_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_procurement_categories_org_code ON public.v4_procurement_categories USING btree (organization_id, record_code);


--
-- Name: ix_v4_product_programs_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_product_programs_org_code ON public.v4_product_programs USING btree (organization_id, record_code);


--
-- Name: ix_v4_purchase_order_change_orders_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_purchase_order_change_orders_org_code ON public.v4_purchase_order_change_orders USING btree (organization_id, record_code);


--
-- Name: ix_v4_purchase_order_schedules_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_purchase_order_schedules_org_code ON public.v4_purchase_order_schedules USING btree (organization_id, record_code);


--
-- Name: ix_v4_purchase_requisitions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_purchase_requisitions_org_code ON public.v4_purchase_requisitions USING btree (organization_id, record_code);


--
-- Name: ix_v4_quality_certificates_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_quality_certificates_org_code ON public.v4_quality_certificates USING btree (organization_id, record_code);


--
-- Name: ix_v4_quality_profiles_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_quality_profiles_org_code ON public.v4_quality_profiles USING btree (organization_id, record_code);


--
-- Name: ix_v4_rebate_programs_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_rebate_programs_org_code ON public.v4_rebate_programs USING btree (organization_id, record_code);


--
-- Name: ix_v4_renewal_notice_calendars_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_renewal_notice_calendars_org_code ON public.v4_renewal_notice_calendars USING btree (organization_id, record_code);


--
-- Name: ix_v4_replacement_commercial_links_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_replacement_commercial_links_org_code ON public.v4_replacement_commercial_links USING btree (organization_id, record_code);


--
-- Name: ix_v4_replacement_receipts_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_replacement_receipts_org_code ON public.v4_replacement_receipts USING btree (organization_id, record_code);


--
-- Name: ix_v4_replacement_requests_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_replacement_requests_org_code ON public.v4_replacement_requests USING btree (organization_id, record_code);


--
-- Name: ix_v4_report_definitions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_report_definitions_org_code ON public.v4_report_definitions USING btree (organization_id, record_code);


--
-- Name: ix_v4_report_runs_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_report_runs_org_code ON public.v4_report_runs USING btree (organization_id, record_code);


--
-- Name: ix_v4_retention_policies_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_retention_policies_org_code ON public.v4_retention_policies USING btree (organization_id, record_code);


--
-- Name: ix_v4_returns_and_rejections_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_returns_and_rejections_org_code ON public.v4_returns_and_rejections USING btree (organization_id, record_code);


--
-- Name: ix_v4_risk_assessments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_risk_assessments_org_code ON public.v4_risk_assessments USING btree (organization_id, record_code);


--
-- Name: ix_v4_risk_indicators_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_risk_indicators_org_code ON public.v4_risk_indicators USING btree (organization_id, record_code);


--
-- Name: ix_v4_role_bindings_org_scope; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_role_bindings_org_scope ON public.v4_role_bindings USING btree (organization_id, scope_type, scope_id);


--
-- Name: ix_v4_rule_versions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_rule_versions_org_code ON public.v4_rule_versions USING btree (organization_id, record_code);


--
-- Name: ix_v4_scenario_definitions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_scenario_definitions_org_code ON public.v4_scenario_definitions USING btree (organization_id, record_code);


--
-- Name: ix_v4_scenario_runs_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_scenario_runs_org_code ON public.v4_scenario_runs USING btree (organization_id, record_code);


--
-- Name: ix_v4_screening_reviews_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_screening_reviews_org_code ON public.v4_screening_reviews USING btree (organization_id, record_code);


--
-- Name: ix_v4_screening_runs_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_screening_runs_org_code ON public.v4_screening_runs USING btree (organization_id, record_code);


--
-- Name: ix_v4_screening_sources_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_screening_sources_org_code ON public.v4_screening_sources USING btree (organization_id, record_code);


--
-- Name: ix_v4_screening_subjects_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_screening_subjects_org_code ON public.v4_screening_subjects USING btree (organization_id, record_code);


--
-- Name: ix_v4_service_catalog_items_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_service_catalog_items_org_code ON public.v4_service_catalog_items USING btree (organization_id, record_code);


--
-- Name: ix_v4_site_addresses_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_site_addresses_org_code ON public.v4_site_addresses USING btree (organization_id, record_code);


--
-- Name: ix_v4_site_relationships_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_site_relationships_org_code ON public.v4_site_relationships USING btree (organization_id, record_code);


--
-- Name: ix_v4_source_objects_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_source_objects_org_code ON public.v4_source_objects USING btree (organization_id, record_code);


--
-- Name: ix_v4_source_record_versions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_source_record_versions_org_code ON public.v4_source_record_versions USING btree (organization_id, record_code);


--
-- Name: ix_v4_spend_facts_org_period; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_spend_facts_org_period ON public.v4_spend_facts USING btree (organization_id, period_month);


--
-- Name: ix_v4_sup_app_org_site; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_sup_app_org_site ON public.v4_supplier_site_approvals USING btree (organization_id, supplier_site_id, status);


--
-- Name: ix_v4_sup_le_org_legacy; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_sup_le_org_legacy ON public.v4_supplier_legal_entities USING btree (organization_id, legacy_supplier_id);


--
-- Name: ix_v4_supplier_addresses_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_addresses_org_code ON public.v4_supplier_addresses USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_buyer_relationships_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_buyer_relationships_org_code ON public.v4_supplier_buyer_relationships USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_capabilities_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_capabilities_org_code ON public.v4_supplier_capabilities USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_categories_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_categories_org_code ON public.v4_supplier_categories USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_category_assignments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_category_assignments_org_code ON public.v4_supplier_category_assignments USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_certifications_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_certifications_org_code ON public.v4_supplier_certifications USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_contacts_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_contacts_org_code ON public.v4_supplier_contacts USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_financial_profiles_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_financial_profiles_org_code ON public.v4_supplier_financial_profiles USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_relationships_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_relationships_org_code ON public.v4_supplier_relationships USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_responses_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_responses_org_code ON public.v4_supplier_responses USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_risk_profiles_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_risk_profiles_org_code ON public.v4_supplier_risk_profiles USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_scorecards_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_scorecards_org_code ON public.v4_supplier_scorecards USING btree (organization_id, record_code);


--
-- Name: ix_v4_supplier_status_history_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_supplier_status_history_org_code ON public.v4_supplier_status_history USING btree (organization_id, record_code);


--
-- Name: ix_v4_tenant_regions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_tenant_regions_org_code ON public.v4_tenant_regions USING btree (organization_id, record_code);


--
-- Name: ix_v4_trade_assessments_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_trade_assessments_org_code ON public.v4_trade_assessments USING btree (organization_id, record_code);


--
-- Name: ix_v4_trade_classifications_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_trade_classifications_org_code ON public.v4_trade_classifications USING btree (organization_id, record_code);


--
-- Name: ix_v4_trade_cost_components_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_trade_cost_components_org_code ON public.v4_trade_cost_components USING btree (organization_id, record_code);


--
-- Name: ix_v4_trade_entries_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_trade_entries_org_code ON public.v4_trade_entries USING btree (organization_id, record_code);


--
-- Name: ix_v4_trade_rule_sources_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_trade_rule_sources_org_code ON public.v4_trade_rule_sources USING btree (organization_id, record_code);


--
-- Name: ix_v4_units_of_measure_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_units_of_measure_org_code ON public.v4_units_of_measure USING btree (organization_id, record_code);


--
-- Name: ix_v4_uom_conversions_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_uom_conversions_org_code ON public.v4_uom_conversions USING btree (organization_id, record_code);


--
-- Name: ix_v4_work_order_operations_org_code; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX ix_v4_work_order_operations_org_code ON public.v4_work_order_operations USING btree (organization_id, record_code);


--
-- Name: uq_contract_amendments_org_src_ext; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_contract_amendments_org_src_ext ON public.contract_amendments USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: uq_contract_versions_org_ctr_current; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_contract_versions_org_ctr_current ON public.contract_versions USING btree (organization_id, contract_id) WHERE (is_current = true);


--
-- Name: uq_contract_versions_org_src_ext; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_contract_versions_org_src_ext ON public.contract_versions USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: uq_contracts_org_src_ext_rec; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_contracts_org_src_ext_rec ON public.contracts USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: uq_documents_org_src_ext; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_documents_org_src_ext ON public.documents USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: uq_ext_mapping_org_src_vendor; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_ext_mapping_org_src_vendor ON public.external_entity_mappings USING btree (organization_id, source_system_id, external_vendor_id) WHERE (source_system_id IS NOT NULL);


--
-- Name: uq_ext_mapping_org_supplier_primary; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_ext_mapping_org_supplier_primary ON public.external_entity_mappings USING btree (organization_id, supplier_id) WHERE ((is_primary_source = true) AND ((mapping_status)::text = 'ACTIVE'::text));


--
-- Name: uq_obligations_org_extraction_candidate; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_obligations_org_extraction_candidate ON public.obligations USING btree (organization_id, extraction_candidate_id) WHERE (extraction_candidate_id IS NOT NULL);


--
-- Name: uq_suppliers_org_src_ext_rec; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_suppliers_org_src_ext_rec ON public.suppliers USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: uq_svc_rc_active_eff_start; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_svc_rc_active_eff_start ON public.service_rate_cards USING btree (organization_id, contract_id, service_code, billing_unit, COALESCE(plant_id, '00000000-0000-0000-0000-000000000000'::uuid), effective_from) WHERE ((activation_state)::text = 'VERIFIED_ACTIVE'::text);


--
-- Name: uq_svc_rc_org_src_ext; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_svc_rc_org_src_ext ON public.service_rate_cards USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: uq_svc_sla_def_org_src_ext; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_svc_sla_def_org_src_ext ON public.service_sla_definitions USING btree (organization_id, source_system_id, external_record_id) WHERE ((source_system_id IS NOT NULL) AND (external_record_id IS NOT NULL));


--
-- Name: audit_logs trg_audit_logs_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_audit_logs_immutable BEFORE DELETE OR UPDATE ON public.audit_logs FOR EACH ROW EXECUTE FUNCTION public.prevent_audit_log_mutation();


--
-- Name: contract_authority_resolutions trg_authority_resolutions_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_authority_resolutions_immutable BEFORE DELETE OR UPDATE ON public.contract_authority_resolutions FOR EACH ROW EXECUTE FUNCTION public.prevent_ck_append_only_mutation();


--
-- Name: contract_versions trg_contract_versions_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_contract_versions_immutable BEFORE DELETE OR UPDATE ON public.contract_versions FOR EACH ROW EXECUTE FUNCTION public.prevent_contract_version_mutation();


--
-- Name: contract_versions trg_contract_versions_insert_integrity; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_contract_versions_insert_integrity BEFORE INSERT ON public.contract_versions FOR EACH ROW EXECUTE FUNCTION public.validate_contract_version_insert();


--
-- Name: cross_source_correlation_audit trg_cs_corr_audit_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_cs_corr_audit_immutable BEFORE DELETE OR UPDATE ON public.cross_source_correlation_audit FOR EACH ROW EXECUTE FUNCTION public.prevent_corr_append_only_mutation();


--
-- Name: cross_source_correlation_history trg_cs_corr_history_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_cs_corr_history_immutable BEFORE DELETE OR UPDATE ON public.cross_source_correlation_history FOR EACH ROW EXECUTE FUNCTION public.prevent_corr_append_only_mutation();


--
-- Name: document_extracted_facts trg_doc_extracted_facts_immutable_orig; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_doc_extracted_facts_immutable_orig BEFORE DELETE OR UPDATE ON public.document_extracted_facts FOR EACH ROW EXECUTE FUNCTION public.prevent_doc_fact_original_mutation();


--
-- Name: document_fact_corrections trg_doc_fact_corrections_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_doc_fact_corrections_immutable BEFORE DELETE OR UPDATE ON public.document_fact_corrections FOR EACH ROW EXECUTE FUNCTION public.prevent_doc_correction_mutation();


--
-- Name: document_review_decisions trg_doc_review_decisions_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_doc_review_decisions_append_only BEFORE DELETE OR UPDATE ON public.document_review_decisions FOR EACH ROW EXECUTE FUNCTION public.prevent_doc_review_decision_mutation();


--
-- Name: ingestion_events trg_ingestion_events_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_ingestion_events_immutable BEFORE DELETE OR UPDATE ON public.ingestion_events FOR EACH ROW EXECUTE FUNCTION public.prevent_ingestion_event_mutation();


--
-- Name: obligation_state_transitions trg_obligation_transitions_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_obligation_transitions_immutable BEFORE DELETE OR UPDATE ON public.obligation_state_transitions FOR EACH ROW EXECUTE FUNCTION public.prevent_ck_append_only_mutation();


--
-- Name: source_retrieval_audit trg_source_retrieval_audit_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_source_retrieval_audit_immutable BEFORE DELETE OR UPDATE ON public.source_retrieval_audit FOR EACH ROW EXECUTE FUNCTION public.prevent_ing_append_only_mutation();


--
-- Name: v4_case_sla_events trg_v4_case_sla_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_case_sla_events_append_only BEFORE DELETE OR UPDATE ON public.v4_case_sla_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_communication_delivery_events trg_v4_communication_delivery_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_communication_delivery_events_append_only BEFORE DELETE OR UPDATE ON public.v4_communication_delivery_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_contract_events trg_v4_contract_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_contract_events_append_only BEFORE DELETE OR UPDATE ON public.v4_contract_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_credit_applications trg_v4_credit_apps_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_credit_apps_immutable BEFORE DELETE OR UPDATE ON public.v4_credit_applications FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_credit_recovery_events trg_v4_credit_recovery_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_credit_recovery_events_append_only BEFORE DELETE OR UPDATE ON public.v4_credit_recovery_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_data_lineage_edges trg_v4_data_lineage_edges_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_data_lineage_edges_append_only BEFORE DELETE OR UPDATE ON public.v4_data_lineage_edges FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_delivery_events trg_v4_delivery_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_delivery_events_append_only BEFORE DELETE OR UPDATE ON public.v4_delivery_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_document_versions trg_v4_doc_versions_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_doc_versions_immutable BEFORE DELETE OR UPDATE ON public.v4_document_versions FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_downtime_events trg_v4_downtime_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_downtime_events_append_only BEFORE DELETE OR UPDATE ON public.v4_downtime_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_evidence_provenance_events trg_v4_evidence_provenance_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_evidence_provenance_events_append_only BEFORE DELETE OR UPDATE ON public.v4_evidence_provenance_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_evidence_versions trg_v4_evidence_versions_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_evidence_versions_append_only BEFORE DELETE OR UPDATE ON public.v4_evidence_versions FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_fx_rate_sets trg_v4_fx_rates_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_fx_rates_immutable BEFORE DELETE OR UPDATE ON public.v4_fx_rate_sets FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_identity_merge_events trg_v4_identity_merge_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_identity_merge_events_append_only BEFORE DELETE OR UPDATE ON public.v4_identity_merge_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_metric_snapshots trg_v4_metric_snapshots_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_metric_snapshots_append_only BEFORE DELETE OR UPDATE ON public.v4_metric_snapshots FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_monitoring_events trg_v4_monitoring_events_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_monitoring_events_append_only BEFORE DELETE OR UPDATE ON public.v4_monitoring_events FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_obligation_versions trg_v4_obl_versions_immutable; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_obl_versions_immutable BEFORE DELETE OR UPDATE ON public.v4_obligation_versions FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_report_runs trg_v4_report_runs_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_report_runs_append_only BEFORE DELETE OR UPDATE ON public.v4_report_runs FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_rule_versions trg_v4_rule_versions_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_rule_versions_append_only BEFORE DELETE OR UPDATE ON public.v4_rule_versions FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_scenario_runs trg_v4_scenario_runs_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_scenario_runs_append_only BEFORE DELETE OR UPDATE ON public.v4_scenario_runs FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_screening_runs trg_v4_screening_runs_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_screening_runs_append_only BEFORE DELETE OR UPDATE ON public.v4_screening_runs FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_source_record_versions trg_v4_source_record_versions_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_source_record_versions_append_only BEFORE DELETE OR UPDATE ON public.v4_source_record_versions FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: v4_supplier_status_history trg_v4_supplier_status_history_append_only; Type: TRIGGER; Schema: public; Owner: -
--

CREATE TRIGGER trg_v4_supplier_status_history_append_only BEFORE DELETE OR UPDATE ON public.v4_supplier_status_history FOR EACH ROW EXECUTE FUNCTION public.prevent_v4_version_mutation();


--
-- Name: approval_workflows approval_workflows_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_workflows
    ADD CONSTRAINT approval_workflows_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: assurance_cases assurance_cases_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT assurance_cases_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: assurance_checks assurance_checks_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_checks
    ADD CONSTRAINT assurance_checks_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: assurance_runs assurance_runs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT assurance_runs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: audit_logs audit_logs_actor_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_actor_id_fkey FOREIGN KEY (actor_id) REFERENCES public.users(id) ON DELETE SET NULL;


--
-- Name: audit_logs audit_logs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contract_amendments contract_amendments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT contract_amendments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contract_authority_resolutions contract_authority_resolutions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_authority_resolutions
    ADD CONSTRAINT contract_authority_resolutions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contract_clauses contract_clauses_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_clauses
    ADD CONSTRAINT contract_clauses_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contract_conflicts contract_conflicts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_conflicts
    ADD CONSTRAINT contract_conflicts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contract_versions contract_versions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT contract_versions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contracts contracts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT contracts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: correlation_links correlation_links_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT correlation_links_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlation_audit cross_source_correlation_audit_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_audit
    ADD CONSTRAINT cross_source_correlation_audit_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlation_history cross_source_correlation_history_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_history
    ADD CONSTRAINT cross_source_correlation_history_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlations cross_source_correlations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT cross_source_correlations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: document_extracted_facts document_extracted_facts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT document_extracted_facts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: document_extraction_runs document_extraction_runs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extraction_runs
    ADD CONSTRAINT document_extraction_runs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: document_fact_corrections document_fact_corrections_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT document_fact_corrections_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates document_obligation_candidates_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT document_obligation_candidates_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: document_review_decisions document_review_decisions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_review_decisions
    ADD CONSTRAINT document_review_decisions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: documents documents_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT documents_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: email_attachments email_attachments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_attachments
    ADD CONSTRAINT email_attachments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: evidence_items evidence_items_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT evidence_items_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: external_entity_mappings external_entity_mappings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT external_entity_mappings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings external_master_mappings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT external_master_mappings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_approver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_approver FOREIGN KEY (organization_id, approved_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_base_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_base_ver FOREIGN KEY (organization_id, target_base_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_exec_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_exec_doc FOREIGN KEY (organization_id, executed_document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_executor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_executor FOREIGN KEY (organization_id, executed_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_ing_evt; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_ing_evt FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL (ingested_event_id);


--
-- Name: contract_amendments fk_amd_org_res_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_res_ver FOREIGN KEY (organization_id, resulting_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_reviewer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_reviewer FOREIGN KEY (organization_id, reviewed_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_src_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_src_doc FOREIGN KEY (organization_id, source_document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_amendments fk_amd_org_submitter; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_amendments
    ADD CONSTRAINT fk_amd_org_submitter FOREIGN KEY (organization_id, submitted_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: approval_workflows fk_approvals_org_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_workflows
    ADD CONSTRAINT fk_approvals_org_case FOREIGN KEY (organization_id, case_id) REFERENCES public.assurance_cases(organization_id, id) ON DELETE RESTRICT;


--
-- Name: approval_workflows fk_approvals_org_decider; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_workflows
    ADD CONSTRAINT fk_approvals_org_decider FOREIGN KEY (organization_id, decided_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: approval_workflows fk_approvals_org_submitter; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.approval_workflows
    ADD CONSTRAINT fk_approvals_org_submitter FOREIGN KEY (organization_id, submitted_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_checks fk_assurance_checks_org_obligation; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_checks
    ADD CONSTRAINT fk_assurance_checks_org_obligation FOREIGN KEY (organization_id, obligation_id) REFERENCES public.obligations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_checks fk_assurance_checks_org_run; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_checks
    ADD CONSTRAINT fk_assurance_checks_org_run FOREIGN KEY (organization_id, run_id) REFERENCES public.assurance_runs(organization_id, id) ON DELETE CASCADE;


--
-- Name: assurance_runs fk_assurance_runs_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_runs fk_assurance_runs_org_contract_version; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_contract_version FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_runs fk_assurance_runs_org_invoice; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_invoice FOREIGN KEY (organization_id, invoice_id) REFERENCES public.supplier_invoices(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_runs fk_assurance_runs_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_runs fk_assurance_runs_org_ses; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_ses FOREIGN KEY (organization_id, service_entry_sheet_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_runs fk_assurance_runs_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_runs fk_assurance_runs_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_runs
    ADD CONSTRAINT fk_assurance_runs_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_cases fk_cases_org_check; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT fk_cases_org_check FOREIGN KEY (organization_id, check_id) REFERENCES public.assurance_checks(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_cases fk_cases_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT fk_cases_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_cases fk_cases_org_obligation; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT fk_cases_org_obligation FOREIGN KEY (organization_id, obligation_id) REFERENCES public.obligations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_cases fk_cases_org_owner; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT fk_cases_org_owner FOREIGN KEY (organization_id, owner_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: assurance_cases fk_cases_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.assurance_cases
    ADD CONSTRAINT fk_cases_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_clauses fk_contract_clauses_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_clauses
    ADD CONSTRAINT fk_contract_clauses_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_clauses fk_contract_clauses_org_version; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_clauses
    ADD CONSTRAINT fk_contract_clauses_org_version FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_versions fk_contract_versions_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_contract_versions_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contracts fk_contracts_org_current_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT fk_contracts_org_current_ver FOREIGN KEY (organization_id, id, current_version_id) REFERENCES public.contract_versions(organization_id, contract_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;


--
-- Name: contracts fk_contracts_org_legal_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT fk_contracts_org_legal_entity FOREIGN KEY (organization_id, legal_entity_id) REFERENCES public.legal_entities(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contracts fk_contracts_org_parent; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT fk_contracts_org_parent FOREIGN KEY (organization_id, parent_contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contracts fk_contracts_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT fk_contracts_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contracts fk_contracts_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contracts
    ADD CONSTRAINT fk_contracts_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: correlation_links fk_corr_links_org_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT fk_corr_links_org_case FOREIGN KEY (organization_id, assurance_case_id) REFERENCES public.assurance_cases(organization_id, id) ON DELETE SET NULL;


--
-- Name: correlation_links fk_corr_links_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT fk_corr_links_org_contract FOREIGN KEY (organization_id, anchor_contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: correlation_links fk_corr_links_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT fk_corr_links_org_po FOREIGN KEY (organization_id, anchor_po_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: correlation_links fk_corr_links_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT fk_corr_links_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: correlation_links fk_corr_links_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.correlation_links
    ADD CONSTRAINT fk_corr_links_org_wo FOREIGN KEY (organization_id, anchor_work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlation_audit fk_cs_corr_audit_org_actor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_audit
    ADD CONSTRAINT fk_cs_corr_audit_org_actor FOREIGN KEY (organization_id, actor_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlation_audit fk_cs_corr_audit_org_corr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_audit
    ADD CONSTRAINT fk_cs_corr_audit_org_corr FOREIGN KEY (organization_id, correlation_id) REFERENCES public.cross_source_correlations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlation_history fk_cs_corr_hist_org_actor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_history
    ADD CONSTRAINT fk_cs_corr_hist_org_actor FOREIGN KEY (organization_id, actor_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlation_history fk_cs_corr_hist_org_corr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlation_history
    ADD CONSTRAINT fk_cs_corr_hist_org_corr FOREIGN KEY (organization_id, correlation_id) REFERENCES public.cross_source_correlations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlations fk_cs_corr_org_proposer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT fk_cs_corr_org_proposer FOREIGN KEY (organization_id, proposed_by_actor_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlations fk_cs_corr_org_reviewer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT fk_cs_corr_org_reviewer FOREIGN KEY (organization_id, reviewed_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlations fk_cs_corr_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT fk_cs_corr_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: cross_source_correlations fk_cs_corr_org_tgt_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.cross_source_correlations
    ADD CONSTRAINT fk_cs_corr_org_tgt_sys FOREIGN KEY (organization_id, target_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_authority_resolutions fk_ctr_auth_res_org_ctr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_authority_resolutions
    ADD CONSTRAINT fk_ctr_auth_res_org_ctr FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_conflicts fk_ctr_conflicts_org_ctr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_conflicts
    ADD CONSTRAINT fk_ctr_conflicts_org_ctr FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_versions fk_cv_org_amendment; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_cv_org_amendment FOREIGN KEY (organization_id, originating_amendment_id) REFERENCES public.contract_amendments(organization_id, id) ON DELETE RESTRICT DEFERRABLE INITIALLY DEFERRED;


--
-- Name: contract_versions fk_cv_org_creator; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_cv_org_creator FOREIGN KEY (organization_id, created_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_versions fk_cv_org_exec_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_cv_org_exec_doc FOREIGN KEY (organization_id, executed_document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_versions fk_cv_org_ing_evt; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_cv_org_ing_evt FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL (ingested_event_id);


--
-- Name: contract_versions fk_cv_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_cv_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: contract_versions fk_cv_org_supersedes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.contract_versions
    ADD CONSTRAINT fk_cv_org_supersedes FOREIGN KEY (organization_id, supersedes_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_extracted_facts fk_doc_ext_facts_org_corr_sub; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT fk_doc_ext_facts_org_corr_sub FOREIGN KEY (organization_id, last_submitted_correction_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_extracted_facts fk_doc_ext_facts_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT fk_doc_ext_facts_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_extracted_facts fk_doc_ext_facts_org_reviewer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT fk_doc_ext_facts_org_reviewer FOREIGN KEY (organization_id, last_reviewed_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_extracted_facts fk_doc_ext_facts_org_run; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extracted_facts
    ADD CONSTRAINT fk_doc_ext_facts_org_run FOREIGN KEY (organization_id, extraction_run_id) REFERENCES public.document_extraction_runs(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_extraction_runs fk_doc_ext_runs_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_extraction_runs
    ADD CONSTRAINT fk_doc_ext_runs_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_fact_corrections fk_doc_fact_corr_org_approver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT fk_doc_fact_corr_org_approver FOREIGN KEY (organization_id, approved_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_fact_corrections fk_doc_fact_corr_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT fk_doc_fact_corr_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_fact_corrections fk_doc_fact_corr_org_fact; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT fk_doc_fact_corr_org_fact FOREIGN KEY (organization_id, fact_id) REFERENCES public.document_extracted_facts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_fact_corrections fk_doc_fact_corr_org_reviewer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT fk_doc_fact_corr_org_reviewer FOREIGN KEY (organization_id, reviewer_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_fact_corrections fk_doc_fact_corr_org_run; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_fact_corrections
    ADD CONSTRAINT fk_doc_fact_corr_org_run FOREIGN KEY (organization_id, extraction_run_id) REFERENCES public.document_extraction_runs(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates fk_doc_obl_cand_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT fk_doc_obl_cand_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates fk_doc_obl_cand_org_ctr_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT fk_doc_obl_cand_org_ctr_ver FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates fk_doc_obl_cand_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT fk_doc_obl_cand_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates fk_doc_obl_cand_org_promoted; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT fk_doc_obl_cand_org_promoted FOREIGN KEY (organization_id, promoted_obligation_id) REFERENCES public.obligations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates fk_doc_obl_cand_org_reviewer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT fk_doc_obl_cand_org_reviewer FOREIGN KEY (organization_id, reviewed_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_obligation_candidates fk_doc_obl_cand_org_run; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_obligation_candidates
    ADD CONSTRAINT fk_doc_obl_cand_org_run FOREIGN KEY (organization_id, extraction_run_id) REFERENCES public.document_extraction_runs(organization_id, id) ON DELETE RESTRICT;


--
-- Name: document_review_decisions fk_doc_rev_dec_org_actor; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.document_review_decisions
    ADD CONSTRAINT fk_doc_rev_dec_org_actor FOREIGN KEY (organization_id, actor_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_contract_amd; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_contract_amd FOREIGN KEY (organization_id, contract_amendment_id) REFERENCES public.contract_amendments(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_contract_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_contract_ver FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_email; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_email FOREIGN KEY (organization_id, email_message_id) REFERENCES public.supplier_email_messages(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_grn; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_grn FOREIGN KEY (organization_id, goods_receipt_id) REFERENCES public.goods_receipts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_invoice; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_invoice FOREIGN KEY (organization_id, invoice_id) REFERENCES public.supplier_invoices(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_milestone; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_milestone FOREIGN KEY (organization_id, milestone_id) REFERENCES public.service_milestones(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_qms_insp; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_qms_insp FOREIGN KEY (organization_id, quality_inspection_id) REFERENCES public.quality_inspections(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_ses; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_ses FOREIGN KEY (organization_id, service_entry_sheet_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_sla_meas; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_sla_meas FOREIGN KEY (organization_id, sla_measurement_id) REFERENCES public.service_sla_measurements(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_superseded; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_superseded FOREIGN KEY (organization_id, superseded_by_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: documents fk_documents_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.documents
    ADD CONSTRAINT fk_documents_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: email_attachments fk_email_att_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_attachments
    ADD CONSTRAINT fk_email_att_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: email_attachments fk_email_att_org_message; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.email_attachments
    ADD CONSTRAINT fk_email_att_org_message FOREIGN KEY (organization_id, email_message_id) REFERENCES public.supplier_email_messages(organization_id, id) ON DELETE CASCADE;


--
-- Name: supplier_email_messages fk_email_org_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_case FOREIGN KEY (organization_id, linked_case_id) REFERENCES public.assurance_cases(organization_id, id) ON DELETE SET NULL;


--
-- Name: supplier_email_messages fk_email_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_email_messages fk_email_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: supplier_email_messages fk_email_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_email_messages fk_email_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_email_messages fk_email_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_email_messages fk_email_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT fk_email_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_case FOREIGN KEY (organization_id, case_id) REFERENCES public.assurance_cases(organization_id, id) ON DELETE CASCADE;


--
-- Name: evidence_items fk_evidence_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_email; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_email FOREIGN KEY (organization_id, email_message_id) REFERENCES public.supplier_email_messages(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_grn; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_grn FOREIGN KEY (organization_id, goods_receipt_id) REFERENCES public.goods_receipts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_grn_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_grn_line FOREIGN KEY (organization_id, goods_receipt_line_id) REFERENCES public.goods_receipt_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_incident; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_incident FOREIGN KEY (organization_id, incident_id) REFERENCES public.service_incidents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_invoice; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_invoice FOREIGN KEY (organization_id, invoice_id) REFERENCES public.supplier_invoices(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_invoice_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_invoice_line FOREIGN KEY (organization_id, invoice_line_id) REFERENCES public.supplier_invoice_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_milestone; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_milestone FOREIGN KEY (organization_id, milestone_id) REFERENCES public.service_milestones(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_ncr; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_ncr FOREIGN KEY (organization_id, ncr_id) REFERENCES public.non_conformance_reports(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_po_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_po_line FOREIGN KEY (organization_id, purchase_order_line_id) REFERENCES public.purchase_order_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_qms_insp; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_qms_insp FOREIGN KEY (organization_id, quality_inspection_id) REFERENCES public.quality_inspections(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_ses; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_ses FOREIGN KEY (organization_id, service_entry_sheet_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_ses_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_ses_line FOREIGN KEY (organization_id, service_entry_line_id) REFERENCES public.service_entry_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_sla_meas; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_sla_meas FOREIGN KEY (organization_id, sla_measurement_id) REFERENCES public.service_sla_measurements(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_timesheet; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_timesheet FOREIGN KEY (organization_id, timesheet_id) REFERENCES public.service_timesheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_transaction; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_transaction FOREIGN KEY (organization_id, transaction_id) REFERENCES public.transactions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: evidence_items fk_evidence_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.evidence_items
    ADD CONSTRAINT fk_evidence_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_entity_mappings fk_ext_mapping_org_deactivator; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT fk_ext_mapping_org_deactivator FOREIGN KEY (organization_id, deactivated_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_entity_mappings fk_ext_mapping_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT fk_ext_mapping_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_entity_mappings fk_ext_mapping_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT fk_ext_mapping_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE CASCADE;


--
-- Name: external_entity_mappings fk_ext_mapping_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_entity_mappings
    ADD CONSTRAINT fk_ext_mapping_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings fk_ext_master_map_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT fk_ext_master_map_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings fk_ext_master_map_org_deactivator; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT fk_ext_master_map_org_deactivator FOREIGN KEY (organization_id, deactivated_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings fk_ext_master_map_org_legal_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT fk_ext_master_map_org_legal_entity FOREIGN KEY (organization_id, legal_entity_id) REFERENCES public.legal_entities(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings fk_ext_master_map_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT fk_ext_master_map_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings fk_ext_master_map_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT fk_ext_master_map_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: external_master_mappings fk_ext_master_map_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.external_master_mappings
    ADD CONSTRAINT fk_ext_master_map_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: goods_receipt_lines fk_grn_lines_org_grn; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipt_lines
    ADD CONSTRAINT fk_grn_lines_org_grn FOREIGN KEY (organization_id, goods_receipt_id) REFERENCES public.goods_receipts(organization_id, id) ON DELETE CASCADE;


--
-- Name: goods_receipt_lines fk_grn_lines_org_po_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipt_lines
    ADD CONSTRAINT fk_grn_lines_org_po_line FOREIGN KEY (organization_id, purchase_order_line_id) REFERENCES public.purchase_order_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: goods_receipts fk_grn_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT fk_grn_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: goods_receipts fk_grn_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT fk_grn_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: goods_receipts fk_grn_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT fk_grn_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: goods_receipts fk_grn_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT fk_grn_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: goods_receipts fk_grn_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT fk_grn_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: goods_receipts fk_grn_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT fk_grn_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_job_attempts fk_ing_attempts_org_job; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_job_attempts
    ADD CONSTRAINT fk_ing_attempts_org_job FOREIGN KEY (organization_id, job_id) REFERENCES public.ingestion_jobs(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_dead_letters fk_ing_dlq_org_attempt; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_dead_letters
    ADD CONSTRAINT fk_ing_dlq_org_attempt FOREIGN KEY (organization_id, attempt_id) REFERENCES public.ingestion_job_attempts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_dead_letters fk_ing_dlq_org_job; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_dead_letters
    ADD CONSTRAINT fk_ing_dlq_org_job FOREIGN KEY (organization_id, job_id) REFERENCES public.ingestion_jobs(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_idempotency_receipts fk_ing_idemp_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_idempotency_receipts
    ADD CONSTRAINT fk_ing_idemp_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_jobs fk_ing_jobs_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_jobs
    ADD CONSTRAINT fk_ing_jobs_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_batches fk_ingestion_batches_org_initiator; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_batches
    ADD CONSTRAINT fk_ingestion_batches_org_initiator FOREIGN KEY (organization_id, initiated_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_batches fk_ingestion_batches_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_batches
    ADD CONSTRAINT fk_ingestion_batches_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: ingestion_events fk_ingestion_events_org_batch; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_events
    ADD CONSTRAINT fk_ingestion_events_org_batch FOREIGN KEY (organization_id, batch_id) REFERENCES public.ingestion_batches(organization_id, id) ON DELETE SET NULL;


--
-- Name: ingestion_events fk_ingestion_events_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_events
    ADD CONSTRAINT fk_ingestion_events_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoice_lines fk_inv_lines_org_grn_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT fk_inv_lines_org_grn_line FOREIGN KEY (organization_id, goods_receipt_line_id) REFERENCES public.goods_receipt_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoice_lines fk_inv_lines_org_invoice; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT fk_inv_lines_org_invoice FOREIGN KEY (organization_id, invoice_id) REFERENCES public.supplier_invoices(organization_id, id) ON DELETE CASCADE;


--
-- Name: supplier_invoice_lines fk_inv_lines_org_milestone; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT fk_inv_lines_org_milestone FOREIGN KEY (organization_id, milestone_id) REFERENCES public.service_milestones(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoice_lines fk_inv_lines_org_po_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT fk_inv_lines_org_po_line FOREIGN KEY (organization_id, purchase_order_line_id) REFERENCES public.purchase_order_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoice_lines fk_inv_lines_org_rate_card; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT fk_inv_lines_org_rate_card FOREIGN KEY (organization_id, rate_card_id) REFERENCES public.service_rate_cards(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoice_lines fk_inv_lines_org_ses_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT fk_inv_lines_org_ses_line FOREIGN KEY (organization_id, service_entry_line_id) REFERENCES public.service_entry_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_document; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_document FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: supplier_invoices fk_inv_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_related_inv; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_related_inv FOREIGN KEY (organization_id, related_invoice_id) REFERENCES public.supplier_invoices(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_ses; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_ses FOREIGN KEY (organization_id, service_entry_sheet_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices fk_inv_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT fk_inv_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_case FOREIGN KEY (organization_id, linked_case_id) REFERENCES public.assurance_cases(organization_id, id) ON DELETE SET NULL;


--
-- Name: non_conformance_reports fk_ncr_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: non_conformance_reports fk_ncr_org_grn; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_grn FOREIGN KEY (organization_id, goods_receipt_id) REFERENCES public.goods_receipts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_inspection; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_inspection FOREIGN KEY (organization_id, quality_inspection_id) REFERENCES public.quality_inspections(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports fk_ncr_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT fk_ncr_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: obligation_state_transitions fk_obl_transitions_org_obl; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligation_state_transitions
    ADD CONSTRAINT fk_obl_transitions_org_obl FOREIGN KEY (organization_id, obligation_id) REFERENCES public.obligations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: obligations fk_obligations_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT fk_obligations_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE CASCADE;


--
-- Name: obligations fk_obligations_org_proposer; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT fk_obligations_org_proposer FOREIGN KEY (organization_id, proposed_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: obligations fk_obligations_org_superseded_by; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT fk_obligations_org_superseded_by FOREIGN KEY (organization_id, superseded_by_obligation_id) REFERENCES public.obligations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: obligations fk_obligations_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT fk_obligations_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: obligations fk_obligations_org_version; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT fk_obligations_org_version FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: payment_references fk_pay_ref_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT fk_pay_ref_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: payment_references fk_pay_ref_org_invoice; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT fk_pay_ref_org_invoice FOREIGN KEY (organization_id, invoice_id) REFERENCES public.supplier_invoices(organization_id, id) ON DELETE RESTRICT;


--
-- Name: payment_references fk_pay_ref_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT fk_pay_ref_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: payment_references fk_pay_ref_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT fk_pay_ref_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: plants fk_plants_org_legal_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.plants
    ADD CONSTRAINT fk_plants_org_legal_entity FOREIGN KEY (organization_id, legal_entity_id) REFERENCES public.legal_entities(organization_id, id) ON DELETE RESTRICT;


--
-- Name: purchase_order_lines fk_po_lines_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_order_lines
    ADD CONSTRAINT fk_po_lines_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE CASCADE;


--
-- Name: purchase_orders fk_po_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT fk_po_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: purchase_orders fk_po_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT fk_po_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: purchase_orders fk_po_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT fk_po_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: purchase_orders fk_po_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT fk_po_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: purchase_orders fk_po_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT fk_po_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_cert_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_cert_doc FOREIGN KEY (organization_id, certificate_document_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: quality_inspections fk_qms_insp_org_grn; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_grn FOREIGN KEY (organization_id, goods_receipt_id) REFERENCES public.goods_receipts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_grn_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_grn_line FOREIGN KEY (organization_id, goods_receipt_line_id) REFERENCES public.goods_receipt_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_supersedes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_supersedes FOREIGN KEY (organization_id, supersedes_inspection_id) REFERENCES public.quality_inspections(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quality_inspections fk_qms_insp_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT fk_qms_insp_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quarantined_records fk_quarantined_org_batch; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT fk_quarantined_org_batch FOREIGN KEY (organization_id, reprocessed_batch_id) REFERENCES public.ingestion_batches(organization_id, id) ON DELETE SET NULL;


--
-- Name: quarantined_records fk_quarantined_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT fk_quarantined_org_contract FOREIGN KEY (organization_id, resolved_contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quarantined_records fk_quarantined_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT fk_quarantined_org_event FOREIGN KEY (organization_id, ingestion_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: quarantined_records fk_quarantined_org_resolver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT fk_quarantined_org_resolver FOREIGN KEY (organization_id, resolved_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quarantined_records fk_quarantined_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT fk_quarantined_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: quarantined_records fk_quarantined_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT fk_quarantined_org_supplier FOREIGN KEY (organization_id, resolved_supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: recovery_claims fk_recovery_org_case; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recovery_claims
    ADD CONSTRAINT fk_recovery_org_case FOREIGN KEY (organization_id, case_id) REFERENCES public.assurance_cases(organization_id, id) ON DELETE CASCADE;


--
-- Name: revoked_tokens fk_revoked_tokens_org_user; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.revoked_tokens
    ADD CONSTRAINT fk_revoked_tokens_org_user FOREIGN KEY (organization_id, user_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: source_retrieval_audit fk_src_ret_audit_org_job; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_retrieval_audit
    ADD CONSTRAINT fk_src_ret_audit_org_job FOREIGN KEY (organization_id, job_id) REFERENCES public.ingestion_jobs(organization_id, id) ON DELETE RESTRICT;


--
-- Name: source_retrieval_audit fk_src_ret_audit_org_src_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_retrieval_audit
    ADD CONSTRAINT fk_src_ret_audit_org_src_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: suppliers fk_suppliers_org_legal_entity; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suppliers
    ADD CONSTRAINT fk_suppliers_org_legal_entity FOREIGN KEY (organization_id, legal_entity_id) REFERENCES public.legal_entities(organization_id, id) ON DELETE RESTRICT;


--
-- Name: suppliers fk_suppliers_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suppliers
    ADD CONSTRAINT fk_suppliers_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_incidents fk_svc_inc_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_incidents fk_svc_inc_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_incidents fk_svc_inc_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_incidents fk_svc_inc_org_repeat_inc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_repeat_inc FOREIGN KEY (organization_id, repeat_of_incident_id) REFERENCES public.service_incidents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_incidents fk_svc_inc_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_incidents fk_svc_inc_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_incidents fk_svc_inc_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT fk_svc_inc_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_doc FOREIGN KEY (organization_id, deliverable_doc_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_milestones fk_svc_ms_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_po_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_po_line FOREIGN KEY (organization_id, purchase_order_line_id) REFERENCES public.purchase_order_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_milestones fk_svc_ms_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT fk_svc_ms_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_rate_cards fk_svc_rc_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT fk_svc_rc_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_rate_cards fk_svc_rc_org_contract_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT fk_svc_rc_org_contract_ver FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_rate_cards fk_svc_rc_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT fk_svc_rc_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_rate_cards fk_svc_rc_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT fk_svc_rc_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_rate_cards fk_svc_rc_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT fk_svc_rc_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_rate_cards fk_svc_rc_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT fk_svc_rc_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_lines fk_svc_ses_line_org_milestone; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT fk_svc_ses_line_org_milestone FOREIGN KEY (organization_id, milestone_id) REFERENCES public.service_milestones(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_lines fk_svc_ses_line_org_po_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT fk_svc_ses_line_org_po_line FOREIGN KEY (organization_id, purchase_order_line_id) REFERENCES public.purchase_order_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_lines fk_svc_ses_line_org_rate_card; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT fk_svc_ses_line_org_rate_card FOREIGN KEY (organization_id, rate_card_id) REFERENCES public.service_rate_cards(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_lines fk_svc_ses_line_org_ses; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT fk_svc_ses_line_org_ses FOREIGN KEY (organization_id, service_entry_sheet_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE CASCADE;


--
-- Name: service_entry_sheets fk_svc_ses_org_cert_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_cert_doc FOREIGN KEY (organization_id, completion_certificate_doc_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_entry_sheets fk_svc_ses_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_supersedes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_supersedes FOREIGN KEY (organization_id, supersedes_ses_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets fk_svc_ses_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT fk_svc_ses_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_definitions fk_svc_sla_def_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT fk_svc_sla_def_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_definitions fk_svc_sla_def_org_contract_ver; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT fk_svc_sla_def_org_contract_ver FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_definitions fk_svc_sla_def_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT fk_svc_sla_def_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_sla_definitions fk_svc_sla_def_org_obligation; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT fk_svc_sla_def_org_obligation FOREIGN KEY (organization_id, obligation_id) REFERENCES public.obligations(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_definitions fk_svc_sla_def_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT fk_svc_sla_def_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_definitions fk_svc_sla_def_org_verifier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT fk_svc_sla_def_org_verifier FOREIGN KEY (organization_id, verified_by_id) REFERENCES public.users(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_doc; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_doc FOREIGN KEY (organization_id, evidence_doc_id) REFERENCES public.documents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_incident; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_incident FOREIGN KEY (organization_id, incident_id) REFERENCES public.service_incidents(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_sla_def; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_sla_def FOREIGN KEY (organization_id, sla_definition_id) REFERENCES public.service_sla_definitions(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_supersedes; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_supersedes FOREIGN KEY (organization_id, supersedes_measurement_id) REFERENCES public.service_sla_measurements(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements fk_svc_sla_m_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT fk_svc_sla_m_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_timesheets fk_svc_ts_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_rate_card; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_rate_card FOREIGN KEY (organization_id, rate_card_id) REFERENCES public.service_rate_cards(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_ses; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_ses FOREIGN KEY (organization_id, service_entry_sheet_id) REFERENCES public.service_entry_sheets(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_ses_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_ses_line FOREIGN KEY (organization_id, service_entry_line_id) REFERENCES public.service_entry_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_timesheets fk_svc_ts_org_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT fk_svc_ts_org_wo FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_event; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_event FOREIGN KEY (organization_id, ingested_event_id) REFERENCES public.ingestion_events(organization_id, id) ON DELETE SET NULL;


--
-- Name: service_work_orders fk_svc_wo_org_parent_wo; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_parent_wo FOREIGN KEY (organization_id, parent_work_order_id) REFERENCES public.service_work_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_po; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_po FOREIGN KEY (organization_id, purchase_order_id) REFERENCES public.purchase_orders(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_po_line; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_po_line FOREIGN KEY (organization_id, purchase_order_line_id) REFERENCES public.purchase_order_lines(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: service_work_orders fk_svc_wo_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT fk_svc_wo_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: source_sync_checkpoints fk_sync_checkpoints_org_batch; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_sync_checkpoints
    ADD CONSTRAINT fk_sync_checkpoints_org_batch FOREIGN KEY (organization_id, last_batch_id) REFERENCES public.ingestion_batches(organization_id, id) ON DELETE SET NULL;


--
-- Name: source_sync_checkpoints fk_sync_checkpoints_org_source_sys; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_sync_checkpoints
    ADD CONSTRAINT fk_sync_checkpoints_org_source_sys FOREIGN KEY (organization_id, source_system_id) REFERENCES public.source_systems(organization_id, id) ON DELETE RESTRICT;


--
-- Name: transactions fk_transactions_org_contract; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_transactions_org_contract FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id) ON DELETE RESTRICT;


--
-- Name: transactions fk_transactions_org_plant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_transactions_org_plant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id) ON DELETE RESTRICT;


--
-- Name: transactions fk_transactions_org_supplier; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT fk_transactions_org_supplier FOREIGN KEY (organization_id, supplier_id) REFERENCES public.suppliers(organization_id, id) ON DELETE RESTRICT;


--
-- Name: v4_amendment_changes fk_v4_amd_chg_amd_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_changes
    ADD CONSTRAINT fk_v4_amd_chg_amd_tenant FOREIGN KEY (organization_id, amendment_id) REFERENCES public.contract_amendments(organization_id, id);


--
-- Name: v4_amendment_changes fk_v4_amd_chg_line_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_changes
    ADD CONSTRAINT fk_v4_amd_chg_line_tenant FOREIGN KEY (organization_id, contract_line_id) REFERENCES public.v4_contract_lines(organization_id, id);


--
-- Name: v4_amendment_signatories fk_v4_amd_sig_amd_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_signatories
    ADD CONSTRAINT fk_v4_amd_sig_amd_tenant FOREIGN KEY (organization_id, amendment_id) REFERENCES public.contract_amendments(organization_id, id);


--
-- Name: v4_amendment_signatories fk_v4_amd_sig_docver_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_signatories
    ADD CONSTRAINT fk_v4_amd_sig_docver_tenant FOREIGN KEY (organization_id, evidence_document_version_id) REFERENCES public.v4_document_versions(organization_id, id);


--
-- Name: v4_maintenance_assets fk_v4_asset_plant_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_assets
    ADD CONSTRAINT fk_v4_asset_plant_tenant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id);


--
-- Name: v4_business_units fk_v4_bu_corp_org_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_business_units
    ADD CONSTRAINT fk_v4_bu_corp_org_tenant FOREIGN KEY (organization_id, corporate_org_id) REFERENCES public.v4_corporate_organisations(organization_id, id);


--
-- Name: v4_case_findings fk_v4_cf_case_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_findings
    ADD CONSTRAINT fk_v4_cf_case_tenant FOREIGN KEY (organization_id, case_id) REFERENCES public.assurance_cases(organization_id, id);


--
-- Name: v4_case_findings fk_v4_cf_finding_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_findings
    ADD CONSTRAINT fk_v4_cf_finding_tenant FOREIGN KEY (organization_id, finding_id) REFERENCES public.v4_findings(organization_id, id);


--
-- Name: v4_communication_messages fk_v4_comm_msg_thread_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_messages
    ADD CONSTRAINT fk_v4_comm_msg_thread_tenant FOREIGN KEY (organization_id, thread_id) REFERENCES public.v4_communication_threads(organization_id, id);


--
-- Name: v4_communication_threads fk_v4_comm_thread_case_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_threads
    ADD CONSTRAINT fk_v4_comm_thread_case_tenant FOREIGN KEY (organization_id, case_id) REFERENCES public.assurance_cases(organization_id, id);


--
-- Name: v4_communication_threads fk_v4_comm_thread_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_threads
    ADD CONSTRAINT fk_v4_comm_thread_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_corporate_organisations fk_v4_corp_org_parent_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT fk_v4_corp_org_parent_tenant FOREIGN KEY (organization_id, parent_org_id) REFERENCES public.v4_corporate_organisations(organization_id, id);


--
-- Name: v4_credit_applications fk_v4_cred_app_ent_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_applications
    ADD CONSTRAINT fk_v4_cred_app_ent_tenant FOREIGN KEY (organization_id, credit_entitlement_id) REFERENCES public.v4_credit_entitlements(organization_id, id);


--
-- Name: v4_credit_entitlements fk_v4_cred_ent_ctr_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT fk_v4_cred_ent_ctr_tenant FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id);


--
-- Name: v4_credit_entitlements fk_v4_cred_ent_finding_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT fk_v4_cred_ent_finding_tenant FOREIGN KEY (organization_id, finding_id) REFERENCES public.v4_findings(organization_id, id);


--
-- Name: v4_credit_entitlements fk_v4_cred_ent_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT fk_v4_cred_ent_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_contract_lines fk_v4_ctr_line_contract_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT fk_v4_ctr_line_contract_tenant FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id);


--
-- Name: v4_contract_parties fk_v4_ctr_party_contract_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_parties
    ADD CONSTRAINT fk_v4_ctr_party_contract_tenant FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id);


--
-- Name: v4_contract_parties fk_v4_ctr_party_corp_org_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_parties
    ADD CONSTRAINT fk_v4_ctr_party_corp_org_tenant FOREIGN KEY (organization_id, corporate_org_id) REFERENCES public.v4_corporate_organisations(organization_id, id);


--
-- Name: v4_contract_parties fk_v4_ctr_party_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_parties
    ADD CONSTRAINT fk_v4_ctr_party_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_contract_pricing_terms fk_v4_ctr_pt_line_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_pricing_terms
    ADD CONSTRAINT fk_v4_ctr_pt_line_tenant FOREIGN KEY (organization_id, contract_line_id) REFERENCES public.v4_contract_lines(organization_id, id);


--
-- Name: v4_contract_pricing_terms fk_v4_ctr_pt_ver_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_pricing_terms
    ADD CONSTRAINT fk_v4_ctr_pt_ver_tenant FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id);


--
-- Name: v4_document_versions fk_v4_doc_ver_document_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_versions
    ADD CONSTRAINT fk_v4_doc_ver_document_tenant FOREIGN KEY (organization_id, document_id) REFERENCES public.documents(organization_id, id);


--
-- Name: v4_findings fk_v4_finding_ctr_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT fk_v4_finding_ctr_tenant FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id);


--
-- Name: v4_findings fk_v4_finding_run_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT fk_v4_finding_run_tenant FOREIGN KEY (organization_id, evaluation_run_id) REFERENCES public.v4_evaluation_runs(organization_id, id);


--
-- Name: v4_findings fk_v4_finding_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT fk_v4_finding_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_group_memberships fk_v4_gm_group_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_group_memberships
    ADD CONSTRAINT fk_v4_gm_group_tenant FOREIGN KEY (organization_id, group_id) REFERENCES public.v4_platform_groups(organization_id, id);


--
-- Name: v4_group_memberships fk_v4_gm_user_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_group_memberships
    ADD CONSTRAINT fk_v4_gm_user_tenant FOREIGN KEY (organization_id, user_id) REFERENCES public.users(organization_id, id);


--
-- Name: v4_monitoring_alerts fk_v4_mon_alert_rule_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_alerts
    ADD CONSTRAINT fk_v4_mon_alert_rule_tenant FOREIGN KEY (organization_id, monitoring_rule_id) REFERENCES public.v4_monitoring_rules(organization_id, id);


--
-- Name: v4_obligation_versions fk_v4_obl_ver_ctrver_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT fk_v4_obl_ver_ctrver_tenant FOREIGN KEY (organization_id, contract_version_id) REFERENCES public.contract_versions(organization_id, id);


--
-- Name: v4_obligation_versions fk_v4_obl_ver_docver_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT fk_v4_obl_ver_docver_tenant FOREIGN KEY (organization_id, source_document_version_id) REFERENCES public.v4_document_versions(organization_id, id);


--
-- Name: v4_obligation_versions fk_v4_obl_ver_obl_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT fk_v4_obl_ver_obl_tenant FOREIGN KEY (organization_id, obligation_id) REFERENCES public.obligations(organization_id, id);


--
-- Name: v4_pm_plans fk_v4_pm_asset_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_pm_plans
    ADD CONSTRAINT fk_v4_pm_asset_tenant FOREIGN KEY (organization_id, asset_id) REFERENCES public.v4_maintenance_assets(organization_id, id);


--
-- Name: v4_pm_plans fk_v4_pm_ctr_line_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_pm_plans
    ADD CONSTRAINT fk_v4_pm_ctr_line_tenant FOREIGN KEY (organization_id, contract_line_id) REFERENCES public.v4_contract_lines(organization_id, id);


--
-- Name: v4_role_bindings fk_v4_rb_group_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_role_bindings
    ADD CONSTRAINT fk_v4_rb_group_tenant FOREIGN KEY (organization_id, group_id) REFERENCES public.v4_platform_groups(organization_id, id);


--
-- Name: v4_role_bindings fk_v4_rb_role_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_role_bindings
    ADD CONSTRAINT fk_v4_rb_role_tenant FOREIGN KEY (organization_id, role_id) REFERENCES public.v4_platform_roles(organization_id, id);


--
-- Name: v4_role_bindings fk_v4_rb_svc_acct_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_role_bindings
    ADD CONSTRAINT fk_v4_rb_svc_acct_tenant FOREIGN KEY (organization_id, service_account_id) REFERENCES public.v4_service_accounts(organization_id, id);


--
-- Name: v4_role_bindings fk_v4_rb_user_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_role_bindings
    ADD CONSTRAINT fk_v4_rb_user_tenant FOREIGN KEY (organization_id, user_id) REFERENCES public.users(organization_id, id);


--
-- Name: v4_risk_exposure_snapshots fk_v4_risk_exp_sanc_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_exposure_snapshots
    ADD CONSTRAINT fk_v4_risk_exp_sanc_tenant FOREIGN KEY (organization_id, screening_id) REFERENCES public.v4_sanctions_screenings(organization_id, id);


--
-- Name: v4_sanctions_screenings fk_v4_sanc_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_sanctions_screenings
    ADD CONSTRAINT fk_v4_sanc_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_site_calendars fk_v4_site_cal_plant_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_calendars
    ADD CONSTRAINT fk_v4_site_cal_plant_tenant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id);


--
-- Name: v4_site_holidays fk_v4_site_hol_cal_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_holidays
    ADD CONSTRAINT fk_v4_site_hol_cal_tenant FOREIGN KEY (organization_id, calendar_id) REFERENCES public.v4_site_calendars(organization_id, id);


--
-- Name: v4_spend_facts fk_v4_spend_corp_org_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_spend_facts
    ADD CONSTRAINT fk_v4_spend_corp_org_tenant FOREIGN KEY (organization_id, corporate_org_id) REFERENCES public.v4_corporate_organisations(organization_id, id);


--
-- Name: v4_spend_facts fk_v4_spend_ctr_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_spend_facts
    ADD CONSTRAINT fk_v4_spend_ctr_tenant FOREIGN KEY (organization_id, contract_id) REFERENCES public.contracts(organization_id, id);


--
-- Name: v4_spend_facts fk_v4_spend_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_spend_facts
    ADD CONSTRAINT fk_v4_spend_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_supplier_site_approvals fk_v4_sup_app_plant_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_site_approvals
    ADD CONSTRAINT fk_v4_sup_app_plant_tenant FOREIGN KEY (organization_id, plant_id) REFERENCES public.plants(organization_id, id);


--
-- Name: v4_supplier_site_approvals fk_v4_sup_app_site_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_site_approvals
    ADD CONSTRAINT fk_v4_sup_app_site_tenant FOREIGN KEY (organization_id, supplier_site_id) REFERENCES public.v4_supplier_sites(organization_id, id);


--
-- Name: v4_supplier_identifiers fk_v4_sup_id_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_identifiers
    ADD CONSTRAINT fk_v4_sup_id_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_supplier_legal_entities fk_v4_sup_le_group_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT fk_v4_sup_le_group_tenant FOREIGN KEY (organization_id, supplier_group_id) REFERENCES public.v4_supplier_groups(organization_id, id);


--
-- Name: v4_supplier_legal_entities fk_v4_sup_le_legacy_supplier_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT fk_v4_sup_le_legacy_supplier_tenant FOREIGN KEY (organization_id, legacy_supplier_id) REFERENCES public.suppliers(organization_id, id);


--
-- Name: v4_supplier_sites fk_v4_sup_site_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_sites
    ADD CONSTRAINT fk_v4_sup_site_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_warranty_claims fk_v4_warr_claim_sup_le_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_claims
    ADD CONSTRAINT fk_v4_warr_claim_sup_le_tenant FOREIGN KEY (organization_id, supplier_legal_entity_id) REFERENCES public.v4_supplier_legal_entities(organization_id, id);


--
-- Name: v4_warranty_claims fk_v4_warr_claim_term_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_claims
    ADD CONSTRAINT fk_v4_warr_claim_term_tenant FOREIGN KEY (organization_id, warranty_term_id) REFERENCES public.v4_warranty_terms(organization_id, id);


--
-- Name: v4_warranty_terms fk_v4_warr_line_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_terms
    ADD CONSTRAINT fk_v4_warr_line_tenant FOREIGN KEY (organization_id, contract_line_id) REFERENCES public.v4_contract_lines(organization_id, id);


--
-- Name: v4_work_order_task_results fk_v4_wotr_docver_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_task_results
    ADD CONSTRAINT fk_v4_wotr_docver_tenant FOREIGN KEY (organization_id, evidence_document_version_id) REFERENCES public.v4_document_versions(organization_id, id);


--
-- Name: v4_work_order_task_results fk_v4_wotr_pm_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_task_results
    ADD CONSTRAINT fk_v4_wotr_pm_tenant FOREIGN KEY (organization_id, pm_plan_id) REFERENCES public.v4_pm_plans(organization_id, id);


--
-- Name: v4_work_order_task_results fk_v4_wotr_wo_tenant; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_task_results
    ADD CONSTRAINT fk_v4_wotr_wo_tenant FOREIGN KEY (organization_id, work_order_id) REFERENCES public.service_work_orders(organization_id, id);


--
-- Name: goods_receipt_lines goods_receipt_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipt_lines
    ADD CONSTRAINT goods_receipt_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: goods_receipts goods_receipts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.goods_receipts
    ADD CONSTRAINT goods_receipts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: idempotency_keys idempotency_keys_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.idempotency_keys
    ADD CONSTRAINT idempotency_keys_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: ingestion_batches ingestion_batches_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_batches
    ADD CONSTRAINT ingestion_batches_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: ingestion_dead_letters ingestion_dead_letters_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_dead_letters
    ADD CONSTRAINT ingestion_dead_letters_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: ingestion_events ingestion_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_events
    ADD CONSTRAINT ingestion_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: ingestion_idempotency_receipts ingestion_idempotency_receipts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_idempotency_receipts
    ADD CONSTRAINT ingestion_idempotency_receipts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: ingestion_job_attempts ingestion_job_attempts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_job_attempts
    ADD CONSTRAINT ingestion_job_attempts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: ingestion_jobs ingestion_jobs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.ingestion_jobs
    ADD CONSTRAINT ingestion_jobs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: legal_entities legal_entities_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.legal_entities
    ADD CONSTRAINT legal_entities_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: non_conformance_reports non_conformance_reports_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.non_conformance_reports
    ADD CONSTRAINT non_conformance_reports_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: obligation_state_transitions obligation_state_transitions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligation_state_transitions
    ADD CONSTRAINT obligation_state_transitions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: obligations obligations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.obligations
    ADD CONSTRAINT obligations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: organization_settings organization_settings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.organization_settings
    ADD CONSTRAINT organization_settings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: payment_references payment_references_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.payment_references
    ADD CONSTRAINT payment_references_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: plants plants_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.plants
    ADD CONSTRAINT plants_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: purchase_order_lines purchase_order_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_order_lines
    ADD CONSTRAINT purchase_order_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: purchase_orders purchase_orders_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.purchase_orders
    ADD CONSTRAINT purchase_orders_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: quality_inspections quality_inspections_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quality_inspections
    ADD CONSTRAINT quality_inspections_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: quarantined_records quarantined_records_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.quarantined_records
    ADD CONSTRAINT quarantined_records_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: recovery_claims recovery_claims_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.recovery_claims
    ADD CONSTRAINT recovery_claims_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: revoked_tokens revoked_tokens_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.revoked_tokens
    ADD CONSTRAINT revoked_tokens_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_entry_lines service_entry_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_lines
    ADD CONSTRAINT service_entry_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_entry_sheets service_entry_sheets_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_entry_sheets
    ADD CONSTRAINT service_entry_sheets_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_incidents service_incidents_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_incidents
    ADD CONSTRAINT service_incidents_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_milestones service_milestones_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_milestones
    ADD CONSTRAINT service_milestones_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_rate_cards service_rate_cards_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_rate_cards
    ADD CONSTRAINT service_rate_cards_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_sla_definitions service_sla_definitions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_definitions
    ADD CONSTRAINT service_sla_definitions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_sla_measurements service_sla_measurements_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_sla_measurements
    ADD CONSTRAINT service_sla_measurements_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_timesheets service_timesheets_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_timesheets
    ADD CONSTRAINT service_timesheets_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: service_work_orders service_work_orders_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.service_work_orders
    ADD CONSTRAINT service_work_orders_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: source_retrieval_audit source_retrieval_audit_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_retrieval_audit
    ADD CONSTRAINT source_retrieval_audit_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: source_sync_checkpoints source_sync_checkpoints_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_sync_checkpoints
    ADD CONSTRAINT source_sync_checkpoints_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: source_systems source_systems_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.source_systems
    ADD CONSTRAINT source_systems_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: supplier_email_messages supplier_email_messages_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_email_messages
    ADD CONSTRAINT supplier_email_messages_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: supplier_invoice_lines supplier_invoice_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoice_lines
    ADD CONSTRAINT supplier_invoice_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: supplier_invoices supplier_invoices_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.supplier_invoices
    ADD CONSTRAINT supplier_invoices_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: suppliers suppliers_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.suppliers
    ADD CONSTRAINT suppliers_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: transactions transactions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.transactions
    ADD CONSTRAINT transactions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: users users_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id) ON DELETE RESTRICT;


--
-- Name: v4_amendment_approvals v4_amendment_approvals_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_approvals
    ADD CONSTRAINT v4_amendment_approvals_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_amendment_changes v4_amendment_changes_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_changes
    ADD CONSTRAINT v4_amendment_changes_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_amendment_signatories v4_amendment_signatories_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_amendment_signatories
    ADD CONSTRAINT v4_amendment_signatories_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_approval_matrices v4_approval_matrices_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_approval_matrices
    ADD CONSTRAINT v4_approval_matrices_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_approval_matrices v4_approval_matrices_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_approval_matrices
    ADD CONSTRAINT v4_approval_matrices_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_beneficial_ownership_links v4_beneficial_ownership_links_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_beneficial_ownership_links
    ADD CONSTRAINT v4_beneficial_ownership_links_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_business_units v4_business_units_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_business_units
    ADD CONSTRAINT v4_business_units_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_case_findings v4_case_findings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_findings
    ADD CONSTRAINT v4_case_findings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_case_sla_events v4_case_sla_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_sla_events
    ADD CONSTRAINT v4_case_sla_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_case_sla_policies v4_case_sla_policies_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_sla_policies
    ADD CONSTRAINT v4_case_sla_policies_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_case_tasks v4_case_tasks_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_case_tasks
    ADD CONSTRAINT v4_case_tasks_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_commercial_schedules v4_commercial_schedules_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_commercial_schedules
    ADD CONSTRAINT v4_commercial_schedules_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_commodities v4_commodities_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_commodities
    ADD CONSTRAINT v4_commodities_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_communication_channels v4_communication_channels_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_channels
    ADD CONSTRAINT v4_communication_channels_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_communication_consents v4_communication_consents_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_consents
    ADD CONSTRAINT v4_communication_consents_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_communication_delivery_events v4_communication_delivery_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_delivery_events
    ADD CONSTRAINT v4_communication_delivery_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_communication_messages v4_communication_messages_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_messages
    ADD CONSTRAINT v4_communication_messages_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_communication_templates v4_communication_templates_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_templates
    ADD CONSTRAINT v4_communication_templates_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_communication_threads v4_communication_threads_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_communication_threads
    ADD CONSTRAINT v4_communication_threads_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_configuration_approvals v4_configuration_approvals_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_configuration_approvals
    ADD CONSTRAINT v4_configuration_approvals_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_configuration_sets v4_configuration_sets_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_configuration_sets
    ADD CONSTRAINT v4_configuration_sets_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_connector_mappings v4_connector_mappings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_connector_mappings
    ADD CONSTRAINT v4_connector_mappings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_delivery_terms v4_contract_delivery_terms_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_delivery_terms
    ADD CONSTRAINT v4_contract_delivery_terms_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_events v4_contract_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_events
    ADD CONSTRAINT v4_contract_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_line_scopes v4_contract_line_scopes_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_line_scopes
    ADD CONSTRAINT v4_contract_line_scopes_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_lines v4_contract_lines_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT v4_contract_lines_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_contract_lines v4_contract_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT v4_contract_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_lines v4_contract_lines_uom_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_lines
    ADD CONSTRAINT v4_contract_lines_uom_code_fkey FOREIGN KEY (uom_code) REFERENCES public.v4_ref_units_of_measure(code);


--
-- Name: v4_contract_obligation_refs v4_contract_obligation_refs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_obligation_refs
    ADD CONSTRAINT v4_contract_obligation_refs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_parties v4_contract_parties_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_parties
    ADD CONSTRAINT v4_contract_parties_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_payment_terms v4_contract_payment_terms_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_payment_terms
    ADD CONSTRAINT v4_contract_payment_terms_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_price_components v4_contract_price_components_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_price_components
    ADD CONSTRAINT v4_contract_price_components_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_pricing_terms v4_contract_pricing_terms_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_pricing_terms
    ADD CONSTRAINT v4_contract_pricing_terms_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_contract_pricing_terms v4_contract_pricing_terms_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_pricing_terms
    ADD CONSTRAINT v4_contract_pricing_terms_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_quality_terms v4_contract_quality_terms_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_quality_terms
    ADD CONSTRAINT v4_contract_quality_terms_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_relationships v4_contract_relationships_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_relationships
    ADD CONSTRAINT v4_contract_relationships_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_renewal_options v4_contract_renewal_options_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_renewal_options
    ADD CONSTRAINT v4_contract_renewal_options_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_contract_scopes v4_contract_scopes_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_contract_scopes
    ADD CONSTRAINT v4_contract_scopes_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_corporate_organisations v4_corporate_organisations_country_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT v4_corporate_organisations_country_code_fkey FOREIGN KEY (country_code) REFERENCES public.v4_ref_countries(code);


--
-- Name: v4_corporate_organisations v4_corporate_organisations_default_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT v4_corporate_organisations_default_currency_code_fkey FOREIGN KEY (default_currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_corporate_organisations v4_corporate_organisations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corporate_organisations
    ADD CONSTRAINT v4_corporate_organisations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_corrective_action_items v4_corrective_action_items_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_action_items
    ADD CONSTRAINT v4_corrective_action_items_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_corrective_action_plans v4_corrective_action_plans_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_action_plans
    ADD CONSTRAINT v4_corrective_action_plans_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_corrective_actions v4_corrective_actions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_corrective_actions
    ADD CONSTRAINT v4_corrective_actions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_cost_allocations v4_cost_allocations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_cost_allocations
    ADD CONSTRAINT v4_cost_allocations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_cost_centres v4_cost_centres_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_cost_centres
    ADD CONSTRAINT v4_cost_centres_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_credit_applications v4_credit_applications_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_applications
    ADD CONSTRAINT v4_credit_applications_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_credit_debit_note_lines v4_credit_debit_note_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_debit_note_lines
    ADD CONSTRAINT v4_credit_debit_note_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_credit_entitlements v4_credit_entitlements_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT v4_credit_entitlements_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_credit_entitlements v4_credit_entitlements_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_entitlements
    ADD CONSTRAINT v4_credit_entitlements_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_credit_recovery_events v4_credit_recovery_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_credit_recovery_events
    ADD CONSTRAINT v4_credit_recovery_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_customs_valuations v4_customs_valuations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_customs_valuations
    ADD CONSTRAINT v4_customs_valuations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_data_lineage_edges v4_data_lineage_edges_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_data_lineage_edges
    ADD CONSTRAINT v4_data_lineage_edges_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_data_quality_issues v4_data_quality_issues_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_data_quality_issues
    ADD CONSTRAINT v4_data_quality_issues_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_delivery_events v4_delivery_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_delivery_events
    ADD CONSTRAINT v4_delivery_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_document_access_policies v4_document_access_policies_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_access_policies
    ADD CONSTRAINT v4_document_access_policies_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_document_processing_issues v4_document_processing_issues_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_processing_issues
    ADD CONSTRAINT v4_document_processing_issues_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_document_relations v4_document_relations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_relations
    ADD CONSTRAINT v4_document_relations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_document_sections v4_document_sections_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_sections
    ADD CONSTRAINT v4_document_sections_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_document_versions v4_document_versions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_document_versions
    ADD CONSTRAINT v4_document_versions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_downtime_events v4_downtime_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_downtime_events
    ADD CONSTRAINT v4_downtime_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evaluation_runs v4_evaluation_runs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_runs
    ADD CONSTRAINT v4_evaluation_runs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evaluation_targets v4_evaluation_targets_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evaluation_targets
    ADD CONSTRAINT v4_evaluation_targets_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evidence_assessments v4_evidence_assessments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_assessments
    ADD CONSTRAINT v4_evidence_assessments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evidence_conflicts v4_evidence_conflicts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_conflicts
    ADD CONSTRAINT v4_evidence_conflicts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evidence_provenance_events v4_evidence_provenance_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_provenance_events
    ADD CONSTRAINT v4_evidence_provenance_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evidence_requirements v4_evidence_requirements_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_requirements
    ADD CONSTRAINT v4_evidence_requirements_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_evidence_versions v4_evidence_versions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_evidence_versions
    ADD CONSTRAINT v4_evidence_versions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_financial_adjustments v4_financial_adjustments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_financial_adjustments
    ADD CONSTRAINT v4_financial_adjustments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_finding_evidence_links v4_finding_evidence_links_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_finding_evidence_links
    ADD CONSTRAINT v4_finding_evidence_links_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_findings v4_findings_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT v4_findings_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_findings v4_findings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_findings
    ADD CONSTRAINT v4_findings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_functional_locations v4_functional_locations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_functional_locations
    ADD CONSTRAINT v4_functional_locations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_fx_calculations v4_fx_calculations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_calculations
    ADD CONSTRAINT v4_fx_calculations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_fx_rate_sets v4_fx_rate_sets_base_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_rate_sets
    ADD CONSTRAINT v4_fx_rate_sets_base_currency_code_fkey FOREIGN KEY (base_currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_fx_rate_sets v4_fx_rate_sets_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_rate_sets
    ADD CONSTRAINT v4_fx_rate_sets_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_fx_rate_sets v4_fx_rate_sets_quote_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_fx_rate_sets
    ADD CONSTRAINT v4_fx_rate_sets_quote_currency_code_fkey FOREIGN KEY (quote_currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_geographies v4_geographies_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_geographies
    ADD CONSTRAINT v4_geographies_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_goods_catalog_items v4_goods_catalog_items_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_goods_catalog_items
    ADD CONSTRAINT v4_goods_catalog_items_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_group_memberships v4_group_memberships_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_group_memberships
    ADD CONSTRAINT v4_group_memberships_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_identity_merge_candidates v4_identity_merge_candidates_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_identity_merge_candidates
    ADD CONSTRAINT v4_identity_merge_candidates_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_identity_merge_events v4_identity_merge_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_identity_merge_events
    ADD CONSTRAINT v4_identity_merge_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_impact_assessments v4_impact_assessments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_impact_assessments
    ADD CONSTRAINT v4_impact_assessments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_indexation_rules v4_indexation_rules_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_indexation_rules
    ADD CONSTRAINT v4_indexation_rules_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_inspection_measurements v4_inspection_measurements_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_inspection_measurements
    ADD CONSTRAINT v4_inspection_measurements_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_inspection_plans v4_inspection_plans_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_inspection_plans
    ADD CONSTRAINT v4_inspection_plans_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_invoice_holds v4_invoice_holds_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_invoice_holds
    ADD CONSTRAINT v4_invoice_holds_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_invoice_tax_lines v4_invoice_tax_lines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_invoice_tax_lines
    ADD CONSTRAINT v4_invoice_tax_lines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_kpi_definitions v4_kpi_definitions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_kpi_definitions
    ADD CONSTRAINT v4_kpi_definitions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_legal_holds v4_legal_holds_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_legal_holds
    ADD CONSTRAINT v4_legal_holds_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_maintenance_acceptances v4_maintenance_acceptances_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_acceptances
    ADD CONSTRAINT v4_maintenance_acceptances_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_maintenance_assets v4_maintenance_assets_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_assets
    ADD CONSTRAINT v4_maintenance_assets_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_maintenance_plan_tasks v4_maintenance_plan_tasks_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_maintenance_plan_tasks
    ADD CONSTRAINT v4_maintenance_plan_tasks_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_metric_snapshots v4_metric_snapshots_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_metric_snapshots
    ADD CONSTRAINT v4_metric_snapshots_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_monitoring_alerts v4_monitoring_alerts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_alerts
    ADD CONSTRAINT v4_monitoring_alerts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_monitoring_events v4_monitoring_events_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_events
    ADD CONSTRAINT v4_monitoring_events_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_monitoring_rules v4_monitoring_rules_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_rules
    ADD CONSTRAINT v4_monitoring_rules_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_monitoring_subscriptions v4_monitoring_subscriptions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_monitoring_subscriptions
    ADD CONSTRAINT v4_monitoring_subscriptions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_applicability_instances v4_obligation_applicability_instances_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_applicability_instances
    ADD CONSTRAINT v4_obligation_applicability_instances_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_deadline_instances v4_obligation_deadline_instances_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_deadline_instances
    ADD CONSTRAINT v4_obligation_deadline_instances_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_deadlines v4_obligation_deadlines_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_deadlines
    ADD CONSTRAINT v4_obligation_deadlines_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_dependencies v4_obligation_dependencies_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_dependencies
    ADD CONSTRAINT v4_obligation_dependencies_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_evidence_requirements v4_obligation_evidence_requirements_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_evidence_requirements
    ADD CONSTRAINT v4_obligation_evidence_requirements_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_scopes v4_obligation_scopes_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_scopes
    ADD CONSTRAINT v4_obligation_scopes_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_source_links v4_obligation_source_links_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_source_links
    ADD CONSTRAINT v4_obligation_source_links_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_triggers v4_obligation_triggers_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_triggers
    ADD CONSTRAINT v4_obligation_triggers_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_types v4_obligation_types_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_types
    ADD CONSTRAINT v4_obligation_types_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_obligation_versions v4_obligation_versions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_obligation_versions
    ADD CONSTRAINT v4_obligation_versions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_organisation_site_assignments v4_organisation_site_assignments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_organisation_site_assignments
    ADD CONSTRAINT v4_organisation_site_assignments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_origin_determinations v4_origin_determinations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_origin_determinations
    ADD CONSTRAINT v4_origin_determinations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_part_supplier_qualifications v4_part_supplier_qualifications_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_part_supplier_qualifications
    ADD CONSTRAINT v4_part_supplier_qualifications_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_platform_groups v4_platform_groups_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_groups
    ADD CONSTRAINT v4_platform_groups_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_platform_permissions v4_platform_permissions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_permissions
    ADD CONSTRAINT v4_platform_permissions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_platform_roles v4_platform_roles_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_platform_roles
    ADD CONSTRAINT v4_platform_roles_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_pm_plans v4_pm_plans_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_pm_plans
    ADD CONSTRAINT v4_pm_plans_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_procurement_categories v4_procurement_categories_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_procurement_categories
    ADD CONSTRAINT v4_procurement_categories_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_product_programs v4_product_programs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_product_programs
    ADD CONSTRAINT v4_product_programs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_purchase_order_change_orders v4_purchase_order_change_orders_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_order_change_orders
    ADD CONSTRAINT v4_purchase_order_change_orders_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_purchase_order_schedules v4_purchase_order_schedules_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_order_schedules
    ADD CONSTRAINT v4_purchase_order_schedules_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_purchase_requisitions v4_purchase_requisitions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_purchase_requisitions
    ADD CONSTRAINT v4_purchase_requisitions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_quality_certificates v4_quality_certificates_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_quality_certificates
    ADD CONSTRAINT v4_quality_certificates_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_quality_profiles v4_quality_profiles_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_quality_profiles
    ADD CONSTRAINT v4_quality_profiles_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_rebate_programs v4_rebate_programs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_rebate_programs
    ADD CONSTRAINT v4_rebate_programs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_renewal_notice_calendars v4_renewal_notice_calendars_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_renewal_notice_calendars
    ADD CONSTRAINT v4_renewal_notice_calendars_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_replacement_commercial_links v4_replacement_commercial_links_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_commercial_links
    ADD CONSTRAINT v4_replacement_commercial_links_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_replacement_receipts v4_replacement_receipts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_receipts
    ADD CONSTRAINT v4_replacement_receipts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_replacement_requests v4_replacement_requests_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_replacement_requests
    ADD CONSTRAINT v4_replacement_requests_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_report_definitions v4_report_definitions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_report_definitions
    ADD CONSTRAINT v4_report_definitions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_report_runs v4_report_runs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_report_runs
    ADD CONSTRAINT v4_report_runs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_retention_policies v4_retention_policies_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_retention_policies
    ADD CONSTRAINT v4_retention_policies_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_returns_and_rejections v4_returns_and_rejections_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_returns_and_rejections
    ADD CONSTRAINT v4_returns_and_rejections_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_risk_assessments v4_risk_assessments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_assessments
    ADD CONSTRAINT v4_risk_assessments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_risk_exposure_snapshots v4_risk_exposure_snapshots_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_exposure_snapshots
    ADD CONSTRAINT v4_risk_exposure_snapshots_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_risk_exposure_snapshots v4_risk_exposure_snapshots_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_exposure_snapshots
    ADD CONSTRAINT v4_risk_exposure_snapshots_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_risk_indicators v4_risk_indicators_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_risk_indicators
    ADD CONSTRAINT v4_risk_indicators_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_role_bindings v4_role_bindings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_role_bindings
    ADD CONSTRAINT v4_role_bindings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_rule_versions v4_rule_versions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_rule_versions
    ADD CONSTRAINT v4_rule_versions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_sanctions_screenings v4_sanctions_screenings_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_sanctions_screenings
    ADD CONSTRAINT v4_sanctions_screenings_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_scenario_definitions v4_scenario_definitions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_scenario_definitions
    ADD CONSTRAINT v4_scenario_definitions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_scenario_runs v4_scenario_runs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_scenario_runs
    ADD CONSTRAINT v4_scenario_runs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_screening_reviews v4_screening_reviews_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_reviews
    ADD CONSTRAINT v4_screening_reviews_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_screening_runs v4_screening_runs_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_runs
    ADD CONSTRAINT v4_screening_runs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_screening_sources v4_screening_sources_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_sources
    ADD CONSTRAINT v4_screening_sources_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_screening_subjects v4_screening_subjects_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_screening_subjects
    ADD CONSTRAINT v4_screening_subjects_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_service_accounts v4_service_accounts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_accounts
    ADD CONSTRAINT v4_service_accounts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_service_catalog_items v4_service_catalog_items_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_service_catalog_items
    ADD CONSTRAINT v4_service_catalog_items_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_site_addresses v4_site_addresses_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_addresses
    ADD CONSTRAINT v4_site_addresses_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_site_calendars v4_site_calendars_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_calendars
    ADD CONSTRAINT v4_site_calendars_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_site_holidays v4_site_holidays_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_holidays
    ADD CONSTRAINT v4_site_holidays_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_site_relationships v4_site_relationships_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_site_relationships
    ADD CONSTRAINT v4_site_relationships_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_source_objects v4_source_objects_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_source_objects
    ADD CONSTRAINT v4_source_objects_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_source_record_versions v4_source_record_versions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_source_record_versions
    ADD CONSTRAINT v4_source_record_versions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_spend_facts v4_spend_facts_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_spend_facts
    ADD CONSTRAINT v4_spend_facts_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_spend_facts v4_spend_facts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_spend_facts
    ADD CONSTRAINT v4_spend_facts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_addresses v4_supplier_addresses_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_addresses
    ADD CONSTRAINT v4_supplier_addresses_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_buyer_relationships v4_supplier_buyer_relationships_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_buyer_relationships
    ADD CONSTRAINT v4_supplier_buyer_relationships_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_capabilities v4_supplier_capabilities_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_capabilities
    ADD CONSTRAINT v4_supplier_capabilities_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_categories v4_supplier_categories_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_categories
    ADD CONSTRAINT v4_supplier_categories_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_category_assignments v4_supplier_category_assignments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_category_assignments
    ADD CONSTRAINT v4_supplier_category_assignments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_certifications v4_supplier_certifications_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_certifications
    ADD CONSTRAINT v4_supplier_certifications_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_contacts v4_supplier_contacts_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_contacts
    ADD CONSTRAINT v4_supplier_contacts_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_financial_profiles v4_supplier_financial_profiles_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_financial_profiles
    ADD CONSTRAINT v4_supplier_financial_profiles_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_groups v4_supplier_groups_headquarters_country_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_groups
    ADD CONSTRAINT v4_supplier_groups_headquarters_country_code_fkey FOREIGN KEY (headquarters_country_code) REFERENCES public.v4_ref_countries(code);


--
-- Name: v4_supplier_groups v4_supplier_groups_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_groups
    ADD CONSTRAINT v4_supplier_groups_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_identifiers v4_supplier_identifiers_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_identifiers
    ADD CONSTRAINT v4_supplier_identifiers_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_legal_entities v4_supplier_legal_entities_country_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT v4_supplier_legal_entities_country_code_fkey FOREIGN KEY (country_code) REFERENCES public.v4_ref_countries(code);


--
-- Name: v4_supplier_legal_entities v4_supplier_legal_entities_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_legal_entities
    ADD CONSTRAINT v4_supplier_legal_entities_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_relationships v4_supplier_relationships_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_relationships
    ADD CONSTRAINT v4_supplier_relationships_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_responses v4_supplier_responses_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_responses
    ADD CONSTRAINT v4_supplier_responses_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_risk_profiles v4_supplier_risk_profiles_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_risk_profiles
    ADD CONSTRAINT v4_supplier_risk_profiles_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_scorecards v4_supplier_scorecards_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_scorecards
    ADD CONSTRAINT v4_supplier_scorecards_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_site_approvals v4_supplier_site_approvals_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_site_approvals
    ADD CONSTRAINT v4_supplier_site_approvals_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_sites v4_supplier_sites_country_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_sites
    ADD CONSTRAINT v4_supplier_sites_country_code_fkey FOREIGN KEY (country_code) REFERENCES public.v4_ref_countries(code);


--
-- Name: v4_supplier_sites v4_supplier_sites_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_sites
    ADD CONSTRAINT v4_supplier_sites_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_supplier_status_history v4_supplier_status_history_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_supplier_status_history
    ADD CONSTRAINT v4_supplier_status_history_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_tariff_measures v4_tariff_measures_destination_country_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tariff_measures
    ADD CONSTRAINT v4_tariff_measures_destination_country_code_fkey FOREIGN KEY (destination_country_code) REFERENCES public.v4_ref_countries(code);


--
-- Name: v4_tariff_measures v4_tariff_measures_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tariff_measures
    ADD CONSTRAINT v4_tariff_measures_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_tariff_measures v4_tariff_measures_origin_country_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tariff_measures
    ADD CONSTRAINT v4_tariff_measures_origin_country_code_fkey FOREIGN KEY (origin_country_code) REFERENCES public.v4_ref_countries(code);


--
-- Name: v4_tenant_regions v4_tenant_regions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenant_regions
    ADD CONSTRAINT v4_tenant_regions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_tenants v4_tenants_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tenants
    ADD CONSTRAINT v4_tenants_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_tolerance_profiles v4_tolerance_profiles_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tolerance_profiles
    ADD CONSTRAINT v4_tolerance_profiles_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_tolerance_profiles v4_tolerance_profiles_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_tolerance_profiles
    ADD CONSTRAINT v4_tolerance_profiles_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_trade_assessments v4_trade_assessments_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_assessments
    ADD CONSTRAINT v4_trade_assessments_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_trade_classifications v4_trade_classifications_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_classifications
    ADD CONSTRAINT v4_trade_classifications_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_trade_cost_components v4_trade_cost_components_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_cost_components
    ADD CONSTRAINT v4_trade_cost_components_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_trade_entries v4_trade_entries_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_entries
    ADD CONSTRAINT v4_trade_entries_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_trade_rule_sources v4_trade_rule_sources_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_trade_rule_sources
    ADD CONSTRAINT v4_trade_rule_sources_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_units_of_measure v4_units_of_measure_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_units_of_measure
    ADD CONSTRAINT v4_units_of_measure_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_uom_conversions v4_uom_conversions_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_uom_conversions
    ADD CONSTRAINT v4_uom_conversions_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_warranty_claims v4_warranty_claims_currency_code_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_claims
    ADD CONSTRAINT v4_warranty_claims_currency_code_fkey FOREIGN KEY (currency_code) REFERENCES public.v4_ref_currencies(code);


--
-- Name: v4_warranty_claims v4_warranty_claims_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_claims
    ADD CONSTRAINT v4_warranty_claims_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_warranty_terms v4_warranty_terms_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_warranty_terms
    ADD CONSTRAINT v4_warranty_terms_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_work_order_operations v4_work_order_operations_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_operations
    ADD CONSTRAINT v4_work_order_operations_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: v4_work_order_task_results v4_work_order_task_results_organization_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.v4_work_order_task_results
    ADD CONSTRAINT v4_work_order_task_results_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id);


--
-- Name: approval_workflows; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.approval_workflows ENABLE ROW LEVEL SECURITY;

--
-- Name: assurance_cases; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.assurance_cases ENABLE ROW LEVEL SECURITY;

--
-- Name: assurance_checks; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.assurance_checks ENABLE ROW LEVEL SECURITY;

--
-- Name: assurance_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.assurance_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: audit_logs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

--
-- Name: contract_amendments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.contract_amendments ENABLE ROW LEVEL SECURITY;

--
-- Name: contract_authority_resolutions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.contract_authority_resolutions ENABLE ROW LEVEL SECURITY;

--
-- Name: contract_clauses; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.contract_clauses ENABLE ROW LEVEL SECURITY;

--
-- Name: contract_conflicts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.contract_conflicts ENABLE ROW LEVEL SECURITY;

--
-- Name: contract_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.contract_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: contracts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.contracts ENABLE ROW LEVEL SECURITY;

--
-- Name: correlation_links; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.correlation_links ENABLE ROW LEVEL SECURITY;

--
-- Name: cross_source_correlation_audit; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cross_source_correlation_audit ENABLE ROW LEVEL SECURITY;

--
-- Name: cross_source_correlation_history; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cross_source_correlation_history ENABLE ROW LEVEL SECURITY;

--
-- Name: cross_source_correlations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.cross_source_correlations ENABLE ROW LEVEL SECURITY;

--
-- Name: document_extracted_facts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.document_extracted_facts ENABLE ROW LEVEL SECURITY;

--
-- Name: document_extraction_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.document_extraction_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: document_fact_corrections; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.document_fact_corrections ENABLE ROW LEVEL SECURITY;

--
-- Name: document_obligation_candidates; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.document_obligation_candidates ENABLE ROW LEVEL SECURITY;

--
-- Name: document_review_decisions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.document_review_decisions ENABLE ROW LEVEL SECURITY;

--
-- Name: documents; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;

--
-- Name: email_attachments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.email_attachments ENABLE ROW LEVEL SECURITY;

--
-- Name: evidence_items; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.evidence_items ENABLE ROW LEVEL SECURITY;

--
-- Name: external_entity_mappings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.external_entity_mappings ENABLE ROW LEVEL SECURITY;

--
-- Name: external_master_mappings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.external_master_mappings ENABLE ROW LEVEL SECURITY;

--
-- Name: goods_receipt_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.goods_receipt_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: goods_receipts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.goods_receipts ENABLE ROW LEVEL SECURITY;

--
-- Name: idempotency_keys; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.idempotency_keys ENABLE ROW LEVEL SECURITY;

--
-- Name: ingestion_batches; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ingestion_batches ENABLE ROW LEVEL SECURITY;

--
-- Name: ingestion_dead_letters; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ingestion_dead_letters ENABLE ROW LEVEL SECURITY;

--
-- Name: ingestion_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ingestion_events ENABLE ROW LEVEL SECURITY;

--
-- Name: ingestion_idempotency_receipts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ingestion_idempotency_receipts ENABLE ROW LEVEL SECURITY;

--
-- Name: ingestion_job_attempts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ingestion_job_attempts ENABLE ROW LEVEL SECURITY;

--
-- Name: ingestion_jobs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.ingestion_jobs ENABLE ROW LEVEL SECURITY;

--
-- Name: legal_entities; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.legal_entities ENABLE ROW LEVEL SECURITY;

--
-- Name: non_conformance_reports; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.non_conformance_reports ENABLE ROW LEVEL SECURITY;

--
-- Name: obligation_state_transitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.obligation_state_transitions ENABLE ROW LEVEL SECURITY;

--
-- Name: obligations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.obligations ENABLE ROW LEVEL SECURITY;

--
-- Name: organization_settings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.organization_settings ENABLE ROW LEVEL SECURITY;

--
-- Name: payment_references; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.payment_references ENABLE ROW LEVEL SECURITY;

--
-- Name: plants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.plants ENABLE ROW LEVEL SECURITY;

--
-- Name: purchase_order_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.purchase_order_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: purchase_orders; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.purchase_orders ENABLE ROW LEVEL SECURITY;

--
-- Name: quality_inspections; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.quality_inspections ENABLE ROW LEVEL SECURITY;

--
-- Name: quarantined_records; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.quarantined_records ENABLE ROW LEVEL SECURITY;

--
-- Name: recovery_claims; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.recovery_claims ENABLE ROW LEVEL SECURITY;

--
-- Name: revoked_tokens; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.revoked_tokens ENABLE ROW LEVEL SECURITY;

--
-- Name: service_entry_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_entry_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: service_entry_sheets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_entry_sheets ENABLE ROW LEVEL SECURITY;

--
-- Name: service_incidents; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_incidents ENABLE ROW LEVEL SECURITY;

--
-- Name: service_milestones; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_milestones ENABLE ROW LEVEL SECURITY;

--
-- Name: service_rate_cards; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_rate_cards ENABLE ROW LEVEL SECURITY;

--
-- Name: service_sla_definitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_sla_definitions ENABLE ROW LEVEL SECURITY;

--
-- Name: service_sla_measurements; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_sla_measurements ENABLE ROW LEVEL SECURITY;

--
-- Name: service_timesheets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_timesheets ENABLE ROW LEVEL SECURITY;

--
-- Name: service_work_orders; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.service_work_orders ENABLE ROW LEVEL SECURITY;

--
-- Name: source_retrieval_audit; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.source_retrieval_audit ENABLE ROW LEVEL SECURITY;

--
-- Name: source_sync_checkpoints; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.source_sync_checkpoints ENABLE ROW LEVEL SECURITY;

--
-- Name: source_systems; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.source_systems ENABLE ROW LEVEL SECURITY;

--
-- Name: supplier_email_messages; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.supplier_email_messages ENABLE ROW LEVEL SECURITY;

--
-- Name: supplier_invoice_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.supplier_invoice_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: supplier_invoices; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.supplier_invoices ENABLE ROW LEVEL SECURITY;

--
-- Name: suppliers; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.suppliers ENABLE ROW LEVEL SECURITY;

--
-- Name: approval_workflows tenant_isolation_approval_workflows; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_approval_workflows ON public.approval_workflows USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: assurance_cases tenant_isolation_assurance_cases; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_assurance_cases ON public.assurance_cases USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: assurance_checks tenant_isolation_assurance_checks; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_assurance_checks ON public.assurance_checks USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: assurance_runs tenant_isolation_assurance_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_assurance_runs ON public.assurance_runs USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: audit_logs tenant_isolation_audit_logs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_audit_logs ON public.audit_logs USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: contract_amendments tenant_isolation_contract_amendments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_contract_amendments ON public.contract_amendments USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: contract_authority_resolutions tenant_isolation_contract_authority_resolutions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_contract_authority_resolutions ON public.contract_authority_resolutions USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: contract_clauses tenant_isolation_contract_clauses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_contract_clauses ON public.contract_clauses USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: contract_conflicts tenant_isolation_contract_conflicts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_contract_conflicts ON public.contract_conflicts USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: contract_versions tenant_isolation_contract_versions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_contract_versions ON public.contract_versions USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: contracts tenant_isolation_contracts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_contracts ON public.contracts USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: correlation_links tenant_isolation_correlation_links; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_correlation_links ON public.correlation_links USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: cross_source_correlation_audit tenant_isolation_cross_source_correlation_audit; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_cross_source_correlation_audit ON public.cross_source_correlation_audit USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: cross_source_correlation_history tenant_isolation_cross_source_correlation_history; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_cross_source_correlation_history ON public.cross_source_correlation_history USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: cross_source_correlations tenant_isolation_cross_source_correlations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_cross_source_correlations ON public.cross_source_correlations USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: document_extracted_facts tenant_isolation_document_extracted_facts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_document_extracted_facts ON public.document_extracted_facts USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: document_extraction_runs tenant_isolation_document_extraction_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_document_extraction_runs ON public.document_extraction_runs USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: document_fact_corrections tenant_isolation_document_fact_corrections; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_document_fact_corrections ON public.document_fact_corrections USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: document_obligation_candidates tenant_isolation_document_obligation_candidates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_document_obligation_candidates ON public.document_obligation_candidates USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: document_review_decisions tenant_isolation_document_review_decisions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_document_review_decisions ON public.document_review_decisions USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: documents tenant_isolation_documents; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_documents ON public.documents USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: email_attachments tenant_isolation_email_attachments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_email_attachments ON public.email_attachments USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: evidence_items tenant_isolation_evidence_items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_evidence_items ON public.evidence_items USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: external_entity_mappings tenant_isolation_external_entity_mappings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_external_entity_mappings ON public.external_entity_mappings USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: external_master_mappings tenant_isolation_external_master_mappings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_external_master_mappings ON public.external_master_mappings USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: goods_receipt_lines tenant_isolation_goods_receipt_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_goods_receipt_lines ON public.goods_receipt_lines USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: goods_receipts tenant_isolation_goods_receipts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_goods_receipts ON public.goods_receipts USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: idempotency_keys tenant_isolation_idempotency_keys; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_idempotency_keys ON public.idempotency_keys USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: ingestion_batches tenant_isolation_ingestion_batches; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_ingestion_batches ON public.ingestion_batches USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: ingestion_dead_letters tenant_isolation_ingestion_dead_letters; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_ingestion_dead_letters ON public.ingestion_dead_letters USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: ingestion_events tenant_isolation_ingestion_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_ingestion_events ON public.ingestion_events USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: ingestion_idempotency_receipts tenant_isolation_ingestion_idempotency_receipts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_ingestion_idempotency_receipts ON public.ingestion_idempotency_receipts USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: ingestion_job_attempts tenant_isolation_ingestion_job_attempts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_ingestion_job_attempts ON public.ingestion_job_attempts USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: ingestion_jobs tenant_isolation_ingestion_jobs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_ingestion_jobs ON public.ingestion_jobs USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: legal_entities tenant_isolation_legal_entities; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_legal_entities ON public.legal_entities USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: non_conformance_reports tenant_isolation_non_conformance_reports; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_non_conformance_reports ON public.non_conformance_reports USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: obligation_state_transitions tenant_isolation_obligation_state_transitions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_obligation_state_transitions ON public.obligation_state_transitions USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: obligations tenant_isolation_obligations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_obligations ON public.obligations USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: organization_settings tenant_isolation_organization_settings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_organization_settings ON public.organization_settings USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: payment_references tenant_isolation_payment_references; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_payment_references ON public.payment_references USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: plants tenant_isolation_plants; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_plants ON public.plants USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: purchase_order_lines tenant_isolation_purchase_order_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_purchase_order_lines ON public.purchase_order_lines USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: purchase_orders tenant_isolation_purchase_orders; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_purchase_orders ON public.purchase_orders USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: quality_inspections tenant_isolation_quality_inspections; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_quality_inspections ON public.quality_inspections USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: quarantined_records tenant_isolation_quarantined_records; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_quarantined_records ON public.quarantined_records USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: recovery_claims tenant_isolation_recovery_claims; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_recovery_claims ON public.recovery_claims USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: revoked_tokens tenant_isolation_revoked_tokens; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_revoked_tokens ON public.revoked_tokens USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_entry_lines tenant_isolation_service_entry_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_entry_lines ON public.service_entry_lines USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_entry_sheets tenant_isolation_service_entry_sheets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_entry_sheets ON public.service_entry_sheets USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_incidents tenant_isolation_service_incidents; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_incidents ON public.service_incidents USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_milestones tenant_isolation_service_milestones; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_milestones ON public.service_milestones USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_rate_cards tenant_isolation_service_rate_cards; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_rate_cards ON public.service_rate_cards USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_sla_definitions tenant_isolation_service_sla_definitions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_sla_definitions ON public.service_sla_definitions USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_sla_measurements tenant_isolation_service_sla_measurements; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_sla_measurements ON public.service_sla_measurements USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_timesheets tenant_isolation_service_timesheets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_timesheets ON public.service_timesheets USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: service_work_orders tenant_isolation_service_work_orders; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_service_work_orders ON public.service_work_orders USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: source_retrieval_audit tenant_isolation_source_retrieval_audit; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_source_retrieval_audit ON public.source_retrieval_audit USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: source_sync_checkpoints tenant_isolation_source_sync_checkpoints; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_source_sync_checkpoints ON public.source_sync_checkpoints USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: source_systems tenant_isolation_source_systems; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_source_systems ON public.source_systems USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: supplier_email_messages tenant_isolation_supplier_email_messages; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_supplier_email_messages ON public.supplier_email_messages USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: supplier_invoice_lines tenant_isolation_supplier_invoice_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_supplier_invoice_lines ON public.supplier_invoice_lines USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: supplier_invoices tenant_isolation_supplier_invoices; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_supplier_invoices ON public.supplier_invoices USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: suppliers tenant_isolation_suppliers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_suppliers ON public.suppliers USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: transactions tenant_isolation_transactions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_transactions ON public.transactions USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: users tenant_isolation_users; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_users ON public.users USING (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid))) WITH CHECK (((current_setting('app.rls_bypass'::text, true) = 'on'::text) OR (organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)));


--
-- Name: v4_amendment_approvals tenant_isolation_v4_amendment_approvals; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_amendment_approvals ON public.v4_amendment_approvals USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_amendment_changes tenant_isolation_v4_amendment_changes; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_amendment_changes ON public.v4_amendment_changes USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_amendment_signatories tenant_isolation_v4_amendment_signatories; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_amendment_signatories ON public.v4_amendment_signatories USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_approval_matrices tenant_isolation_v4_approval_matrices; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_approval_matrices ON public.v4_approval_matrices USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_beneficial_ownership_links tenant_isolation_v4_beneficial_ownership_links; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_beneficial_ownership_links ON public.v4_beneficial_ownership_links USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_business_units tenant_isolation_v4_business_units; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_business_units ON public.v4_business_units USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_case_findings tenant_isolation_v4_case_findings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_case_findings ON public.v4_case_findings USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_case_sla_events tenant_isolation_v4_case_sla_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_case_sla_events ON public.v4_case_sla_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_case_sla_policies tenant_isolation_v4_case_sla_policies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_case_sla_policies ON public.v4_case_sla_policies USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_case_tasks tenant_isolation_v4_case_tasks; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_case_tasks ON public.v4_case_tasks USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_commercial_schedules tenant_isolation_v4_commercial_schedules; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_commercial_schedules ON public.v4_commercial_schedules USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_commodities tenant_isolation_v4_commodities; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_commodities ON public.v4_commodities USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_communication_channels tenant_isolation_v4_communication_channels; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_communication_channels ON public.v4_communication_channels USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_communication_consents tenant_isolation_v4_communication_consents; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_communication_consents ON public.v4_communication_consents USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_communication_delivery_events tenant_isolation_v4_communication_delivery_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_communication_delivery_events ON public.v4_communication_delivery_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_communication_messages tenant_isolation_v4_communication_messages; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_communication_messages ON public.v4_communication_messages USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_communication_templates tenant_isolation_v4_communication_templates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_communication_templates ON public.v4_communication_templates USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_communication_threads tenant_isolation_v4_communication_threads; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_communication_threads ON public.v4_communication_threads USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_configuration_approvals tenant_isolation_v4_configuration_approvals; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_configuration_approvals ON public.v4_configuration_approvals USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_configuration_sets tenant_isolation_v4_configuration_sets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_configuration_sets ON public.v4_configuration_sets USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_connector_mappings tenant_isolation_v4_connector_mappings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_connector_mappings ON public.v4_connector_mappings USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_delivery_terms tenant_isolation_v4_contract_delivery_terms; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_delivery_terms ON public.v4_contract_delivery_terms USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_events tenant_isolation_v4_contract_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_events ON public.v4_contract_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_line_scopes tenant_isolation_v4_contract_line_scopes; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_line_scopes ON public.v4_contract_line_scopes USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_lines tenant_isolation_v4_contract_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_lines ON public.v4_contract_lines USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_obligation_refs tenant_isolation_v4_contract_obligation_refs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_obligation_refs ON public.v4_contract_obligation_refs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_parties tenant_isolation_v4_contract_parties; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_parties ON public.v4_contract_parties USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_payment_terms tenant_isolation_v4_contract_payment_terms; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_payment_terms ON public.v4_contract_payment_terms USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_price_components tenant_isolation_v4_contract_price_components; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_price_components ON public.v4_contract_price_components USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_pricing_terms tenant_isolation_v4_contract_pricing_terms; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_pricing_terms ON public.v4_contract_pricing_terms USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_quality_terms tenant_isolation_v4_contract_quality_terms; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_quality_terms ON public.v4_contract_quality_terms USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_relationships tenant_isolation_v4_contract_relationships; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_relationships ON public.v4_contract_relationships USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_renewal_options tenant_isolation_v4_contract_renewal_options; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_renewal_options ON public.v4_contract_renewal_options USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_contract_scopes tenant_isolation_v4_contract_scopes; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_contract_scopes ON public.v4_contract_scopes USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_corporate_organisations tenant_isolation_v4_corporate_organisations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_corporate_organisations ON public.v4_corporate_organisations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_corrective_action_items tenant_isolation_v4_corrective_action_items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_corrective_action_items ON public.v4_corrective_action_items USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_corrective_action_plans tenant_isolation_v4_corrective_action_plans; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_corrective_action_plans ON public.v4_corrective_action_plans USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_corrective_actions tenant_isolation_v4_corrective_actions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_corrective_actions ON public.v4_corrective_actions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_cost_allocations tenant_isolation_v4_cost_allocations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_cost_allocations ON public.v4_cost_allocations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_cost_centres tenant_isolation_v4_cost_centres; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_cost_centres ON public.v4_cost_centres USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_credit_applications tenant_isolation_v4_credit_applications; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_credit_applications ON public.v4_credit_applications USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_credit_debit_note_lines tenant_isolation_v4_credit_debit_note_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_credit_debit_note_lines ON public.v4_credit_debit_note_lines USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_credit_entitlements tenant_isolation_v4_credit_entitlements; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_credit_entitlements ON public.v4_credit_entitlements USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_credit_recovery_events tenant_isolation_v4_credit_recovery_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_credit_recovery_events ON public.v4_credit_recovery_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_customs_valuations tenant_isolation_v4_customs_valuations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_customs_valuations ON public.v4_customs_valuations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_data_lineage_edges tenant_isolation_v4_data_lineage_edges; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_data_lineage_edges ON public.v4_data_lineage_edges USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_data_quality_issues tenant_isolation_v4_data_quality_issues; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_data_quality_issues ON public.v4_data_quality_issues USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_delivery_events tenant_isolation_v4_delivery_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_delivery_events ON public.v4_delivery_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_document_access_policies tenant_isolation_v4_document_access_policies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_document_access_policies ON public.v4_document_access_policies USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_document_processing_issues tenant_isolation_v4_document_processing_issues; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_document_processing_issues ON public.v4_document_processing_issues USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_document_relations tenant_isolation_v4_document_relations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_document_relations ON public.v4_document_relations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_document_sections tenant_isolation_v4_document_sections; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_document_sections ON public.v4_document_sections USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_document_versions tenant_isolation_v4_document_versions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_document_versions ON public.v4_document_versions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_downtime_events tenant_isolation_v4_downtime_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_downtime_events ON public.v4_downtime_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evaluation_runs tenant_isolation_v4_evaluation_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evaluation_runs ON public.v4_evaluation_runs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evaluation_targets tenant_isolation_v4_evaluation_targets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evaluation_targets ON public.v4_evaluation_targets USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evidence_assessments tenant_isolation_v4_evidence_assessments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evidence_assessments ON public.v4_evidence_assessments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evidence_conflicts tenant_isolation_v4_evidence_conflicts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evidence_conflicts ON public.v4_evidence_conflicts USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evidence_provenance_events tenant_isolation_v4_evidence_provenance_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evidence_provenance_events ON public.v4_evidence_provenance_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evidence_requirements tenant_isolation_v4_evidence_requirements; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evidence_requirements ON public.v4_evidence_requirements USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_evidence_versions tenant_isolation_v4_evidence_versions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_evidence_versions ON public.v4_evidence_versions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_financial_adjustments tenant_isolation_v4_financial_adjustments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_financial_adjustments ON public.v4_financial_adjustments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_finding_evidence_links tenant_isolation_v4_finding_evidence_links; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_finding_evidence_links ON public.v4_finding_evidence_links USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_findings tenant_isolation_v4_findings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_findings ON public.v4_findings USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_functional_locations tenant_isolation_v4_functional_locations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_functional_locations ON public.v4_functional_locations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_fx_calculations tenant_isolation_v4_fx_calculations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_fx_calculations ON public.v4_fx_calculations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_fx_rate_sets tenant_isolation_v4_fx_rate_sets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_fx_rate_sets ON public.v4_fx_rate_sets USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_geographies tenant_isolation_v4_geographies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_geographies ON public.v4_geographies USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_goods_catalog_items tenant_isolation_v4_goods_catalog_items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_goods_catalog_items ON public.v4_goods_catalog_items USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_group_memberships tenant_isolation_v4_group_memberships; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_group_memberships ON public.v4_group_memberships USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_identity_merge_candidates tenant_isolation_v4_identity_merge_candidates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_identity_merge_candidates ON public.v4_identity_merge_candidates USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_identity_merge_events tenant_isolation_v4_identity_merge_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_identity_merge_events ON public.v4_identity_merge_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_impact_assessments tenant_isolation_v4_impact_assessments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_impact_assessments ON public.v4_impact_assessments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_indexation_rules tenant_isolation_v4_indexation_rules; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_indexation_rules ON public.v4_indexation_rules USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_inspection_measurements tenant_isolation_v4_inspection_measurements; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_inspection_measurements ON public.v4_inspection_measurements USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_inspection_plans tenant_isolation_v4_inspection_plans; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_inspection_plans ON public.v4_inspection_plans USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_invoice_holds tenant_isolation_v4_invoice_holds; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_invoice_holds ON public.v4_invoice_holds USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_invoice_tax_lines tenant_isolation_v4_invoice_tax_lines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_invoice_tax_lines ON public.v4_invoice_tax_lines USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_kpi_definitions tenant_isolation_v4_kpi_definitions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_kpi_definitions ON public.v4_kpi_definitions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_legal_holds tenant_isolation_v4_legal_holds; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_legal_holds ON public.v4_legal_holds USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_maintenance_acceptances tenant_isolation_v4_maintenance_acceptances; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_maintenance_acceptances ON public.v4_maintenance_acceptances USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_maintenance_assets tenant_isolation_v4_maintenance_assets; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_maintenance_assets ON public.v4_maintenance_assets USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_maintenance_plan_tasks tenant_isolation_v4_maintenance_plan_tasks; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_maintenance_plan_tasks ON public.v4_maintenance_plan_tasks USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_metric_snapshots tenant_isolation_v4_metric_snapshots; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_metric_snapshots ON public.v4_metric_snapshots USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_monitoring_alerts tenant_isolation_v4_monitoring_alerts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_monitoring_alerts ON public.v4_monitoring_alerts USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_monitoring_events tenant_isolation_v4_monitoring_events; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_monitoring_events ON public.v4_monitoring_events USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_monitoring_rules tenant_isolation_v4_monitoring_rules; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_monitoring_rules ON public.v4_monitoring_rules USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_monitoring_subscriptions tenant_isolation_v4_monitoring_subscriptions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_monitoring_subscriptions ON public.v4_monitoring_subscriptions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_applicability_instances tenant_isolation_v4_obligation_applicability_instances; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_applicability_instances ON public.v4_obligation_applicability_instances USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_deadline_instances tenant_isolation_v4_obligation_deadline_instances; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_deadline_instances ON public.v4_obligation_deadline_instances USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_deadlines tenant_isolation_v4_obligation_deadlines; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_deadlines ON public.v4_obligation_deadlines USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_dependencies tenant_isolation_v4_obligation_dependencies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_dependencies ON public.v4_obligation_dependencies USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_evidence_requirements tenant_isolation_v4_obligation_evidence_requirements; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_evidence_requirements ON public.v4_obligation_evidence_requirements USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_scopes tenant_isolation_v4_obligation_scopes; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_scopes ON public.v4_obligation_scopes USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_source_links tenant_isolation_v4_obligation_source_links; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_source_links ON public.v4_obligation_source_links USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_triggers tenant_isolation_v4_obligation_triggers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_triggers ON public.v4_obligation_triggers USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_types tenant_isolation_v4_obligation_types; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_types ON public.v4_obligation_types USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_obligation_versions tenant_isolation_v4_obligation_versions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_obligation_versions ON public.v4_obligation_versions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_organisation_site_assignments tenant_isolation_v4_organisation_site_assignments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_organisation_site_assignments ON public.v4_organisation_site_assignments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_origin_determinations tenant_isolation_v4_origin_determinations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_origin_determinations ON public.v4_origin_determinations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_part_supplier_qualifications tenant_isolation_v4_part_supplier_qualifications; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_part_supplier_qualifications ON public.v4_part_supplier_qualifications USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_platform_groups tenant_isolation_v4_platform_groups; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_platform_groups ON public.v4_platform_groups USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_platform_permissions tenant_isolation_v4_platform_permissions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_platform_permissions ON public.v4_platform_permissions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_platform_roles tenant_isolation_v4_platform_roles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_platform_roles ON public.v4_platform_roles USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_pm_plans tenant_isolation_v4_pm_plans; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_pm_plans ON public.v4_pm_plans USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_procurement_categories tenant_isolation_v4_procurement_categories; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_procurement_categories ON public.v4_procurement_categories USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_product_programs tenant_isolation_v4_product_programs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_product_programs ON public.v4_product_programs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_purchase_order_change_orders tenant_isolation_v4_purchase_order_change_orders; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_purchase_order_change_orders ON public.v4_purchase_order_change_orders USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_purchase_order_schedules tenant_isolation_v4_purchase_order_schedules; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_purchase_order_schedules ON public.v4_purchase_order_schedules USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_purchase_requisitions tenant_isolation_v4_purchase_requisitions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_purchase_requisitions ON public.v4_purchase_requisitions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_quality_certificates tenant_isolation_v4_quality_certificates; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_quality_certificates ON public.v4_quality_certificates USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_quality_profiles tenant_isolation_v4_quality_profiles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_quality_profiles ON public.v4_quality_profiles USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_rebate_programs tenant_isolation_v4_rebate_programs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_rebate_programs ON public.v4_rebate_programs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_renewal_notice_calendars tenant_isolation_v4_renewal_notice_calendars; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_renewal_notice_calendars ON public.v4_renewal_notice_calendars USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_replacement_commercial_links tenant_isolation_v4_replacement_commercial_links; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_replacement_commercial_links ON public.v4_replacement_commercial_links USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_replacement_receipts tenant_isolation_v4_replacement_receipts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_replacement_receipts ON public.v4_replacement_receipts USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_replacement_requests tenant_isolation_v4_replacement_requests; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_replacement_requests ON public.v4_replacement_requests USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_report_definitions tenant_isolation_v4_report_definitions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_report_definitions ON public.v4_report_definitions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_report_runs tenant_isolation_v4_report_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_report_runs ON public.v4_report_runs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_retention_policies tenant_isolation_v4_retention_policies; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_retention_policies ON public.v4_retention_policies USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_returns_and_rejections tenant_isolation_v4_returns_and_rejections; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_returns_and_rejections ON public.v4_returns_and_rejections USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_risk_assessments tenant_isolation_v4_risk_assessments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_risk_assessments ON public.v4_risk_assessments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_risk_exposure_snapshots tenant_isolation_v4_risk_exposure_snapshots; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_risk_exposure_snapshots ON public.v4_risk_exposure_snapshots USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_risk_indicators tenant_isolation_v4_risk_indicators; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_risk_indicators ON public.v4_risk_indicators USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_role_bindings tenant_isolation_v4_role_bindings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_role_bindings ON public.v4_role_bindings USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_rule_versions tenant_isolation_v4_rule_versions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_rule_versions ON public.v4_rule_versions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_sanctions_screenings tenant_isolation_v4_sanctions_screenings; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_sanctions_screenings ON public.v4_sanctions_screenings USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_scenario_definitions tenant_isolation_v4_scenario_definitions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_scenario_definitions ON public.v4_scenario_definitions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_scenario_runs tenant_isolation_v4_scenario_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_scenario_runs ON public.v4_scenario_runs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_screening_reviews tenant_isolation_v4_screening_reviews; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_screening_reviews ON public.v4_screening_reviews USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_screening_runs tenant_isolation_v4_screening_runs; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_screening_runs ON public.v4_screening_runs USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_screening_sources tenant_isolation_v4_screening_sources; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_screening_sources ON public.v4_screening_sources USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_screening_subjects tenant_isolation_v4_screening_subjects; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_screening_subjects ON public.v4_screening_subjects USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_service_accounts tenant_isolation_v4_service_accounts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_service_accounts ON public.v4_service_accounts USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_service_catalog_items tenant_isolation_v4_service_catalog_items; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_service_catalog_items ON public.v4_service_catalog_items USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_site_addresses tenant_isolation_v4_site_addresses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_site_addresses ON public.v4_site_addresses USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_site_calendars tenant_isolation_v4_site_calendars; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_site_calendars ON public.v4_site_calendars USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_site_holidays tenant_isolation_v4_site_holidays; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_site_holidays ON public.v4_site_holidays USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_site_relationships tenant_isolation_v4_site_relationships; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_site_relationships ON public.v4_site_relationships USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_source_objects tenant_isolation_v4_source_objects; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_source_objects ON public.v4_source_objects USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_source_record_versions tenant_isolation_v4_source_record_versions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_source_record_versions ON public.v4_source_record_versions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_spend_facts tenant_isolation_v4_spend_facts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_spend_facts ON public.v4_spend_facts USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_addresses tenant_isolation_v4_supplier_addresses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_addresses ON public.v4_supplier_addresses USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_buyer_relationships tenant_isolation_v4_supplier_buyer_relationships; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_buyer_relationships ON public.v4_supplier_buyer_relationships USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_capabilities tenant_isolation_v4_supplier_capabilities; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_capabilities ON public.v4_supplier_capabilities USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_categories tenant_isolation_v4_supplier_categories; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_categories ON public.v4_supplier_categories USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_category_assignments tenant_isolation_v4_supplier_category_assignments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_category_assignments ON public.v4_supplier_category_assignments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_certifications tenant_isolation_v4_supplier_certifications; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_certifications ON public.v4_supplier_certifications USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_contacts tenant_isolation_v4_supplier_contacts; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_contacts ON public.v4_supplier_contacts USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_financial_profiles tenant_isolation_v4_supplier_financial_profiles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_financial_profiles ON public.v4_supplier_financial_profiles USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_groups tenant_isolation_v4_supplier_groups; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_groups ON public.v4_supplier_groups USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_identifiers tenant_isolation_v4_supplier_identifiers; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_identifiers ON public.v4_supplier_identifiers USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_legal_entities tenant_isolation_v4_supplier_legal_entities; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_legal_entities ON public.v4_supplier_legal_entities USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_relationships tenant_isolation_v4_supplier_relationships; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_relationships ON public.v4_supplier_relationships USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_responses tenant_isolation_v4_supplier_responses; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_responses ON public.v4_supplier_responses USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_risk_profiles tenant_isolation_v4_supplier_risk_profiles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_risk_profiles ON public.v4_supplier_risk_profiles USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_scorecards tenant_isolation_v4_supplier_scorecards; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_scorecards ON public.v4_supplier_scorecards USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_site_approvals tenant_isolation_v4_supplier_site_approvals; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_site_approvals ON public.v4_supplier_site_approvals USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_sites tenant_isolation_v4_supplier_sites; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_sites ON public.v4_supplier_sites USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_supplier_status_history tenant_isolation_v4_supplier_status_history; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_supplier_status_history ON public.v4_supplier_status_history USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_tariff_measures tenant_isolation_v4_tariff_measures; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_tariff_measures ON public.v4_tariff_measures USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_tenant_regions tenant_isolation_v4_tenant_regions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_tenant_regions ON public.v4_tenant_regions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_tenants tenant_isolation_v4_tenants; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_tenants ON public.v4_tenants USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_tolerance_profiles tenant_isolation_v4_tolerance_profiles; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_tolerance_profiles ON public.v4_tolerance_profiles USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_trade_assessments tenant_isolation_v4_trade_assessments; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_trade_assessments ON public.v4_trade_assessments USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_trade_classifications tenant_isolation_v4_trade_classifications; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_trade_classifications ON public.v4_trade_classifications USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_trade_cost_components tenant_isolation_v4_trade_cost_components; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_trade_cost_components ON public.v4_trade_cost_components USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_trade_entries tenant_isolation_v4_trade_entries; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_trade_entries ON public.v4_trade_entries USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_trade_rule_sources tenant_isolation_v4_trade_rule_sources; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_trade_rule_sources ON public.v4_trade_rule_sources USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_units_of_measure tenant_isolation_v4_units_of_measure; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_units_of_measure ON public.v4_units_of_measure USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_uom_conversions tenant_isolation_v4_uom_conversions; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_uom_conversions ON public.v4_uom_conversions USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_warranty_claims tenant_isolation_v4_warranty_claims; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_warranty_claims ON public.v4_warranty_claims USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_warranty_terms tenant_isolation_v4_warranty_terms; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_warranty_terms ON public.v4_warranty_terms USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_work_order_operations tenant_isolation_v4_work_order_operations; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_work_order_operations ON public.v4_work_order_operations USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: v4_work_order_task_results tenant_isolation_v4_work_order_task_results; Type: POLICY; Schema: public; Owner: -
--

CREATE POLICY tenant_isolation_v4_work_order_task_results ON public.v4_work_order_task_results USING ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid)) WITH CHECK ((organization_id = (NULLIF(current_setting('app.current_org_id'::text, true), ''::text))::uuid));


--
-- Name: transactions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.transactions ENABLE ROW LEVEL SECURITY;

--
-- Name: users; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_amendment_approvals; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_amendment_approvals ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_amendment_changes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_amendment_changes ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_amendment_signatories; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_amendment_signatories ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_approval_matrices; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_approval_matrices ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_beneficial_ownership_links; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_beneficial_ownership_links ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_business_units; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_business_units ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_case_findings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_case_findings ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_case_sla_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_case_sla_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_case_sla_policies; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_case_sla_policies ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_case_tasks; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_case_tasks ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_commercial_schedules; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_commercial_schedules ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_commodities; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_commodities ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_communication_channels; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_communication_channels ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_communication_consents; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_communication_consents ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_communication_delivery_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_communication_delivery_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_communication_messages; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_communication_messages ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_communication_templates; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_communication_templates ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_communication_threads; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_communication_threads ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_configuration_approvals; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_configuration_approvals ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_configuration_sets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_configuration_sets ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_connector_mappings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_connector_mappings ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_delivery_terms; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_delivery_terms ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_line_scopes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_line_scopes ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_obligation_refs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_obligation_refs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_parties; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_parties ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_payment_terms; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_payment_terms ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_price_components; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_price_components ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_pricing_terms; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_pricing_terms ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_quality_terms; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_quality_terms ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_relationships; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_relationships ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_renewal_options; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_renewal_options ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_contract_scopes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_contract_scopes ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_corporate_organisations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_corporate_organisations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_corrective_action_items; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_corrective_action_items ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_corrective_action_plans; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_corrective_action_plans ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_corrective_actions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_corrective_actions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_cost_allocations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_cost_allocations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_cost_centres; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_cost_centres ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_credit_applications; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_credit_applications ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_credit_debit_note_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_credit_debit_note_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_credit_entitlements; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_credit_entitlements ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_credit_recovery_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_credit_recovery_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_customs_valuations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_customs_valuations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_data_lineage_edges; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_data_lineage_edges ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_data_quality_issues; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_data_quality_issues ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_delivery_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_delivery_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_document_access_policies; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_document_access_policies ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_document_processing_issues; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_document_processing_issues ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_document_relations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_document_relations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_document_sections; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_document_sections ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_document_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_document_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_downtime_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_downtime_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evaluation_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evaluation_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evaluation_targets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evaluation_targets ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evidence_assessments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evidence_assessments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evidence_conflicts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evidence_conflicts ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evidence_provenance_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evidence_provenance_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evidence_requirements; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evidence_requirements ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_evidence_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_evidence_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_financial_adjustments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_financial_adjustments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_finding_evidence_links; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_finding_evidence_links ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_findings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_findings ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_functional_locations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_functional_locations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_fx_calculations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_fx_calculations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_fx_rate_sets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_fx_rate_sets ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_geographies; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_geographies ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_goods_catalog_items; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_goods_catalog_items ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_group_memberships; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_group_memberships ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_identity_merge_candidates; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_identity_merge_candidates ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_identity_merge_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_identity_merge_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_impact_assessments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_impact_assessments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_indexation_rules; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_indexation_rules ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_inspection_measurements; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_inspection_measurements ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_inspection_plans; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_inspection_plans ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_invoice_holds; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_invoice_holds ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_invoice_tax_lines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_invoice_tax_lines ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_kpi_definitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_kpi_definitions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_legal_holds; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_legal_holds ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_maintenance_acceptances; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_maintenance_acceptances ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_maintenance_assets; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_maintenance_assets ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_maintenance_plan_tasks; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_maintenance_plan_tasks ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_metric_snapshots; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_metric_snapshots ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_monitoring_alerts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_monitoring_alerts ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_monitoring_events; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_monitoring_events ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_monitoring_rules; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_monitoring_rules ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_monitoring_subscriptions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_monitoring_subscriptions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_applicability_instances; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_applicability_instances ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_deadline_instances; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_deadline_instances ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_deadlines; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_deadlines ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_dependencies; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_dependencies ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_evidence_requirements; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_evidence_requirements ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_scopes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_scopes ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_source_links; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_source_links ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_triggers; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_triggers ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_types; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_types ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_obligation_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_obligation_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_organisation_site_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_organisation_site_assignments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_origin_determinations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_origin_determinations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_part_supplier_qualifications; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_part_supplier_qualifications ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_platform_groups; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_platform_groups ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_platform_permissions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_platform_permissions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_platform_roles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_platform_roles ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_pm_plans; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_pm_plans ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_procurement_categories; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_procurement_categories ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_product_programs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_product_programs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_purchase_order_change_orders; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_purchase_order_change_orders ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_purchase_order_schedules; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_purchase_order_schedules ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_purchase_requisitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_purchase_requisitions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_quality_certificates; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_quality_certificates ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_quality_profiles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_quality_profiles ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_rebate_programs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_rebate_programs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_renewal_notice_calendars; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_renewal_notice_calendars ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_replacement_commercial_links; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_replacement_commercial_links ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_replacement_receipts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_replacement_receipts ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_replacement_requests; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_replacement_requests ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_report_definitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_report_definitions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_report_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_report_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_retention_policies; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_retention_policies ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_returns_and_rejections; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_returns_and_rejections ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_risk_assessments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_risk_assessments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_risk_exposure_snapshots; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_risk_exposure_snapshots ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_risk_indicators; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_risk_indicators ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_role_bindings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_role_bindings ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_rule_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_rule_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_sanctions_screenings; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_sanctions_screenings ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_scenario_definitions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_scenario_definitions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_scenario_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_scenario_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_screening_reviews; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_screening_reviews ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_screening_runs; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_screening_runs ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_screening_sources; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_screening_sources ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_screening_subjects; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_screening_subjects ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_service_accounts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_service_accounts ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_service_catalog_items; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_service_catalog_items ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_site_addresses; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_site_addresses ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_site_calendars; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_site_calendars ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_site_holidays; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_site_holidays ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_site_relationships; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_site_relationships ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_source_objects; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_source_objects ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_source_record_versions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_source_record_versions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_spend_facts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_spend_facts ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_addresses; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_addresses ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_buyer_relationships; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_buyer_relationships ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_capabilities; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_capabilities ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_categories; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_categories ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_category_assignments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_category_assignments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_certifications; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_certifications ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_contacts; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_contacts ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_financial_profiles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_financial_profiles ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_groups; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_groups ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_identifiers; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_identifiers ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_legal_entities; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_legal_entities ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_relationships; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_relationships ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_responses; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_responses ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_risk_profiles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_risk_profiles ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_scorecards; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_scorecards ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_site_approvals; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_site_approvals ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_sites; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_sites ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_supplier_status_history; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_supplier_status_history ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_tariff_measures; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_tariff_measures ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_tenant_regions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_tenant_regions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_tenants; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_tenants ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_tolerance_profiles; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_tolerance_profiles ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_trade_assessments; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_trade_assessments ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_trade_classifications; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_trade_classifications ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_trade_cost_components; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_trade_cost_components ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_trade_entries; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_trade_entries ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_trade_rule_sources; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_trade_rule_sources ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_units_of_measure; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_units_of_measure ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_uom_conversions; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_uom_conversions ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_warranty_claims; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_warranty_claims ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_warranty_terms; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_warranty_terms ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_work_order_operations; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_work_order_operations ENABLE ROW LEVEL SECURITY;

--
-- Name: v4_work_order_task_results; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.v4_work_order_task_results ENABLE ROW LEVEL SECURITY;

--
-- PostgreSQL database dump complete
--



SET search_path TO public;
