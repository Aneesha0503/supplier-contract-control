import { apiRequest } from './apiClient'
import type { ApiResponse } from '@/types/api'
import type { DashboardOverviewDto } from '@/types/dashboard'

export const dashboardService = {
  async getOverview(plantFilter?: string, signal?: AbortSignal): Promise<ApiResponse<DashboardOverviewDto>> {
    return apiRequest<DashboardOverviewDto>('/dashboard/overview', {
      method: 'GET',
      query: { plant: plantFilter },
      signal,
    })
  },
}
