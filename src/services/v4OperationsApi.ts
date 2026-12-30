/** Live FastAPI client for SCC V4 Wave 4 Operations & Analytics (`/api/v1/v4/operations`). */

import { apiRequest } from "./apiClient";
import type { V4CreditEntitlementSummary, V4SpendFactSummary } from "../types/v4Operations";

export interface V4OperationsSummaryBundle {
  findings: Array<{
    id: string;
    findingCode: string;
    ruleId: string;
    scenarioCode: string;
    severity: string;
    status: string;
    financialExposureAmount: string;
    currencyCode: string;
    explanation: string;
  }>;
  creditEntitlements: Array<V4CreditEntitlementSummary & { currencyCode: string; dueDate: string }>;
  communicationThreads: Array<{
    id: string;
    threadCode: string;
    subject: string;
    channel: string;
    status: string;
  }>;
  monitoringRules: Array<{
    id: string;
    ruleCode: string;
    name: string;
    monitorType: string;
    leadTimeDays: number;
    severity: string;
  }>;
  monitoringAlerts: Array<{
    id: string;
    subjectEntityType: string;
    dueDate: string;
    status: string;
    alertMessage: string;
  }>;
  spendFacts: Array<
    V4SpendFactSummary & {
      currencyCode: string;
      poCommittedAmount: string;
      grnAcceptedAmount: string;
      paidAmount: string;
    }
  >;
}

export async function fetchV4OperationsSummary(): Promise<V4OperationsSummaryBundle> {
  const res = await apiRequest<V4OperationsSummaryBundle>("/v4/operations/summary");
  return res.data;
}

export async function createV4CreditEntitlement(payload: {
  entitlement_code: string;
  entitled_amount: string;
  currency_code?: string;
  due_date: string;
}): Promise<V4CreditEntitlementSummary> {
  const res = await apiRequest<V4CreditEntitlementSummary>("/v4/operations/credit-entitlements", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return res.data;
}

export async function recordV4SpendFact(payload: {
  period_month: string;
  invoiced_amount: string;
  credited_amount: string;
  paid_amount: string;
}): Promise<V4SpendFactSummary> {
  const res = await apiRequest<V4SpendFactSummary>("/v4/operations/analytics/spend-facts", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return res.data;
}
