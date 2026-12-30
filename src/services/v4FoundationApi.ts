/** Live FastAPI client for SCC V4 Wave 1 Foundation (`/api/v1/v4/foundation`). */

import { apiRequest } from "./apiClient";
import type {
  V4ApprovalMatrix,
  V4BusinessUnit,
  V4OrgHierarchyBundle,
  V4ReferenceDataBundle,
  V4ToleranceProfile,
} from "../types/v4Foundation";

export async function fetchV4ReferenceData(): Promise<V4ReferenceDataBundle> {
  const res = await apiRequest<V4ReferenceDataBundle>("/v4/foundation/reference-data");
  return res.data;
}

export async function fetchV4OrgHierarchy(): Promise<V4OrgHierarchyBundle> {
  const res = await apiRequest<V4OrgHierarchyBundle>("/v4/foundation/hierarchy");
  return res.data;
}

export async function createV4BusinessUnit(payload: {
  corporate_org_id: string;
  unit_code: string;
  name: string;
  cost_center?: string;
}): Promise<V4BusinessUnit> {
  const res = await apiRequest<V4BusinessUnit>("/v4/foundation/business-units", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return res.data;
}

export async function fetchV4ToleranceProfiles(): Promise<V4ToleranceProfile[]> {
  const res = await apiRequest<V4ToleranceProfile[]>("/v4/foundation/tolerance-profiles");
  return res.data;
}

export async function fetchV4ApprovalMatrices(): Promise<V4ApprovalMatrix[]> {
  const res = await apiRequest<V4ApprovalMatrix[]>("/v4/foundation/approval-matrices");
  return res.data;
}
