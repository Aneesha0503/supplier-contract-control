# Task 2D.3.7-R1 — Financial Exposure Display Correction Report

**Product:** SCC — Supplier Contract Control  
**Date:** 2026-12-17  
**Branch:** `main` (uncommitted local working tree; **no commit or push performed**)

---

## 1. Issue & Root Cause

In `src/services/assuranceEngineService.ts` (`listRuns()`), live backend evaluations from `GET /api/v1/assurance/evaluations` were mapped with `calculatedExposureUsd: 0` instead of preserving `ev.calculatedExposure` (`DecimalString`) or representing missing exposure as `null`. Because `0` is a valid financial value, this rendered unavailable exposure as `\$0.00` in dependent UI components.

---

## 2. Files Changed

### Modified
1. [src/types/engine.ts](file:///c:/Users/Uday/Desktop/POC_December/src/types/engine.ts) — added `calculatedExposure?: string | null` and `currency?: string | null` to `AssuranceEngineRun`, and changed `calculatedExposureUsd` from `number` to `number | null`.
2. [src/services/assuranceEngineService.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/assuranceEngineService.ts) — preserved `ev.calculatedExposure` verbatim as a trimmed decimal string (or `null` when missing/blank), stored `ev.currency ?? null`, set `calculatedExposureUsd: null` for live runs, and exported string-only `formatRunExposure()` (zero `Number()` or `parseFloat()` calls; returns `{ text: '—', isPositive: false }` when unavailable).
3. [src/features/settings/components/DataSourcesIntegrationsTab.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/settings/components/DataSourcesIntegrationsTab.tsx) — rendered `formatRunExposure(row.original)` in the `Exposure` column and removed the unused `formatCurrency` import.
4. [src/features/assurance-cases/components/OnDemandInvestigationDialog.tsx](file:///c:/Users/Uday/Desktop/POC_December/src/features/assurance-cases/components/OnDemandInvestigationDialog.tsx) — rendered `formatRunExposure(runResult).text` instead of `formatCurrency(runResult.calculatedExposureUsd)`.
5. [src/mocks/mockRepository.ts](file:///c:/Users/Uday/Desktop/POC_December/src/mocks/mockRepository.ts) — initially null-coalesced `run.calculatedExposureUsd ?? 0` in R1; **replaced in R2** with an explicit `if (run.calculatedExposureUsd === null)` guard that throws instead of converting missing exposure to `0` (see Section 5).

### Created
6. [src/services/__tests__/assuranceEngineService.test.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/__tests__/assuranceEngineService.test.ts) — **2 Vitest regression tests** covering actual zero (`"0.0000"` → `"0.0000 USD"`, `isPositive: false`), positive (`"123456.7890"` → `"123,456.7890 USD"`, `isPositive: true`), unavailable/null/blank (`null` / `"   "` → `"—"`, `isPositive: false`), high-precision decimal-string preservation (`"9999999999999999.1234"` + `"EUR"`), and a static guard confirming zero `Number(` or `parseFloat(` calls in `assuranceEngineService.ts`.
7. [docs/architecture/task_2d_3_7_r1_exposure_display_correction_report.md](file:///c:/Users/Uday/Desktop/POC_December/docs/architecture/task_2d_3_7_r1_exposure_display_correction_report.md) — this report.

---

## 3. Verification Results (`task-3246`)

- `npm test -- --run`: **9 test files passed (9), 48 tests passed (48), 0 failed** in `1.89s`.
- `npm run lint` (`tsc --noEmit`): **0 errors**.
- `npm run build` (`tsc -b && vite build`): **PASSED in `7.15s`** (`2248` modules transformed, exit code `0`).

---

## 4. Scope & Git Safety Confirmations

- **No unrelated files were modified** (zero backend Python files, migrations, database models, financial engines, or dependencies were changed).
- **No `git commit` or `git push` was performed.**

---

## 5. Task 2D.3.7-R2 — Type Cleanup Addendum

### Full `calculatedExposureUsd` Audit
- **UI components (`src/features/`, `src/components/`):** **0** references to `calculatedExposureUsd`. Both `DataSourcesIntegrationsTab.tsx` and `OnDemandInvestigationDialog.tsx` use string-only `formatRunExposure()`, which never interprets `null` as `0`.
- **Remaining references (all non-UI):**
  - `src/types/engine.ts:59` — legacy nullable field `calculatedExposureUsd: number | null`.
  - `src/services/assuranceEngineService.ts` — explicitly sets `calculatedExposureUsd: null` on live runs and only falls back to it in `formatRunExposure()` when `typeof === 'number'`.
  - `src/mocks/engineData.ts` — 5 concrete numeric fixture literals (`213988`, `0`, `0`, `124600`, `27200`).
  - `src/mocks/mockRepository.ts` — `calculatedExposureUsd: totalVariance` (line 1195) and `openCaseFromRun` (lines 1229–1240).
  - `src/services/__tests__/assuranceEngineService.test.ts` — regression assertions.

### R2 Changes
1. [src/mocks/mockRepository.ts](file:///c:/Users/Uday/Desktop/POC_December/src/mocks/mockRepository.ts#L1229-L1240) — removed both `?? 0` fallbacks and added an explicit `if (run.calculatedExposureUsd === null) throw new Error(...)` guard so missing exposure is never converted into `0`.
2. [src/services/__tests__/assuranceEngineService.test.ts](file:///c:/Users/Uday/Desktop/POC_December/src/services/__tests__/assuranceEngineService.test.ts) — expanded to **3 tests**, adding coverage for legacy numeric `0` (`"0 USD"`), missing fields (`"—"`), negative decimal strings with explicit currency (`"-500.0000 GBP"`), and static guards confirming zero `calculatedExposureUsd` in `src/features/` & `src/components/` and zero `calculatedExposureUsd ?? 0` in `src/mocks/mockRepository.ts`.

### R2 Verification Results (`task-3260`)
- `npm test -- --run`: **9 test files passed (9), 49 tests passed (49), 0 failed** in `2.02s`.
- `npm run lint` (`tsc --noEmit`): **0 errors**.
- `npm run build` (`tsc -b && vite build`): **PASSED in `7.88s`** (`2248` modules transformed, exit code `0`).
