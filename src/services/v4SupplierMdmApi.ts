/** Live FastAPI client for SCC V4 Wave 2 Supplier MDM (`/api/v1/v4/suppliers`). */

import { apiRequest } from "./apiClient";
import type { V4SupplierHierarchyBundle } from "../types/v4SupplierMdm";

export async function fetchV4SupplierHierarchy(): Promise<V4SupplierHierarchyBundle> {
  const res = await apiRequest<V4SupplierHierarchyBundle>("/v4/suppliers/hierarchy");
  return res.data;
}
