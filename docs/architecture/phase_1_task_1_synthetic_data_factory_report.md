# SCC — Phase 1, Task 1: Synthetic Enterprise Data Factory Report

- **Product:** SCC — Supplier Contract Control (*Agentic Platform for Supplier Contract Compliance & Assurance*)
- **Scope:** Reusable Synthetic Enterprise Data Factory & Interconnected Manufacturing Dataset (`ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail`)
- **Date:** 2026-12-18
- **Status:** Completed & Verified (Zero SCC Backend/Frontend/Migration Changes; No Git Commit/Push)

---

## 1. Architecture Implemented

The Synthetic Enterprise Data Factory (`applications/synthetic-data-factory/`) is implemented as a standalone, zero-external-dependency Python 3.12 package that separates **shared cross-system scenario modeling** from **source-owned record & file generation**:

```text
FactoryConfig (seed, scale, tenant_id, output_dir)
  │
  ▼
factory/scenarios/manufacturing_world.py   ← Single coherent fictional world + 11 scenarios
  ├──▶ factory/generators/apex_erp_generator.py  ──▶ data/manufacturing_demo/apex_erp/{records,documents}
  ├──▶ factory/generators/apex_dms_generator.py  ──▶ data/manufacturing_demo/apex_dms/{records,documents}
  ├──▶ factory/generators/apex_qms_generator.py  ──▶ data/manufacturing_demo/apex_qms/{records,documents}
  └──▶ factory/generators/apex_mail_generator.py ──▶ data/manufacturing_demo/apex_mail/{records,messages,attachments}
  │
  ▼
factory/manifests/manifest_builder.py      ──▶ data/manufacturing_demo/scenario_manifest.json
```

### Key Design Properties
- **Strict Source Ownership:** Each generator writes exclusively to its own source-system output directory (`apex_erp/`, `apex_dms/`, `apex_qms/`, `apex_mail/`). The factory performs **no SCC ingestion, normalization, correlation, extraction, or assurance calculation**.
- **Pure-Python Deterministic Exporters (`factory/exporters/`):** Generates valid, readable **PDF 1.4**, **OOXML `.xlsx`**, **OOXML `.docx`**, **RFC 4180 `.csv`**, **RFC 5322 `.eml`** (with embedded `application/pdf` MIME attachments and deterministic boundaries), **`.html`**, and canonical sorted-key **`.json`** files without installing additional packages or modifying `backend/.venv`. Fixed ZIP timestamps (`2026-01-15 09:00:00`) guarantee byte-for-byte identical SHA-256 checksums across repeated runs with the same seed.
- **Decimal-Only Financial Representation:** All monetary amounts and quantities are formatted via `Decimal` (`fmt_money`, `fmt_qty`) as strings to prevent floating-point drift.

---

## 2. Files Created and Modified

