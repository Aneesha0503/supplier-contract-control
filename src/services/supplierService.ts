import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type {
  AssuranceCase,
  ComplianceException,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
} from '@/types/assurance'
import type { Contract } from '@/types/contract'
import type { CreateSupplierPayload, Supplier, SupplierFilters } from '@/types/supplier'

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
      mockHandler: () => {
        const search = filters.search?.trim().toLowerCase()
        return mockRepository.getSuppliers().filter((s) => {
          if (filters.status && filters.status !== 'ALL' && s.status !== filters.status) return false
          if (filters.tier && filters.tier !== 'ALL' && s.tier !== filters.tier) return false
          if (filters.riskLevel && filters.riskLevel !== 'ALL' && s.riskLevel !== filters.riskLevel)
            return false
          if (filters.category && filters.category !== 'ALL' && s.category !== filters.category)
            return false
          if (search) {
            const haystack = `${s.legalName} ${s.code} ${s.country} ${s.category} ${s.accountOwner}`.toLowerCase()
            if (!haystack.includes(search)) return false
          }
          return true
        })
      },
    })
  },

  async getDetail(supplierId: string, signal?: AbortSignal): Promise<ApiResponse<SupplierDetailDto>> {
    return apiRequest<SupplierDetailDto>(`/suppliers/${supplierId}`, {
      method: 'GET',
      signal,
      mockHandler: () => {
        const supplier = mockRepository.getSupplierById(supplierId)
        if (!supplier) {
          throw new Error(`Supplier "${supplierId}" was not found.`)
        }
        return {
          supplier,
          contracts: mockRepository.getContracts().filter((c) => c.supplierId === supplierId),
          exceptions: mockRepository.getExceptions().filter((e) => e.supplierId === supplierId),
          goodsReceipts: mockRepository
            .getGoodsReceipts()
            .filter((g) => g.supplierId === supplierId),
          workOrders: mockRepository.getWorkOrders().filter((w) => w.supplierId === supplierId),
          assuranceCases: mockRepository
            .getAssuranceCases()
            .filter((c) => c.supplierId === supplierId),
        }
      },
    })
  },

  async create(payload: CreateSupplierPayload): Promise<ApiResponse<Supplier>> {
    return apiRequest<Supplier>('/suppliers', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.createSupplier(payload),
    })
  },
}
