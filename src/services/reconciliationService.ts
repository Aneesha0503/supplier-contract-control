import type {
  computePartialDeliverySummary,
  computeReconciliationSummary,
} from '@/domain/assuranceMetrics'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type { PartialGrnDelivery } from '@/types/completeness'
import type {
  GoodsReconciliationRow,
  ServiceReconciliationRow,
} from '@/types/extensions'

export interface PartialGrnBreakdownDto {
  poNumber: string
  uom: string
  deliveries: PartialGrnDelivery[]
  summary: ReturnType<typeof computePartialDeliverySummary>
}

export interface EnrichedGoodsReconciliationRow extends GoodsReconciliationRow {
  partialDelivery?: PartialGrnBreakdownDto
}

export interface GoodsReconciliationDto {
  rows: EnrichedGoodsReconciliationRow[]
  summary: ReturnType<typeof computeReconciliationSummary>
}

export interface ServiceReconciliationDto {
  rows: ServiceReconciliationRow[]
  summary: ReturnType<typeof computeReconciliationSummary>
}

export const reconciliationService = {
  async listGoodsReconciliations(
    signal?: AbortSignal
  ): Promise<ApiResponse<GoodsReconciliationDto>> {
    return apiRequest<GoodsReconciliationDto>('/reconciliation/goods', {
      method: 'GET',
      signal,
    })
  },

  async listServiceReconciliations(
    signal?: AbortSignal
  ): Promise<ApiResponse<ServiceReconciliationDto>> {
    return apiRequest<ServiceReconciliationDto>('/reconciliation/services', {
      method: 'GET',
      signal,
    })
  },
}
