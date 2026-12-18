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
    })
  },

  async getDetail(contractId: string, signal?: AbortSignal): Promise<ApiResponse<ContractDetailDto>> {
    const res = await apiRequest<ContractDetailDto>(`/contracts/${contractId}`, {
      method: 'GET',
      signal,
    })
    const rawAmendments = Array.isArray(res.data?.amendments) ? res.data.amendments : []
    const normalizedAmendments: ContractAmendmentVersion[] = rawAmendments.map((a) => ({
      ...a,
      versionNumber: a.versionNumber ?? a.version ?? '—',
      changeSummary: a.changeSummary ?? a.summary ?? '—',
      modifiedClauses: Array.isArray(a.modifiedClauses) ? a.modifiedClauses : [],
      legalApprover: a.legalApprover ?? null,
    }))
    return {
      ...res,
      data: {
        ...res.data,
        amendments: normalizedAmendments,
      },
    }
  },

  async create(payload: CreateContractPayload): Promise<ApiResponse<Contract>> {
    return apiRequest<Contract>('/contracts', {
      method: 'POST',
      body: payload,
    })
  },
}
