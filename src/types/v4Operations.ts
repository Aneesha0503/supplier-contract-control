/** SCC V4 Wave 4 — Assurance Findings, A01 Credit Recovery, Outbound Communication, Monitoring & Spend Facts Types. */

export interface V4CreditEntitlementSummary {
  id: string;
  entitlementCode: string;
  entitledAmount: string;
  appliedAmount: string;
  remainingAmount: string;
  status: string;
}

export interface V4SpendFactSummary {
  id: string;
  periodMonth: string;
  invoicedAmount: string;
  creditedAmount: string;
  netReconciledSpend: string;
}
