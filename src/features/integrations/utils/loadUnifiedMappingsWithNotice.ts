import { integrationsApi, normalizeIntegrationsError } from '@/services/integrationsApi'
import type {
  ListUnifiedMappingsParams,
  MasterMappingEntityType,
  SourceSystemRecord,
  UnifiedMappingRecord,
  UnifiedMappingsResponse,
} from '@/types/integrations'

export interface UnifiedMappingsLoadResult {
  mappings: UnifiedMappingsResponse
  unifiedEndpointError: string | null
  usedLegacyFallback: boolean
}

/**
 * Loads `/integrations/mappings/unified`, and when that Task 2D.4.4 endpoint is unavailable
 * (e.g. backend process running pre-0006), exposes the error message explicitly while querying
 * the live `/integrations/mappings` and `/integrations/master-mappings` endpoints so operational
 * Integration Hub and Identity Queue tabs remain usable without faking data.
 */
export async function loadUnifiedMappingsWithNotice(
  params: ListUnifiedMappingsParams,
  options: {
    signal?: AbortSignal
    sources?: SourceSystemRecord[]
  } = {}
): Promise<UnifiedMappingsLoadResult> {
  try {
    const res = await integrationsApi.listUnifiedMappings(params, { signal: options.signal })
    return {
      mappings: res.data,
      unifiedEndpointError: null,
      usedLegacyFallback: false,
    }
  } catch (err) {
    // Propagate request cancellation untouched.
    if (options.signal?.aborted) {
      throw err
    }

    const normalized = normalizeIntegrationsError(err)
    const sourceMap = new Map<string, SourceSystemRecord>()
    ;(options.sources ?? []).forEach((s) => sourceMap.set(s.id, s))

    const wantsSupplier = !params.entityType || params.entityType === 'ALL' || params.entityType === 'SUPPLIER'
    const wantsMaster = !params.entityType || params.entityType !== 'SUPPLIER'

    const [supRes, masterRes] = await Promise.all([
      wantsSupplier
        ? integrationsApi.listSupplierMappings({ signal: options.signal }).catch(() => ({ data: [] }))
        : Promise.resolve({ data: [] }),
      wantsMaster
        ? integrationsApi
            .listMasterMappings(
              {
                entityType:
                  !params.entityType || params.entityType === 'ALL'
                    ? undefined
                    : (params.entityType as MasterMappingEntityType),
              },
              { signal: options.signal }
            )
            .catch(() => ({ data: [] }))
        : Promise.resolve({ data: [] }),
    ])

    const items: UnifiedMappingRecord[] = []

    for (const m of supRes.data) {
      const src = m.sourceSystemId ? sourceMap.get(m.sourceSystemId) : undefined
      items.push({
        id: m.id,
        mappingTable: 'external_entity_mappings',
        entityType: 'SUPPLIER',
        sourceSystemId: m.sourceSystemId,
        sourceSystemCode: src?.systemCode ?? m.sourceSystem,
        sourceSystemName: src?.name ?? m.sourceSystem,
        sourceDomainType: src?.domainType ?? 'ERP',
        externalEntityId: m.externalVendorId,
        externalVersion: m.externalVersion ?? null,
        canonicalEntityType: 'SUPPLIER',
        canonicalEntityId: m.supplierId,
        canonicalCode: m.externalContractRef ?? null,
        canonicalName: m.supplierName,
        mappingStatus: m.mappingStatus ?? 'ACTIVE',
        verified: Boolean(m.verified),
        verifiedById: m.verifiedById ?? null,
        verifiedAt: m.verifiedAt ?? null,
        isPrimarySource: Boolean(m.isPrimarySource),
        sourceUpdatedAt: m.sourceUpdatedAt ?? null,
        lastMatchedAt: m.lastMatchedAt,
        provenance: { businessUnit: m.businessUnit, monitoringEnabled: m.monitoringEnabled },
      })
    }

    for (const m of masterRes.data) {
      const src = m.sourceSystemId ? sourceMap.get(m.sourceSystemId) : undefined
      items.push({
        id: m.id,
        mappingTable: 'external_master_mappings',
        entityType: m.entityType,
        sourceSystemId: m.sourceSystemId,
        sourceSystemCode: src?.systemCode ?? null,
        sourceSystemName: src?.name ?? null,
        sourceDomainType: src?.domainType ?? null,
        externalEntityId: m.externalEntityId,
        externalVersion: m.externalVersion ?? null,
        canonicalEntityType: m.contractId ? 'CONTRACT' : m.entityType,
        canonicalEntityId: m.contractId ?? m.plantId ?? m.legalEntityId ?? null,
        canonicalCode: m.internalSkuCode ?? m.internalServiceCode ?? null,
        canonicalName: null,
        mappingStatus: m.mappingStatus ?? 'ACTIVE',
        verified: Boolean(m.verified),
        verifiedById: m.verifiedById ?? null,
        verifiedAt: m.verifiedAt ?? null,
        isPrimarySource: Boolean(m.isPrimarySource),
        sourceUpdatedAt: m.sourceUpdatedAt ?? null,
        lastMatchedAt: m.lastMatchedAt,
        provenance: {},
      })
    }

    const filtered = items.filter((item) => {
      if (params.entityType && params.entityType !== 'ALL' && item.entityType !== params.entityType) {
        return false
      }
      if (params.verified !== undefined && item.verified !== params.verified) {
        return false
      }
      if (params.supplierId && item.canonicalEntityId !== params.supplierId) {
        return false
      }
      if (params.sourceSystemId && params.sourceSystemId !== 'ALL' && item.sourceSystemId !== params.sourceSystemId) {
        return false
      }
      if (params.mappingStatus && params.mappingStatus !== 'ALL' && item.mappingStatus !== params.mappingStatus) {
        return false
      }
      return true
    })

    const limit = params.limit ?? 200
    const offset = params.offset ?? 0
    return {
      mappings: {
        items: filtered.slice(offset, offset + limit),
        totalCount: filtered.length,
        limit,
        offset,
      },
      unifiedEndpointError: `${normalized.code} (${normalized.status}): ${normalized.userMessage}`,
      usedLegacyFallback: true,
    }
  }
}
