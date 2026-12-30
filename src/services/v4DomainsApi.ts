import { apiRequest } from './apiClient';

export interface V4DomainEntityInfo {
  tableName: string;
  entityName: string;
  appendOnly: boolean;
}

export interface V4DomainCatalogResponse {
  schemaVersion: string;
  totalCanonicalTables: number;
  totalV4Tables: number;
  completeCoveragePct: string;
  dynamicEndpointTables: number;
  domains: Record<string, V4DomainEntityInfo[]>;
}

export interface V4DomainRecordItem {
  id: string;
  recordCode: string;
  name: string;
  status: string;
  currencyCode: string | null;
  amountValue: string | null;
  quantityValue: string | null;
  effectiveFrom: string | null;
  effectiveTo: string | null;
  correlationLinkId: string | null;
  attributes: Record<string, unknown>;
  createdAt: string | null;
}

export interface V4DomainRecordsResponse {
  domain: string;
  entityTable: string;
  total: number;
  items: V4DomainRecordItem[];
}

export async function getV4DomainCatalog(): Promise<V4DomainCatalogResponse> {
  const res = await apiRequest<V4DomainCatalogResponse>('/v4/domains/catalog');
  return res.data;
}

export async function listV4DomainRecords(
  entityTable: string,
  limit = 50,
): Promise<V4DomainRecordsResponse> {
  const res = await apiRequest<V4DomainRecordsResponse>(
    `/v4/domains/${encodeURIComponent(entityTable)}?limit=${limit}`,
  );
  return res.data;
}

export interface V4RuleFindingItem {
  findingId: string;
  evidenceAssessmentId: string;
  findingCode: string;
  scenarioCode: string;
  ruleId: string;
  severity: string;
  sourceTable: string;
  sourceRecordCode: string;
  financialExposureAmount: string;
  currencyCode: string;
  explanation: string;
}

export interface V4RuleRunResponse {
  evaluationRunId: string;
  runCode: string;
  asOfDate: string;
  scenariosEvaluated: string[];
  findingsCount: number;
  totalExposureAmount: string;
  findings: V4RuleFindingItem[];
}

export async function runV4DomainRules(payload?: {
  as_of_date?: string;
  scenarios?: string[];
}): Promise<V4RuleRunResponse> {
  const res = await apiRequest<V4RuleRunResponse>('/v4/domains/evaluate/rules', {
    method: 'POST',
    body: JSON.stringify(payload ?? {}),
  });
  return res.data;
}

export async function createV4DomainRecord(
  entityTable: string,
  payload: {
    record_code: string;
    name: string;
    status?: string;
    currency_code?: string;
    amount_value?: string;
    quantity_value?: string;
    description?: string;
    attributes_json?: Record<string, unknown>;
  },
): Promise<{ id: string; domain: string; entityTable: string; recordCode: string; name: string; status: string }> {
  const res = await apiRequest<{
    id: string;
    domain: string;
    entityTable: string;
    recordCode: string;
    name: string;
    status: string;
  }>(`/v4/domains/${encodeURIComponent(entityTable)}`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
  return res.data;
}
