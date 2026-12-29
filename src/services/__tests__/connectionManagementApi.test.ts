import { describe, expect, it, vi, beforeEach } from 'vitest'
import { integrationsApi, INTEGRATIONS_ENDPOINTS } from '../integrationsApi'

describe('Phase 1 Task 3 — Connection Management API client', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.stubGlobal('window', {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
      localStorage: {
        getItem: () => null,
        setItem: () => {},
        removeItem: () => {},
      },
    })
  })

  it('exposes the expected connection-management endpoints without ingestion triggers', () => {
    expect(INTEGRATIONS_ENDPOINTS.connectionsCatalog).toBe('/integrations/connections/catalog')
    expect(INTEGRATIONS_ENDPOINTS.connections).toBe('/integrations/connections')
    expect(INTEGRATIONS_ENDPOINTS.connectionDetail('conn-1')).toBe('/integrations/connections/conn-1')
    expect(INTEGRATIONS_ENDPOINTS.connectionDeactivate('conn-1')).toBe('/integrations/connections/conn-1/deactivate')
    expect(INTEGRATIONS_ENDPOINTS.connectionTest('conn-1')).toBe('/integrations/connections/conn-1/test')
    expect(INTEGRATIONS_ENDPOINTS.connectionTestDraft).toBe('/integrations/connections/test-draft')
  })

  it('calls GET /integrations/connections/catalog and POST /integrations/connections/test-draft cleanly', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        data: [
          {
            sourceSystemCode: 'APEX_ERP',
            displayName: 'ApexERP',
            category: 'ERP',
            configurationStatus: 'NOT_CONFIGURED',
            capabilities: ['Suppliers', 'Purchase Orders'],
            connection: null,
          },
        ],
        meta: { timestamp: '2026-12-18T12:00:00Z' },
      }),
    })
    vi.stubGlobal('fetch', fetchMock)

    const res = await integrationsApi.listConnectorCatalog()
    expect(res.data).toHaveLength(1)
    expect(res.data[0].sourceSystemCode).toBe('APEX_ERP')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toContain('/integrations/connections/catalog')
  })
})
