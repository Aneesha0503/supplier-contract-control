import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/types/api'
import {
  _clearInFlightIntegrationActions,
  INTEGRATIONS_ENDPOINTS,
  integrationsApi,
  normalizeIntegrationsError,
} from '@/services/integrationsApi'
import { rulesAndIntegrationsService } from '@/services/rulesAndIntegrationsService'
import { assuranceEngineService } from '@/services/assuranceEngineService'
import { assuranceService } from '@/services/assuranceService'
import { governanceService } from '@/services/governanceService'

const SRC_ID = '11111111-1111-4111-8111-111111111111'
const EVT_ID = '22222222-2222-4222-8222-222222222222'
const CASE_ID = '33333333-3333-4333-8333-333333333333'
const LINK_ID = '44444444-4444-4444-8444-444444444444'

function okJson(data: unknown, status = 200): Response {
  return new Response(
    JSON.stringify(
      status >= 400
        ? data
        : {
            data,
            meta: { requestId: 'req_t', timestamp: '2026-12-17T07:00:00Z', source: 'fastapi' },
          }
    ),
    { status, headers: { 'Content-Type': 'application/json' } }
  )
}

function walkFiles(dir: string): string[] {
  const out: string[] = []
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry)
    if (entry === '__tests__') continue
    if (statSync(full).isDirectory()) out.push(...walkFiles(full))
    else if (full.endsWith('.ts') || full.endsWith('.tsx')) out.push(full)
  }
  return out
}

