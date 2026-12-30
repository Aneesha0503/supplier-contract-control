/** Live FastAPI client for SCC V4 Wave 3 Contracts & Document Versions (`/api/v1/v4/contracts`). */

import { apiRequest } from "./apiClient";
import type { V4ContractOverview, V4DocumentVersion, V4ResolvedLinePrice } from "../types/v4Contracts";

export async function fetchV4ContractOverview(contractId: string): Promise<V4ContractOverview> {
  const res = await apiRequest<V4ContractOverview>(`/v4/contracts/${contractId}/v4-overview`);
  return res.data;
}

export async function resolveV4LinePrice(lineId: string, asOf: string): Promise<V4ResolvedLinePrice> {
  const res = await apiRequest<V4ResolvedLinePrice>(`/v4/contracts/lines/${lineId}/resolve-price?as_of=${encodeURIComponent(asOf)}`);
  return res.data;
}

export async function fetchV4DocumentVersions(documentId: string): Promise<V4DocumentVersion[]> {
  const res = await apiRequest<V4DocumentVersion[]>(`/v4/contracts/documents/${documentId}/versions`);
  return res.data;
}
