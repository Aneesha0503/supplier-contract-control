"""Task 2C.2 — Approved Additive Integration Runtime Columns & Updated Event Immutability Trigger.

Revision ID: 0003_integration_runtime
Revises: 0002_canonical_transactions
Create Date: 2026-12-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_integration_runtime"
down_revision: Union[str, None] = "0002_canonical_transactions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. ingestion_events: approved envelope metadata columns (immutable via trigger)
    op.add_column(
        "ingestion_events",
        sa.Column("envelope_schema_version", sa.String(length=16), nullable=False, server_default="1.0"),
    )
    op.add_column(
        "ingestion_events",
        sa.Column("trace_id", sa.String(length=64), nullable=False, server_default=""),
    )
    op.create_index("ix_ingestion_events_org_trace", "ingestion_events", ["organization_id", "trace_id"])

    # 2. quarantined_records: approved resolution_note column
    op.add_column(
        "quarantined_records",
        sa.Column("resolution_note", sa.Text(), nullable=True),
    )

    # 3. source_systems: approved last_error_code operational field (existing table has no error code field)
    op.add_column(
        "source_systems",
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
    )

    # 4. Extend PostgreSQL ingestion_events immutability trigger to freeze envelope_schema_version & trace_id too
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_ingestion_event_mutation()
            RETURNS trigger AS $$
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
            $$ LANGUAGE plpgsql;
            """
        )


def downgrade() -> None:
    # Restore exact Migration 0002 trigger function before dropping the 0003 columns
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            """
            CREATE OR REPLACE FUNCTION prevent_ingestion_event_mutation()
            RETURNS trigger AS $$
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
            $$ LANGUAGE plpgsql;
            """
        )

    op.drop_column("source_systems", "last_error_code")
    op.drop_column("quarantined_records", "resolution_note")
    op.drop_index("ix_ingestion_events_org_trace", table_name="ingestion_events")
    op.drop_column("ingestion_events", "trace_id")
    op.drop_column("ingestion_events", "envelope_schema_version")
