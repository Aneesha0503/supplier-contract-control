/** Live FastAPI client for SCC V4 Wave 5 Global Automotive (`/api/v1/v4/global-automotive`). */

import { apiRequest } from "./apiClient";
import type { V4FxRateRecord, V4SanctionsScreeningSummary } from "../types/v4GlobalAutomotive";

export async function recordV4FxRate(payload: {
  provider_source: string;
  base_currency_code: string;
  quote_currency_code: string;
  fixing_date: string;
  exchange_rate: string;
  source_version: string;
}): Promise<V4FxRateRecord> {
  const res = await apiRequest<V4FxRateRecord>("/v4/global-automotive/fx-rates", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return res.data;
}

export async function recordV4SanctionsScreening(payload: {
  screening_code: string;
  supplier_legal_entity_id: string;
  list_provider: string;
  list_version: string;
  match_score: string;
  matched_name: string;
}): Promise<V4SanctionsScreeningSummary> {
  const res = await apiRequest<V4SanctionsScreeningSummary>("/v4/global-automotive/sanctions/screenings", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return res.data;
}