- **Modified existing repository files:** **None (0)** — SCC `backend/`, `src/`, `docker-compose.yml`, migrations `0001`–`0008`, and databases are completely untouched.
- **Created Package (`applications/synthetic-data-factory/`):**
  - [`README.md`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/README.md)
  - [`run_factory.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/run_factory.py) — CLI (`--seed`, `--scale`, `--tenant-id`, `--output-dir`, `--no-clean`)
  - [`factory/config.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/config.py) — `FactoryConfig` & `DeterministicIdFactory`
  - [`factory/pipeline.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/pipeline.py) — Orchestrator
  - `factory/schemas/`: [`common.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/schemas/common.py), [`erp.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/schemas/erp.py), [`dms.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/schemas/dms.py), [`qms.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/schemas/qms.py), [`mail.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/schemas/mail.py)
  - `factory/exporters/`: [`checksums.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/checksums.py), [`json_exporter.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/json_exporter.py), [`csv_exporter.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/csv_exporter.py), [`pdf_exporter.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/pdf_exporter.py), [`xlsx_exporter.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/xlsx_exporter.py), [`docx_exporter.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/docx_exporter.py), [`email_exporter.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/exporters/email_exporter.py)
  - `factory/scenarios/`: [`manufacturing_world.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/scenarios/manufacturing_world.py)
  - `factory/generators/`: [`apex_erp_generator.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/generators/apex_erp_generator.py), [`apex_dms_generator.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/generators/apex_dms_generator.py), [`apex_qms_generator.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/generators/apex_qms_generator.py), [`apex_mail_generator.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/generators/apex_mail_generator.py)
  - `factory/manifests/`: [`manifest_builder.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/factory/manifests/manifest_builder.py)
  - `tests/`: [`test_synthetic_data_factory.py`](file:///c:/Users/Uday/Desktop/POC_December/applications/synthetic-data-factory/tests/test_synthetic_data_factory.py)
- **Generated Dataset (`data/manufacturing_demo/`):** 129 source artifacts + [`scenario_manifest.json`](file:///c:/Users/Uday/Desktop/POC_December/data/manufacturing_demo/scenario_manifest.json) (130 files total).

---

## 3. Manufacturing Scenario Description

- **Fictional Buyer Organization:** `Helios Precision Manufacturing Corp.` (`org-helios-mfg-001`, domain `helios-mfg.example`) operating 3 plants (`PLT-DET-01` Detroit, `PLT-AUS-02` Austin, `PLT-MUC-03` Bavaria).
- **Five Fictional Suppliers (`.example` domains, zero real-world companies or PII):**
  1. `SUP-1001` — **Kestrel Precision Foundry Ltd.** (`USD`, `PLT-DET-01`) — CNC Hydraulic Valve Manifolds (`SKU-HV-4420`), Precision Bearing Housings (`SKU-BR-1180`)
  2. `SUP-1002` — **Nordvik Specialty Alloys AG** (`USD`, `PLT-MUC-03`) — 7075-T6 Aluminum Billets (`SKU-AL-7075`), 316L Stainless Coils (`SKU-SS-316L`)
  3. `SUP-1003` — **Valen Industrial Coatings Inc.** (`USD`, `PLT-AUS-02`) — Plasma Thermal Barrier Coating Kits (`SKU-CT-900`)
  4. `SUP-1004` — **Solarix Motion Systems GmbH** (`EUR`, `PLT-MUC-03`) — High-Torque Servo Actuator Modules (`SKU-ACT-520`)
  5. `SUP-1005` — **Meridian Fasteners & Forgings Co.** (`USD`, `PLT-DET-01`) — Titanium Torque Bolt Kits (`SKU-FST-880`), Forged Drive Shaft Blanks (`SKU-SHF-310`)

---

## 4. Generated Record Counts by Source (`--seed 20260101 --scale 1`)

| Source System | Record Type | Count |
|---|---|---:|
| **ApexERP** | Suppliers | 5 |
| **ApexERP** | Purchase Orders / PO Lines | 11 / 11 |
| **ApexERP** | Goods Receipt Notes (GRNs) | 11 |
| **ApexERP** | Standard Supplier Invoices | 12 |
| **ApexERP** | Credit & Debit Notes (`CRN-2026-001`, `DBN-2026-001`) | 2 |
| **ApexERP** | Payments | 3 |
| **ApexDMS** | Contracts | 6 |
| **ApexDMS** | Contract Amendments (1 executed, 1 unsigned draft) | 2 |
| **ApexDMS** | Contract Versions | 7 |
| **ApexDMS** | Controlled Documents (metadata + files) | 14 |
| **ApexQMS** | Quality Inspections | 10 |
| **ApexQMS** | Defects | 3 |
| **ApexQMS** | Non-Conformance Reports (NCRs) | 3 |
| **ApexQMS** | Corrective Actions (CAPAs) | 3 |
| **ApexQMS** | Quality Certificates | 10 |
| **ApexMail** | Email Threads | 11 |
| **ApexMail** | Email Messages | 21 |
| **ApexMail** | PDF Attachments | 5 |

---

## 5. Generated File Counts by Format

| Format | Count | Where Produced |
|---|---:|---|
| **PDF** | 54 | ApexERP POs & Invoices/Notes (25), ApexDMS Contracts/Amendments/DNs/Certs (11), ApexQMS Inspection & NCR Reports (13), ApexMail Attachments (5) |
| **EML** | 21 | ApexMail RFC 5322 MIME messages (with embedded PDF attachments where applicable) |
| **HTML** | 21 | ApexMail renderable HTML message copies |
| **JSON** | 20 | Structured source records across all 4 systems (+ `scenario_manifest.json` at root = 21 total JSON files) |
| **CSV** | 8 | ApexERP tabular exports (5) + ApexQMS tabular exports (3) |
| **XLSX** | 3 | ApexERP multi-sheet ledger (1), ApexDMS Master Commercial Schedule (1), ApexQMS quality register (1) |
| **DOCX** | 2 | ApexDMS executed amendment (`AMD-2026-001`) & unsigned conflicting draft (`AMD-2026-DRAFT-004`) |
| **Total** | **129** | (+ `scenario_manifest.json` = **130 files** in `data/manufacturing_demo/`) |

---

## 6. Identifier and Relationship Strategy

- **Deterministic UUIDs:** `DeterministicIdFactory.stable_uuid(namespace, key)` derives repeatable UUIDs from `SHA-256(f"{seed}:{tenant_id}:{namespace}:{key}")`.
- **Stable Human-Readable Cross-System Keys:** `SUP-1001..1005`, `CTR-2025-1001..1005` / `CTR-2023-1004` / `CTR-2026-1004R`, `AMD-2026-001`, `PO-2026-1001..1011`, `GRN-2026-1001..1011` (`1002A`/`1002B`), `INS-2026-1001..1011`, `NCR-2026-001..003`, `CAPA-2026-001..003`, `INV-2026-1001..1011`, `CRN-2026-001`, `DBN-2026-001`, `PAY-2026-*`, `DMS-*`, `THR-2026-001..011`, `THR-2026-*-M01/M02`.
- **Mandatory Provenance Fields on Every Record:** `source_record_id`, `source_system_code`, `tenant_id`, `scenario_id`, `created_at`, `updated_at`, `record_version`, and `related_refs`.

---

## 7. Scenario Manifest Details (`scenario_manifest.json`)

| Scenario | Category | Intended Synthetic Business Condition |
|---|---|---|
| `SCN-01` | `COMPLIANT` | Clean match: PO (500 EA @ `$412.00`), GRN, QMS acceptance (500/500), Invoice (`$206,000.00`), Payment (`PAY-2026-1001`) |
| `SCN-02` | `NON_COMPLIANT` | Multi-GRN (`600` + `300`), QMS `560` accepted / `40` rejected (`NCR-2026-001`, `CAPA-2026-001`), `300` quality-pending, `100` undelivered; Invoice bills `900 EA` + partial Credit Note `CRN-2026-001` (`-$16,480.00`) |
| `SCN-03` | `NON_COMPLIANT` | Invoice unit price `$4,032.00/MT` (+5.0% unauthorized energy surcharge) vs contracted `$3,840.00/MT` (`+$9,600.00` overbill) |
| `SCN-04` | `NON_COMPLIANT` | Duplicate invoice `INV-2026-1004B` (`$96,000.00`) resubmitted against already-paid `INV-2026-1004A` (`PAY-2026-1004`) |
| `SCN-05` | `EVIDENCE_INSUFFICIENT` | `INV-2026-1005` (`$59,600.00`) submitted with **zero GRN** and **zero QMS inspection** |
| `SCN-06` | `NON_COMPLIANT` | Critical quality rejection (`350/1,200 EA` delamination), `NCR-2026-002`, `CAPA-2026-002`, buyer Debit Note `DBN-2026-001` (`-$26,075.00`) |
| `SCN-07` | `NON_COMPLIANT` | Expired contract `CTR-2023-1004` (expired `2025-12-31`) + conflicting unsigned draft `AMD-2026-DRAFT-004` (`EUR 650.00/EA`) billed on `INV-2026-1007` |
| `SCN-08` | `COMPLIANT` | Executed bilateral amendment `AMD-2026-001` (`v2.0`, `$2,810.00/MT` effective `2026-03-01`) governing `PO-2026-1008` and `INV-2026-1008` |
| `SCN-09` | `NON_COMPLIANT` | Supplier delivery delay: `GRN-2026-1009` received **21 days late** (exceeding 5-day grace window; SLA LD eligible) |
| `SCN-10` | `EVIDENCE_INSUFFICIENT` | Short delivery (`140` received vs `150` billed) with two outbound emails and **zero supplier response** (`supplier_responded: false`) |
| `SCN-11` | `CONFLICTING_EVIDENCE` | Cross-system contradiction: ERP GRN=`400`, DMS signed DN=`360`, QMS=`340` accepted / `20` rejected (`NCR-2026-003`), Mail claims `400` passed, Invoice bills `400` |

---

## 8 & 9. Data Consistency, File Validity & Checksum Test Results

- **Command:** `backend\.venv\Scripts\pytest.exe applications/synthetic-data-factory/tests/test_synthetic_data_factory.py -v --tb=short`
- **Result:** **7 passed, 0 failed, 0 skipped** (`1.89s`)
  - `test_01_all_source_records_reference_valid_suppliers_and_provenance` — **PASSED** (validates all 5+ suppliers, provenance fields, and unique `source_record_id` across all 4 systems).
  - `test_02_contract_po_grn_invoice_payment_relationships` — **PASSED** (validates contract/PO/GRN/invoice/credit-debit-note/payment links).
  - `test_03_qms_inspections_ncrs_capas_and_certs_resolve` — **PASSED** (validates QMS references to suppliers, POs, GRNs, NCRs, CAPAs, certs).
  - `test_04_email_threads_messages_and_attachments_resolve` — **PASSED** (validates thread chains, RFC `In-Reply-To`, `.eml` parsing, and exact byte-for-byte SHA-256 match between saved PDF attachments and MIME parts inside `.eml`).
  - `test_05_all_manifest_files_exist_checksums_match_and_formats_are_valid` — **PASSED** (verifies all 129 files exist, SHA-256 checksums & sizes match, and every PDF/XLSX/DOCX/CSV/EML/HTML/JSON file parses cleanly).
  - `test_06_positive_and_negative_scenarios_and_uniqueness` — **PASSED** (verifies all 4 categories, `SCN-01..SCN-11`, `SCN-05` missing GRN, `SCN-10` missing reply, and identifier uniqueness).
  - `test_07_deterministic_regeneration_and_configurable_scale` — **PASSED** (confirms two independent runs with seed `20260101` emit byte-for-byte identical `scenario_manifest.json` & checksums, and `--scale 3` produces 13 clean scenarios with zero duplicate IDs).

---

## 10. Known Limitations

1. **No Live Source-System APIs or Databases Yet (Planned):** Generated records and files currently reside on disk under `data/manufacturing_demo/`. Loading them into the four independent PostgreSQL databases (`apex_erp`, `apex_dms`, `apex_qms`, `apex_mail`) and serving them through FastAPI REST/webhook providers is planned for Phase 1, Task 2+.
2. **PDF Styling Simplicity:** The pure-Python PDF 1.4 exporter prioritizes zero-dependency determinism, text extractability, and spec compliance over complex graphical branding/tables.
3. **Scale Expansion Pattern:** `--scale N > 1` currently adds deterministic compliant orders (`SCN-EX-01..`); future iterations can add parameterized distributions of non-compliant scenarios if load-testing is needed.

---

## 11. Recommended Next Task

**Phase 1, Task 2 — Multi-Database Provisioning & Independent Source-System Providers (`ApexERP`, `ApexDMS`, `ApexQMS`, `ApexMail`):**
Provision the 4 independent source PostgreSQL databases and credentials in Docker Compose, build the 4 lightweight FastAPI source services seeded directly from `data/manufacturing_demo/`, and expose their operational REST APIs, downloadable file endpoints, and transactional outbox / incremental sync endpoints — before wiring them to SCC's Integration Gateway in Phase 2.
