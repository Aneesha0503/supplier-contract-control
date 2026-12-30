/** SCC V4 Wave 5 — Global Automotive: EAM, Warranty, Trade Tariffs, FX & Sanctions Types. */

export interface V4FxRateRecord {
  id: string;
  pair: string;
  fixingDate: string;
  exchangeRate: string;
  sourceVersion: string;
}

export interface V4SanctionsScreeningSummary {
  id: string;
  screeningCode: string;
  reviewStatus: string;
}
