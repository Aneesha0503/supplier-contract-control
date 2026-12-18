import {
  computeDashboardSummary,
  computeExposureByCategory,
  computePlantCompliance,
} from '@/domain/assuranceMetrics'
import { mockRepository } from '@/mocks/mockRepository'
import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type { DashboardOverviewDto } from '@/types/dashboard'

export const dashboardService = {
  async getOverview(plantFilter?: string, signal?: AbortSignal): Promise<ApiResponse<DashboardOverviewDto>> {
    return apiRequest<DashboardOverviewDto>('/dashboard/overview', {
      method: 'GET',
      query: { plant: plantFilter },
      signal,
      mockHandler: () => {
        const allSuppliers = mockRepository.getSuppliers()
        const allContracts = mockRepository.getContracts()
        const allExceptions = mockRepository.getExceptions()
        const allGoods = mockRepository.getGoodsReceipts()
        const allWorkOrders = mockRepository.getWorkOrders()
        const approvals = mockRepository.getApprovals()

        const matchesPlant = (plants: string[]) =>
          !plantFilter || plantFilter === 'ALL' || plants.includes(plantFilter)

        const suppliers = allSuppliers.filter((s) => matchesPlant(s.plantsServed))
        const contracts = allContracts.filter((c) => matchesPlant(c.coveredPlants))
        const exceptions = allExceptions.filter(
          (e) => !plantFilter || plantFilter === 'ALL' || e.plant === plantFilter
        )
        const goods = allGoods.filter(
          (g) => !plantFilter || plantFilter === 'ALL' || g.plant === plantFilter
        )
        const workOrders = allWorkOrders.filter(
          (w) => !plantFilter || plantFilter === 'ALL' || w.plant === plantFilter
        )

        const metrics = computeDashboardSummary({
          suppliers,
          contracts,
          exceptions,
          approvals,
        })

        return {
          metrics,
          monthlyTrend: mockRepository.getMonthlyTrend(),
          exposureByCategory: computeExposureByCategory(exceptions),
          plantCompliance: computePlantCompliance(exceptions, goods, workOrders),
          recentExceptions: exceptions.slice(0, 8),
        }
      },
    })
  },
}
