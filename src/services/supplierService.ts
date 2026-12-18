import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type {
  AssuranceCase,
  ComplianceException,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
} from '@/types/assurance'
import type { Contract } from '@/types/contract'
import type {
  CreateSupplierPayload,
  Supplier,
  SupplierFilters,
  SupplierGovernancePatchPayload,
} from '@/types/supplier'

export interface SupplierDetailDto {
  supplier: Supplier
  contracts: Contract[]
  exceptions: ComplianceException[]
  goodsReceipts: GoodsReceiptRecord[]
  workOrders: MaintenanceWorkOrder[]
  assuranceCases: AssuranceCase[]
}

export const supplierService = {
  async list(filters: SupplierFilters = {}, signal?: AbortSignal): Promise<ApiResponse<Supplier[]>> {
    return apiRequest<Supplier[]>('/suppliers', {
      method: 'GET',
      query: {
        search: filters.search,
        status: filters.status,
        tier: filters.tier,
        risk_level: filters.riskLevel,
        category: filters.category,
      },
      signal,
    })
  },

  async getDetail(supplierId: string, signal?: AbortSignal): Promise<ApiResponse<SupplierDetailDto>> {
    return apiRequest<SupplierDetailDto>(`/suppliers/${supplierId}`, {
      method: 'GET',
      signal,
    })
  },

  async create(payload: CreateSupplierPayload): Promise<ApiResponse<Supplier>> {
    return apiRequest<Supplier>('/suppliers', {
      method: 'POST',
      body: payload,
    })
  },

  async updateGovernance(
    supplierId: string,
    payload: SupplierGovernancePatchPayload
  ): Promise<ApiResponse<Supplier>> {
    return apiRequest<Supplier>(`/suppliers/${encodeURIComponent(supplierId)}`, {
      method: 'PATCH',
      body: payload,
    })
  },
}