describe('Task 2D.3.7 — integrationsApi & endpoint harmonization', () => {
  beforeEach(() => {
    window.localStorage.clear()
    _clearInFlightIntegrationActions()
    vi.restoreAllMocks()
    Object.assign(window, {
      setTimeout: globalThis.setTimeout.bind(globalThis),
      clearTimeout: globalThis.clearTimeout.bind(globalThis),
      dispatchEvent: vi.fn(),
    })
  })

  afterEach(() => {
    _clearInFlightIntegrationActions()
  })

  it('defines exact paths for all Integration Gateway endpoints', () => {
    expect(INTEGRATIONS_ENDPOINTS.sources).toBe('/integrations/sources')
    expect(INTEGRATIONS_ENDPOINTS.sourceDetail(SRC_ID)).toBe(`/integrations/sources/${SRC_ID}`)
    expect(INTEGRATIONS_ENDPOINTS.syncFixtures(SRC_ID)).toBe(
      `/integrations/sources/${SRC_ID}/sync-fixtures`
    )
    expect(INTEGRATIONS_ENDPOINTS.sourceCheckpoints(SRC_ID)).toBe(
      `/integrations/sources/${SRC_ID}/checkpoints`
    )
    expect(INTEGRATIONS_ENDPOINTS.health).toBe('/integrations/health')
    expect(INTEGRATIONS_ENDPOINTS.events).toBe('/integrations/events')
    expect(INTEGRATIONS_ENDPOINTS.retryEvent(EVT_ID)).toBe(`/integrations/events/${EVT_ID}/retry`)
    expect(INTEGRATIONS_ENDPOINTS.workerProcess).toBe('/integrations/worker/process')
    expect(INTEGRATIONS_ENDPOINTS.batches).toBe('/integrations/batches')
    expect(INTEGRATIONS_ENDPOINTS.masterMappings).toBe('/integrations/master-mappings')
    expect(INTEGRATIONS_ENDPOINTS.quarantine).toBe('/integrations/quarantine')
    expect(INTEGRATIONS_ENDPOINTS.replayQuarantine).toBe('/integrations/quarantine/replay')
    expect(INTEGRATIONS_ENDPOINTS.correlationLinks).toBe('/integrations/correlation-links')
    expect(INTEGRATIONS_ENDPOINTS.verifyCorrelationLink(LINK_ID)).toBe(
      `/integrations/correlation-links/${LINK_ID}/verify`
    )
    expect(INTEGRATIONS_ENDPOINTS.disputeCorrelationLink(LINK_ID)).toBe(
      `/integrations/correlation-links/${LINK_ID}/dispute`
    )
  })

  it('coalesces identical concurrent syncFixtures and processWorkerQueue calls', async () => {
    let resolveSync!: (r: Response) => void
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(() => {
      return new Promise<Response>((res) => {
        resolveSync = res
      })
    })

    const p1 = integrationsApi.syncFixtures(SRC_ID, { scenario: 'full_happy_path' })
    const p2 = integrationsApi.syncFixtures(SRC_ID, { scenario: 'full_happy_path' })
    expect(p1).toBe(p2)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(String(fetchSpy.mock.calls[0][0])).toContain(`/integrations/sources/${SRC_ID}/sync-fixtures`)

    resolveSync(okJson({ batchId: 'b1', batchCode: 'B-1', status: 'SUCCEEDED', recordsApplied: 1 }))
    const [r1, r2] = await Promise.all([p1, p2])
    expect(r1.data.batchCode).toBe('B-1')
    expect(r2.data.batchCode).toBe('B-1')
  })

  it('routes harmonized legacy service helpers to verified FastAPI endpoints', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => okJson({}))

    await rulesAndIntegrationsService.triggerLiveConnectorSync(SRC_ID, 'services_happy_path')
    expect(String(fetchSpy.mock.calls[0][0])).toContain(
      `/integrations/sources/${SRC_ID}/sync-fixtures`
    )

    await assuranceEngineService.executeVerifiedClosure(CASE_ID, 'Catherine Alvarez')
    expect(String(fetchSpy.mock.calls[1][0])).toContain(`/assurance/cases/${CASE_ID}/transition`)
    const closeBody = JSON.parse(String(fetchSpy.mock.calls[1][1]?.body))
    expect(closeBody.targetState).toBe('CLOSED')

    await governanceService.getTasksInbox()
    expect(String(fetchSpy.mock.calls[2][0])).toContain('/workflows/inbox')

    await assuranceService.setCaseCapaCompleted(CASE_ID, true)
    expect(String(fetchSpy.mock.calls[3][0])).toContain(`/assurance/cases/${CASE_ID}/capa`)
    expect(fetchSpy.mock.calls[3][1]?.method).toBe('PATCH')

    await governanceService.registerDocument({
      documentCode: 'DOC-1',
      fileName: 'cert.pdf',
      category: 'Certificate',
      supplierId: SRC_ID,
    })
    expect(String(fetchSpy.mock.calls[4][0])).toContain('/documents')
    expect(fetchSpy.mock.calls[4][1]?.method).toBe('POST')
  })

  it('never swallows 404 on harmonized services and normalizes all HTTP error statuses', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      okJson({ detail: 'Not found', code: 'NOT_FOUND' }, 404)
    )
    await expect(integrationsApi.listSources()).rejects.toBeInstanceOf(ApiError)

    const statuses: Array<[number, string, string]> = [
      [401, 'HTTP_401', 'UNAUTHENTICATED'],
      [403, 'FORBIDDEN_RBAC', 'FORBIDDEN'],
      [404, 'NOT_FOUND', 'NOT_FOUND'],
      [409, 'CONFLICT', 'CONFLICT'],
      [422, 'VALIDATION_ERROR', 'VALIDATION_ERROR'],
      [503, 'BACKEND_UNREACHABLE', 'NETWORK_ERROR'],
      [504, 'NETWORK_TIMEOUT', 'NETWORK_ERROR'],
    ]
    for (const [status, code, expected] of statuses) {
      expect(
        normalizeIntegrationsError(new ApiError({ message: 'x', status, code, endpoint: '/integrations' }))
          .kind
      ).toBe(expected)
    }
  })

  it('has zero remaining emptyOnNotFound callers in services/features and no hardcoded sup-002', () => {
    const srcRoot = resolve(process.cwd(), 'src')
    const files = [...walkFiles(join(srcRoot, 'services')), ...walkFiles(join(srcRoot, 'features'))]
    for (const file of files) {
      if (file.endsWith('apiClient.ts')) continue
      const text = readFileSync(file, 'utf-8')
      expect(text, `${file} must not call emptyOnNotFound`).not.toContain('emptyOnNotFound(')
    }

    const mappingTab = readFileSync(
      join(srcRoot, 'features/settings/components/DataMappingQualityTab.tsx'),
      'utf-8'
    )
    expect(mappingTab).not.toContain('sup-002')

    for (const rel of [
      'services/integrationsApi.ts',
      'features/event-monitoring/EventMonitoringPage.tsx',
      'features/evidence-correlation/EvidenceCorrelationPage.tsx',
      'features/settings/components/DataMappingQualityTab.tsx',
      'features/settings/components/DataSourcesIntegrationsTab.tsx',
    ]) {
      expect(readFileSync(join(srcRoot, rel), 'utf-8'), `${rel} must not access localStorage`).not.toContain(
        'localStorage'
      )
    }
  })
})
