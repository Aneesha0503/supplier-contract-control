import {
  computePartialDeliverySummary,
  computeReconciliationSummary,
} from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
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
      mockHandler: () => {
        const rows: EnrichedGoodsReconciliationRow[] = mockRepository
          .getGoodsReconciliations()
          .map((row) => {
            const split = mockRepository.getPartialGrnBreakdown(row.id)
            if (!split) return row
            return {
              ...row,
              partialDelivery: {
                poNumber: split.poNumber,
                uom: split.uom,
                deliveries: split.deliveries,
                summary: computePartialDeliverySummary(split.orderedQty, split.deliveries),
              },
            }
          })
        return {
          rows,
          summary: computeReconciliationSummary(rows),
        }
      },
    })
  },

  async listServiceReconciliations(
    signal?: AbortSignal
  ): Promise<ApiResponse<ServiceReconciliationDto>> {
    return apiRequest<ServiceReconciliationDto>('/reconciliation/services', {
      method: 'GET',
      signal,
      mockHandler: () => {
        const rows = mockRepository.getServiceReconciliations()
        return {
          rows,
          summary: computeReconciliationSummary(rows),
        }
      },
    })
  },
}
