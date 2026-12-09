import {
  calculateContractUtilizationPct,
  calculateDaysUntilExpiration,
  calculatePriceScheduleVariance,
} from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type {
  AssuranceCase,
  ComplianceException,
  GoodsReceiptRecord,
  MaintenanceWorkOrder,
} from '@/types/assurance'
import type {
  Contract,
  ContractFilters,
  CreateContractPayload,
  PriceScheduleItem,
} from '@/types/contract'
import type { RepositoryDocument } from '@/types/governance'
import type { ContractAmendmentVersion } from '@/types/completeness'

export interface EnrichedPriceScheduleItem extends PriceScheduleItem {
  unitDeltaUsd: number
  variancePct: number
  exceedsTolerance: boolean
  estimatedImpactUsd: number
}

export interface ContractDetailDto {
  contract: Contract
  utilizationPct: number
  daysUntilExpiration: number
  enrichedPriceSchedule: EnrichedPriceScheduleItem[]
  amendments: ContractAmendmentVersion[]
  exceptions: ComplianceException[]
  goodsReceipts: GoodsReceiptRecord[]
  workOrders: MaintenanceWorkOrder[]
  assuranceCases: AssuranceCase[]
  documents: RepositoryDocument[]
}

export const contractService = {
  async list(filters: ContractFilters = {}, signal?: AbortSignal): Promise<ApiResponse<Contract[]>> {
    return apiRequest<Contract[]>('/contracts', {
      method: 'GET',
      query: {
        search: filters.search,
        status: filters.status,
        contract_type: filters.contractType,
        supplier_id: filters.supplierId,
      },
      signal,
      mockHandler: () => {
        const search = filters.search?.trim().toLowerCase()
        return mockRepository.getContracts().filter((c) => {
          if (filters.status && filters.status !== 'ALL' && c.status !== filters.status) return false
          if (
            filters.contractType &&
            filters.contractType !== 'ALL' &&
            c.contractType !== filters.contractType
          )
            return false
          if (
            filters.supplierId &&
            filters.supplierId !== 'ALL' &&
            c.supplierId !== filters.supplierId
          )
            return false
          if (search) {
            const haystack = `${c.contractNumber} ${c.title} ${c.supplierName} ${c.contractOwner}`.toLowerCase()
            if (!haystack.includes(search)) return false
          }
          return true
        })
      },
    })
  },

  async getDetail(contractId: string, signal?: AbortSignal): Promise<ApiResponse<ContractDetailDto>> {
    return apiRequest<ContractDetailDto>(`/contracts/${contractId}`, {
      method: 'GET',
      signal,
      mockHandler: () => {
        const contract = mockRepository.getContractById(contractId)
        if (!contract) {
          throw new Error(`Contract "${contractId}" was not found.`)
        }
        return {
          contract,
          utilizationPct: calculateContractUtilizationPct(contract),
          daysUntilExpiration: calculateDaysUntilExpiration(contract.expirationDate),
          enrichedPriceSchedule: contract.priceSchedule.map((item) => ({
            ...item,
            ...calculatePriceScheduleVariance(item),
          })),
          amendments: mockRepository.getContractAmendments(contractId),
          exceptions: mockRepository.getExceptions().filter((e) => e.contractId === contractId),
          goodsReceipts: mockRepository
            .getGoodsReceipts()
            .filter((g) => g.contractId === contractId),
          workOrders: mockRepository.getWorkOrders().filter((w) => w.contractId === contractId),
          assuranceCases: mockRepository
            .getAssuranceCases()
            .filter((a) => a.contractId === contractId),
          documents: mockRepository.getDocuments().filter((d) => d.contractId === contractId),
        }
      },
    })
  },

  async create(payload: CreateContractPayload): Promise<ApiResponse<Contract>> {
    return apiRequest<Contract>('/contracts', {
      method: 'POST',
      body: payload,
      mockHandler: () => mockRepository.createContract(payload),
    })
  },

  /**
   * Explicitly invokes FastAPI clause extraction endpoint.
   * Does not fake backend AI processing when FastAPI is unavailable.
   */
  async triggerClauseExtraction(contractId: string): Promise<ApiResponse<{ jobId: string }>> {
    return apiRequest<{ jobId: string }>(`/contracts/${contractId}/extract-clauses`, {
      method: 'POST',
    })
  },
}
