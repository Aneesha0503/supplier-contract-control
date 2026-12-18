import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  canUseManualMasterFallback,
  hasPermission,
  type UserRole,
} from '@/domain/permissions'
import { contractService } from '@/services/contractService'
import { integrationsApi } from '@/services/integrationsApi'
import { ApiError } from '@/types/api'
import { loadUnifiedMappingsWithNotice } from '@/features/integrations/utils/loadUnifiedMappingsWithNotice'

const apiRequestMock = vi.fn()

vi.mock('@/services/apiClient', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/services/apiClient')>()
  return {
    ...actual,
    apiRequest: (...args: unknown[]) => apiRequestMock(...args),
  }
})

describe('Integration-first UI permissions, contract normalization & mapping APIs', () => {
  beforeEach(() => {
    apiRequestMock.mockReset()
  })

  it('restricts manual supplier & contract fallback creation to ORG_ADMIN and PROCUREMENT_LEAD only', () => {
    const roles: UserRole[] = [
      'ORG_ADMIN',
      'PROCUREMENT_LEAD',
      'VP_PROCUREMENT',
      'COMPLIANCE_AUDITOR',
      'FINANCE_CONTROLLER',
      'PLATFORM_ADMIN',
    ]

    const supplierMatrix = Object.fromEntries(
      roles.map((r) => [r, canUseManualMasterFallback(r, (a) => hasPermission(r, a), 'supplier')])
    )
    const contractMatrix = Object.fromEntries(
      roles.map((r) => [r, canUseManualMasterFallback(r, (a) => hasPermission(r, a), 'contract')])
    )

    expect(supplierMatrix).toEqual({
      ORG_ADMIN: true,
      PROCUREMENT_LEAD: true,
      VP_PROCUREMENT: false,
      COMPLIANCE_AUDITOR: false,
      FINANCE_CONTROLLER: false,
      PLATFORM_ADMIN: false,
    })
    expect(contractMatrix).toEqual({
      ORG_ADMIN: true,
      PROCUREMENT_LEAD: true,
      VP_PROCUREMENT: false,
      COMPLIANCE_AUDITOR: false,
      FINANCE_CONTROLLER: false,
      PLATFORM_ADMIN: false,
    })
  })

  it('normalizes legacy and negative amendment DTOs cleanly in contractService.getDetail', async () => {
    apiRequestMock.mockResolvedValue({
      status: 200,
      source: 'live',
      data: {
        contract: { id: 'cnt-1', currency: 'EUR' },
        utilizationPct: 50,
        daysUntilExpiration: 90,
        enrichedPriceSchedule: [],
        amendments: [
          {
            id: 'amd-legacy',
            version: 'v1.2',
            summary: 'Legacy surcharge adjustment',
            effectiveDate: '2026-06-01',
            commercialDeltaUsd: -12500,
            legalApprover: null,
            status: 'Executed Active',
          },
          {
            id: 'amd-modern',
            versionNumber: 'v1.3',
            changeSummary: 'Index-linked cap',
            effectiveDate: '2026-07-01',
            modifiedClauses: ['Clause 4.2', 'Exhibit B'],
            commercialDeltaUsd: 8000,
            legalApprover: 'M. Vance',
            status: 'Effective',
          },
        ],
        exceptions: [],
        goodsReceipts: [],
        workOrders: [],
        assuranceCases: [],
        documents: [],
      },
    })

    const res = await contractService.getDetail('cnt-1')
    expect(res.data.amendments).toHaveLength(2)
    expect(res.data.amendments[0]).toMatchObject({
      versionNumber: 'v1.2',
      changeSummary: 'Legacy surcharge adjustment',
      modifiedClauses: [],
      commercialDeltaUsd: -12500,
      legalApprover: null,
    })
    expect(res.data.amendments[1]).toMatchObject({
      versionNumber: 'v1.3',
      changeSummary: 'Index-linked cap',
      modifiedClauses: ['Clause 4.2', 'Exhibit B'],
      commercialDeltaUsd: 8000,
      legalApprover: 'M. Vance',
    })
  })

  it('calls unified mappings, SoD mapping patch, and Task 2D.4.4 quarantine resolution endpoints correctly', async () => {
    apiRequestMock.mockResolvedValue({ status: 200, source: 'live', data: {} })

    await integrationsApi.listUnifiedMappings({
      entityType: 'SUPPLIER',
      sourceSystemId: 'src-erp-1',
      mappingStatus: 'ACTIVE',
      verified: false,
      supplierId: 'sup-1',
      limit: 50,
    })

    expect(apiRequestMock).toHaveBeenCalledWith(
      '/integrations/mappings/unified',
      expect.objectContaining({
        method: 'GET',
        query: expect.objectContaining({
          entity_type: 'SUPPLIER',
          source_system_id: 'src-erp-1',
          mapping_status: 'ACTIVE',
          verified: false,
          supplier_id: 'sup-1',
          limit: 50,
        }),
      })
    )

    await integrationsApi.patchSupplierMapping('map-sup-1', {
      action: 'VERIFY',
      note: 'Verified against ERP tax ID',
    })
    expect(apiRequestMock).toHaveBeenCalledWith(
      '/integrations/mappings/map-sup-1',
      expect.objectContaining({
        method: 'PATCH',
        body: { action: 'VERIFY', note: 'Verified against ERP tax ID' },
      })
    )

    await integrationsApi.patchMasterMapping('map-mst-1', {
      action: 'DEPRECATE',
      note: 'Superseded master record',
    })
    expect(apiRequestMock).toHaveBeenCalledWith(
      '/integrations/master-mappings/map-mst-1',
      expect.objectContaining({
        method: 'PATCH',
        body: { action: 'DEPRECATE', note: 'Superseded master record' },
      })
    )

    await integrationsApi.resolveQuarantine('qr-1', {
      action: 'CREATE_NEW_AND_REPLAY',
      resolutionNote: 'Confirmed distinct legal entity',
    })
    expect(apiRequestMock).toHaveBeenCalledWith(
      '/integrations/quarantine/qr-1/resolve',
      expect.objectContaining({
        method: 'POST',
        body: {
          action: 'CREATE_NEW_AND_REPLAY',
          resolutionNote: 'Confirmed distinct legal entity',
        },
      })
    )

    await integrationsApi.resolveQuarantine('qr-2', {
      action: 'VERIFY_MAPPING_AND_REPLAY',
      mappingId: 'map-sup-1',
      resolutionNote: 'Verified by second reviewer (SoD)',
    })
    expect(apiRequestMock).toHaveBeenCalledWith(
      '/integrations/quarantine/qr-2/resolve',
      expect.objectContaining({
        method: 'POST',
        body: {
          action: 'VERIFY_MAPPING_AND_REPLAY',
          mappingId: 'map-sup-1',
          resolutionNote: 'Verified by second reviewer (SoD)',
        },
      })
    )
  })

  it('surfaces explicit error notice and falls back to live /integrations/mappings + /integrations/master-mappings when /mappings/unified returns 404', async () => {
    apiRequestMock.mockImplementation((path: string) => {
      if (path === '/integrations/mappings/unified') {
        return Promise.reject(
          new ApiError({
            message: 'Not Found',
            status: 404,
            code: 'HTTP_404',
            endpoint: '/integrations/mappings/unified',
          })
        )
      }
      if (path === '/integrations/mappings') {
        return Promise.resolve({
          status: 200,
          source: 'live',
          data: [
            {
              id: 'sup-map-1',
              supplierId: 'sup-1',
              supplierName: 'Midwest Precision Alloys Corp.',
              sourceSystem: 'SAP-ERP',
              sourceSystemId: 'src-1',
              externalVendorId: 'VEND-1001',
              externalContractRef: null,
              businessUnit: 'NA',
              monitoringEnabled: true,
              syncCadence: 'hourly',
              verified: true,
              verifiedById: 'usr-1',
              verifiedAt: '2026-12-16T00:00:00Z',
              mappingStatus: 'ACTIVE',
              isPrimarySource: true,
              deactivatedAt: null,
              deactivationReason: null,
              sourceUpdatedAt: null,
              lastMatchedAt: '2026-12-16T00:00:00Z',
            },
          ],
        })
      }
      if (path === '/integrations/master-mappings') {
        return Promise.resolve({
          status: 200,
          source: 'live',
          data: [
            {
              id: 'mst-map-1',
              sourceSystemId: 'src-1',
              entityType: 'CONTRACT',
              externalEntityId: 'CLM-001',
              externalVersion: null,
              contractId: 'cnt-1',
              plantId: null,
              legalEntityId: null,
              internalSkuCode: null,
              internalServiceCode: null,
              verified: false,
              verifiedAt: null,
              mappingStatus: 'ACTIVE',
              isPrimarySource: false,
              lastMatchedAt: '2026-12-16T00:00:00Z',
            },
          ],
        })
      }
      return Promise.resolve({ status: 200, source: 'live', data: [] })
    })

    const res = await loadUnifiedMappingsWithNotice({ entityType: 'ALL', limit: 200 })
    expect(res.usedLegacyFallback).toBe(true)
    expect(res.unifiedEndpointError).toContain('HTTP_404')
    expect(res.mappings.items).toHaveLength(2)
    expect(res.mappings.items[0].mappingTable).toBe('external_entity_mappings')
    expect(res.mappings.items[1].mappingTable).toBe('external_master_mappings')
  })
})
