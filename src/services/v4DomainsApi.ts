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


// ── Wave 7B Canonical 21-Domain V4 Workflow APIs ─────────────────────────────

export interface CanonicalWorkflowOverview {
  schemaArchitecture: string;
  sharedDomains: string[];
  sccOwnedDomains: string[];
  workflows: {
    supplierManagement: { suppliers: number; legalEntities: number; sites: number };
    contractsAndVersioning: {
      contracts: number;
      contractVersions: number;
      contractAmendments: number;
      documentAssets: number;
    };
    obligationsAndEvidence: { obligations: number; evidenceItems: number };
    assuranceAndEvaluation: {
      assuranceCases: number;
      evaluationResults: number;
      evaluationRuns: number;
    };
    operationsAndFinance: {
      purchaseOrders: number;
      serviceEntries: number;
      qualityInspections: number;
      maintenanceWorkOrders: number;
      invoices: number;
      riskExposures: number;
    };
    configurationAndAnalytics: { configurationSets: number; metricSnapshots: number };
  };
}

export interface CanonicalSupplierItem {
  id: string;
  supplierNumber: string;
  legalName: string;
  lifecycleStatus: string;
  createdAt: string;
}

export interface CanonicalContractItem {
  id: string;
  contractNumber: string;
  title: string;
  contractFamily: string;
  primarySupplierId: string;
  currency: string;
  status: string;
  createdAt: string;
}

export interface CanonicalObligationItem {
  id: string;
  recordCode: string | null;
  title: string | null;
  status: string;
  contractId: string | null;
  contractVersionId: string | null;
  clauseRef: string | null;
  payload: Record<string, unknown>;
}

export interface CanonicalEvidenceItem {
  id: string;
  recordCode: string | null;
  title: string | null;
  status: string;
  obligationId: string | null;
  provenanceHash: string | null;
  payload: Record<string, unknown>;
}

export interface CanonicalAssuranceCaseItem {
  id: string;
  recordCode: string | null;
  title: string | null;
  status: string;
  supplierId: string | null;
  contractId: string | null;
  obligationId: string | null;
  claimAmount: string | null;
  payload: Record<string, unknown>;
}

export async function getCanonicalWorkflowOverview(): Promise<CanonicalWorkflowOverview> {
  const res = await apiRequest<CanonicalWorkflowOverview>('/v4/domains/canonical/workflows/overview');
  return res.data;
}

export async function listCanonicalSuppliers(limit = 50): Promise<{ total: number; items: CanonicalSupplierItem[] }> {
  const res = await apiRequest<{ total: number; items: CanonicalSupplierItem[] }>(
    `/v4/domains/canonical/suppliers?limit=${limit}`,
  );
  return res.data;
}

export async function listCanonicalContracts(limit = 50): Promise<{ total: number; items: CanonicalContractItem[] }> {
  const res = await apiRequest<{ total: number; items: CanonicalContractItem[] }>(
    `/v4/domains/canonical/contracts?limit=${limit}`,
  );
  return res.data;
}

export async function listCanonicalObligations(
  limit = 50,
): Promise<{ total: number; items: CanonicalObligationItem[] }> {
  const res = await apiRequest<{ total: number; items: CanonicalObligationItem[] }>(
    `/v4/domains/canonical/obligations?limit=${limit}`,
  );
  return res.data;
}

export async function createCanonicalObligation(payload: {
  record_code: string;
  title: string;
  status?: string;
  contract_id?: string | null;
  clause_ref?: string | null;
  payload_json?: Record<string, unknown>;
}): Promise<{ id: string; recordCode: string; title: string; status: string }> {
  const res = await apiRequest<{ id: string; recordCode: string; title: string; status: string }>(
    '/v4/domains/canonical/obligations',
    { method: 'POST', body: JSON.stringify(payload) },
  );
  return res.data;
}

export async function listCanonicalEvidence(limit = 50): Promise<{ total: number; items: CanonicalEvidenceItem[] }> {
  const res = await apiRequest<{ total: number; items: CanonicalEvidenceItem[] }>(
    `/v4/domains/canonical/evidence?limit=${limit}`,
  );
  return res.data;
}

export async function createCanonicalEvidence(payload: {
  record_code: string;
  title: string;
  status?: string;
  obligation_id?: string | null;
  provenance_hash?: string | null;
  payload_json?: Record<string, unknown>;
}): Promise<{ id: string; recordCode: string; title: string; status: string; provenanceHash: string | null }> {
  const res = await apiRequest<{
    id: string;
    recordCode: string;
    title: string;
    status: string;
    provenanceHash: string | null;
  }>('/v4/domains/canonical/evidence', { method: 'POST', body: JSON.stringify(payload) });
  return res.data;
}

export async function listCanonicalAssuranceCases(
  limit = 50,
): Promise<{ total: number; items: CanonicalAssuranceCaseItem[] }> {
  const res = await apiRequest<{ total: number; items: CanonicalAssuranceCaseItem[] }>(
    `/v4/domains/canonical/assurance/cases?limit=${limit}`,
  );
  return res.data;
}

export async function createCanonicalAssuranceCase(payload: {
  record_code: string;
  title: string;
  status?: string;
  supplier_id?: string | null;
  contract_id?: string | null;
  obligation_id?: string | null;
  claim_amount?: string | null;
  payload_json?: Record<string, unknown>;
}): Promise<{ id: string; recordCode: string; title: string; status: string }> {
  const res = await apiRequest<{ id: string; recordCode: string; title: string; status: string }>(
    '/v4/domains/canonical/assurance/cases',
    { method: 'POST', body: JSON.stringify(payload) },
  );
  return res.data;
}
