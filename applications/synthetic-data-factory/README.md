# SCC Synthetic Enterprise Data Factory

Generates deterministic, cross-referenced manufacturing enterprise datasets for the four independent source-system providers:

- **ApexERP** (`records/` JSON + `documents/` PDF, CSV, XLSX)
- **ApexDMS** (`records/` JSON + `documents/` PDF, DOCX, XLSX)
- **ApexQMS** (`records/` JSON + `documents/` PDF, XLSX, CSV)
- **ApexMail** (`records/` JSON + `messages/` EML, HTML + `attachments/` PDF)

## Usage

```bash
python applications/synthetic-data-factory/run_factory.py --seed 20260101 --scale 1 --output-dir data/manufacturing_demo
```

## Running Verification Tests

```bash
backend/.venv/Scripts/pytest.exe applications/synthetic-data-factory/tests/test_synthetic_data_factory.py -v
```
