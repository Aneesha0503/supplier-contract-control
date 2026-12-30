"""10-Step Structured & Unstructured Ingestion Processing Pipeline (Phase 1, Task 12).

- Structured records -> Task 9 NormalizationRegistry -> Durable Idempotency -> Task 10 Correlation handoff.
  NEVER sends raw financial records to an LLM. NEVER creates assurance cases.
- Unstructured files -> Task 6 DocumentIntelligenceFoundationService (MIME + fail-closed ClamAV
  + encrypted storage + parsing/OCR). Quarantined files are strictly blocked.
"""
from __future__ import annotations

from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from app.modules.correlation import (
    CrossSourceCorrelationEngine,
    InMemoryCorrelationRepository,
)
from app.modules.doc_intel.lifecycle import DocumentProcessingState
from app.modules.doc_intel.pipeline import DocumentIntelligenceFoundationService
from app.modules.integrations.connectors.base import BaseSourceConnector
from app.modules.integrations.connectors.cursor import IngestionCursor
from app.modules.integrations.connectors.retry import CancellationToken, ConnectorError, JobCancelledError
from app.modules.integrations.orchestration.schemas import (
    DeadLetterRecordDTO,
    IngestionCheckpointDTO,
    IngestionJobDTO,
    IngestionJobState,
    SourceRetrievalAuditDTO,
)
from app.modules.integrations.orchestration.store import InMemoryOrchestrationStore
from app.modules.normalization import (
    CanonicalEntityType,
    NormalizationOutcome,
    NormalizedRecordResult,
    SourceProviderCode,
    build_default_normalization_registry,
    compute_payload_sha256,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class IngestionProcessingPipeline:
    """Executes the 10-step durable ingestion pipeline for a claimed job."""

    def __init__(
        self,
        *,
        store: Any,
        doc_intel_service: Optional[DocumentIntelligenceFoundationService] = None,
        correlation_engine: Optional[CrossSourceCorrelationEngine] = None,
    ) -> None:
        self.store = store
        self.norm_registry = build_default_normalization_registry()
        self.doc_intel_service = doc_intel_service
        self.correlation_engine = correlation_engine or CrossSourceCorrelationEngine(
            InMemoryCorrelationRepository()
        )

    def execute_job(
        self,
        *,
        job: IngestionJobDTO,
        connector: BaseSourceConnector,
        cancellation: Optional[CancellationToken] = None,
        page_size: int = 50,
    ) -> IngestionJobDTO:
        tenant_id = job.tenant_id
        fence_kwargs = (
            {
                "expected_worker_id": job.claimed_by_worker_id,
                "expected_attempt_count": job.attempt_count,
                "require_active_lease": True,
            }
            if job.claimed_by_worker_id is not None
            else {}
        )
        cp = self.store.get_checkpoint(
            tenant_id=tenant_id,
            connector_code=job.connector_code,
            entity_type=job.entity_type,
        )
        cursor = IngestionCursor(
            cursor_token=job.cursor_token or (cp.last_cursor_token if cp else None),
            watermark_utc=cp.last_watermark_utc if cp else None,
        )

        normalized_batch: list[NormalizedRecordResult] = []
        had_warnings = False

        while True:
            if cancellation:
                cancellation.raise_if_cancelled()
            fresh_job = self.store.get_job(tenant_id=tenant_id, job_id=job.job_id)
            if fresh_job and fresh_job.cancellation_requested:
                raise JobCancelledError("Cancellation flag set on job.")

            # Step 1: RETRIEVING
            job = self.store.transition_job(
                tenant_id=tenant_id,
                job_id=job.job_id,
                target_state=IngestionJobState.RETRIEVING,
                **fence_kwargs,
            )
            page = connector.fetch_page(
                entity_type=job.entity_type,
                cursor=cursor,
                page_size=page_size,
                cancellation=cancellation,
            )
            self.store.append_audit(
                SourceRetrievalAuditDTO(
                    audit_id=f"aud_ret_{uuid4().hex[:12]}",
                    tenant_id=tenant_id,
                    job_id=job.job_id,
                    connector_code=job.connector_code,
                    entity_type=job.entity_type,
                    action="PAGE_RETRIEVED",
                    actor_name=job.claimed_by_worker_id or "worker",
                    outcome="SUCCESS",
                    details=f"Retrieved {len(page.records)} structured records and {len(page.files)} files.",
                    created_at_utc=_now_iso(),
                ),
                **fence_kwargs,
            )

            if not page.records and not page.files:
                break

            # Step 2: VALIDATING
            job = self.store.transition_job(
                tenant_id=tenant_id,
                job_id=job.job_id,
                target_state=IngestionJobState.VALIDATING,
                **fence_kwargs,
            )

            # Process unstructured files through Task 6 Document Intelligence Foundation (quarantine preserved!)
            for fdesc in page.files:
                if cancellation:
                    cancellation.raise_if_cancelled()
                try:
                    retrieved = connector.fetch_file(fdesc, cancellation=cancellation)
                    if self.doc_intel_service is not None:
                        try:
                            org_uuid = UUID(tenant_id)
                        except ValueError:
                            org_uuid = UUID("00000000-0000-0000-0000-000000000001")
                        outcome = self.doc_intel_service.process_document(
                            organization_id=org_uuid,
                            filename=retrieved.safe_filename,
                            content=retrieved.content,
                            version=fdesc.source_version,
                            declared_mime=retrieved.mime_type,
                        )
                        if outcome.final_state == DocumentProcessingState.QUARANTINED:
                            job = job.model_copy(update={"quarantined_files": job.quarantined_files + 1})
                            had_warnings = True
                            self.store.append_audit(
                                SourceRetrievalAuditDTO(
                                    audit_id=f"aud_ret_{uuid4().hex[:12]}",
                                    tenant_id=tenant_id,
                                    job_id=job.job_id,
                                    connector_code=job.connector_code,
                                    entity_type=job.entity_type,
                                    action="FILE_QUARANTINED",
                                    actor_name=job.claimed_by_worker_id or "worker",
                                    outcome="QUARANTINED",
                                    details=f"File '{retrieved.safe_filename}' quarantined: {outcome.error_detail}",
                                    created_at_utc=_now_iso(),
                                ),
                                **fence_kwargs,
                            )
                        else:
                            job = job.model_copy(update={"documents_processed": job.documents_processed + 1})
                    else:
                        job = job.model_copy(update={"documents_processed": job.documents_processed + 1})
                except ConnectorError as exc:
                    job = job.model_copy(update={"validation_failures": job.validation_failures + 1})
                    had_warnings = True
                    self.store.append_dead_letter(
                        DeadLetterRecordDTO(
                            dead_letter_id=str(uuid4()),
                            tenant_id=tenant_id,
                            job_id=job.job_id,
                            connector_code=job.connector_code,
                            entity_type=job.entity_type,
                            source_record_id=fdesc.source_file_id,
                            error_code=exc.code,
                            error_message=exc.message,
                            attempt_count=job.attempt_count,
                            created_at_utc=_now_iso(),
                        ),
                        **fence_kwargs,
                    )

            # Step 3-5: NORMALIZING + Durable Idempotency + PERSISTING + Checkpoint Advancement
            # Executed atomically when backed by PostgresOrchestrationStore so a failed batch
            # rolls back without advancing checkpoints or leaving partial idempotency receipts.
            batch_ctx = (
                self.store.atomic_batch(tenant_id=tenant_id)
                if hasattr(self.store, "atomic_batch")
                else nullcontext()
            )
            with batch_ctx:
                job = self.store.transition_job(
                    tenant_id=tenant_id,
                    job_id=job.job_id,
                    target_state=IngestionJobState.NORMALIZING,
                    documents_processed=job.documents_processed,
                    quarantined_files=job.quarantined_files,
                    validation_failures=job.validation_failures,
                    **fence_kwargs,
                )
                page_normalized: list[NormalizedRecordResult] = []
                for env in page.records:
                    job = job.model_copy(update={"records_retrieved": job.records_retrieved + 1})
                    payload_sha = compute_payload_sha256(env.payload)
                    try:
                        src_enum = SourceProviderCode(job.connector_code)
                        ent_enum = CanonicalEntityType(env.entity_type)
                    except ValueError as exc:
                        job = job.model_copy(update={"validation_failures": job.validation_failures + 1})
                        had_warnings = True
                        self.store.append_dead_letter(
                            DeadLetterRecordDTO(
                                dead_letter_id=str(uuid4()),
                                tenant_id=tenant_id,
                                job_id=job.job_id,
                                connector_code=job.connector_code,
                                entity_type=env.entity_type,
                                source_record_id=env.source_record_id,
                                error_code="UNSUPPORTED_ENTITY",
                                error_message=str(exc),
                                attempt_count=job.attempt_count,
                                original_payload_sha256=payload_sha,
                                created_at_utc=_now_iso(),
                            ),
                            **fence_kwargs,
                        )
                        continue

                    norm_res = self.norm_registry.normalize(
                        source_system=src_enum,
                        entity_type=ent_enum,
                        payload=env.payload,
                        tenant_id=tenant_id,
                        schema_version=env.schema_version,
                    )
                    if norm_res.outcome in (NormalizationOutcome.REJECTED, NormalizationOutcome.UNSUPPORTED_SCHEMA):
                        job = job.model_copy(update={"validation_failures": job.validation_failures + 1})
                        had_warnings = True
                        self.store.append_dead_letter(
                            DeadLetterRecordDTO(
                                dead_letter_id=str(uuid4()),
                                tenant_id=tenant_id,
                                job_id=job.job_id,
                                connector_code=job.connector_code,
                                entity_type=env.entity_type,
                                source_record_id=env.source_record_id,
                                error_code=norm_res.outcome.value,
                                error_message="; ".join(i.message for i in norm_res.issues) or "Normalization rejected",
                                attempt_count=job.attempt_count,
                                original_payload_sha256=payload_sha,
                                created_at_utc=_now_iso(),
                            ),
                            **fence_kwargs,
                        )
                        continue

                    # Step 4: Durable Idempotency & Out-of-Order Check
                    cls_status, _receipt = self.store.check_and_record_idempotency(
                        tenant_id=tenant_id,
                        source_system=job.connector_code,
                        entity_type=env.entity_type,
                        source_record_id=env.source_record_id,
                        source_record_version=env.source_record_version,
                        source_updated_at_utc=norm_res.provenance.source_updated_at_utc,
                        original_payload_sha256=norm_res.provenance.original_payload_sha256,
                        normalizer_version=norm_res.provenance.normalizer_version,
                        pipeline_version=job.pipeline_version,
                        canonical_id=norm_res.canonical_id,
                    )
                    if cls_status == "DUPLICATE":
                        job = job.model_copy(update={"records_duplicate": job.records_duplicate + 1})
                        continue
                    if cls_status == "OUT_OF_ORDER":
                        job = job.model_copy(update={"records_out_of_order": job.records_out_of_order + 1})
                        had_warnings = True
                        continue

                    job = job.model_copy(update={"records_normalized": job.records_normalized + 1})
                    page_normalized.append(norm_res)

                # Step 5: PERSISTING + Checkpoint Advancement
                job = self.store.transition_job(
                    tenant_id=tenant_id,
                    job_id=job.job_id,
                    target_state=IngestionJobState.PERSISTING,
                    records_retrieved=job.records_retrieved,
                    records_normalized=job.records_normalized,
                    records_duplicate=job.records_duplicate,
                    records_out_of_order=job.records_out_of_order,
                    documents_processed=job.documents_processed,
                    validation_failures=job.validation_failures,
                    quarantined_files=job.quarantined_files,
                    cursor_token=page.next_cursor.cursor_token,
                    **fence_kwargs,
                )

                # Advance checkpoint ONLY after page processing succeeds
                self.store.upsert_checkpoint(
                    IngestionCheckpointDTO(
                        tenant_id=tenant_id,
                        connector_code=job.connector_code,
                        entity_type=job.entity_type,
                        last_cursor_token=page.next_cursor.cursor_token,
                        last_watermark_utc=page.next_cursor.watermark_utc,
                        last_job_id=job.job_id,
                        last_successful_retrieval_utc=_now_iso(),
                        consecutive_failures=0,
                        updated_at_utc=_now_iso(),
                    )
                )
            normalized_batch.extend(page_normalized)

            cursor = page.next_cursor
            if not cursor.has_more:
                break

        # Final fenced atomic boundary: validate active lease under FOR UPDATE BEFORE
        # correlation handoff (prevents stale workers from invoking persistent correlation repos
        # or committing correlations after lease loss), then transition to COMPLETED atomically.
        final_state = (
            IngestionJobState.COMPLETED_WITH_WARNINGS
            if had_warnings
            else IngestionJobState.COMPLETED
        )
        final_batch_ctx = (
            self.store.atomic_batch(tenant_id=tenant_id)
            if hasattr(self.store, "atomic_batch")
            else nullcontext()
        )
        with final_batch_ctx:
            if fence_kwargs and hasattr(self.store, "assert_active_lease"):
                self.store.assert_active_lease(
                    tenant_id=tenant_id,
                    job_id=job.job_id,
                    expected_worker_id=fence_kwargs["expected_worker_id"],
                    expected_attempt_count=fence_kwargs["expected_attempt_count"],
                )
            if normalized_batch:
                corr_batch = self.correlation_engine.correlate(
                    tenant_id=tenant_id,
                    normalized_records=normalized_batch,
                    actor_name=job.claimed_by_worker_id or "ingestion-worker",
                    actor_role="SYSTEM",
                )
                job = job.model_copy(update={"correlations_created": corr_batch.created_count})

            return self.store.transition_job(
                tenant_id=tenant_id,
                job_id=job.job_id,
                target_state=final_state,
                claimed_by_worker_id=None,
                lease_expires_at_utc=None,
                correlations_created=job.correlations_created,
                completed_at_utc=_now_iso(),
                **fence_kwargs,
            )
