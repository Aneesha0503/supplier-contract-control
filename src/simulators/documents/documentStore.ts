/**
 * Independent Document System Simulator Store (ApexDMS — SharePoint / Enterprise Document Control).
 *
 * SYSTEM BOUNDARY:
 * - Owns its own enterprise document repository folders, uploaded file records, version revisions,
 *   and SHA-256 checksums under its own localStorage namespace (`sim_dms_state_v1`).
 * - Publishes document intake webhook events to SCC strictly through the simulated n8n bus (WF-DMS-04).
 * - SCC consumes document metadata via adapters and never mutates source DMS files directly.
 */

import { INITIAL_CONTRACTS, INITIAL_SUPPLIERS } from '@/mocks/manufacturingData'
import { n8nEventBus } from '@/integrations/n8nOrchestrationAdapter'

const DMS_STORAGE_KEY = 'sim_dms_state_v1'

export type DmsLibraryKey =
  | 'all'
  | 'contracts'
  | 'invoices'
  | 'quality-certs'
  | 'shipping-grns'
  | 'amendments'

export interface DmsDocumentRecord {
  id: string
  dmsDocId: string
  fileName: string
  library: Exclude<DmsLibraryKey, 'all'>
  mimeType: 'PDF' | 'XLSX' | 'DOCX' | 'CSV'
  sizeKb: number
  version: string
  status: 'Published' | 'Superseded' | 'Draft'
  supplierId: string
  supplierName: string
  contractId?: string
  contractNumber?: string
  relatedRef?: string
  plant: string
  owner: string
  updatedAt: string
  sha256Preview: string
  syncedToSccViaN8n: boolean
  summary: string
}

export interface DmsState {
  documents: DmsDocumentRecord[]
}

const INITIAL_DMS_DOCUMENTS: DmsDocumentRecord[] = [
  {
    id: 'dms-1',
    dmsDocId: 'SP-DOC-1001',
    fileName: 'MSA-2024-0142_RheinMetall_Executed.pdf',
    library: 'contracts',
    mimeType: 'PDF',
    sizeKb: 3120,
    version: 'v2.0',
    status: 'Published',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    owner: 'Elena Rostova',
    updatedAt: '2026-10-12T10:15:00Z',
    sha256Preview: '9f84a2c1...77e2',
    syncedToSccViaN8n: true,
    summary: 'Executed Master Supply Agreement with Schedule B fixed pricing ($412.00/EA) and Sec 4.2 volume rebate.',
  },
  {
    id: 'dms-2',
    dmsDocId: 'SP-DOC-1002',
    fileName: 'MSA-2023-0891_GreatLakes_Alloys_Signed.pdf',
    library: 'contracts',
    mimeType: 'PDF',
    sizeKb: 2890,
    version: 'v1.4',
    status: 'Published',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    plant: 'Detroit Assembly (US-DET-01)',
    owner: 'David Chen',
    updatedAt: '2026-09-02T14:22:00Z',
    sha256Preview: '1c88e0a4...99b2',
    syncedToSccViaN8n: true,
    summary: 'Specialty Alloys MSA containing Section 6.3 Alloy Surcharge Ceiling ($3,840/MT) and Schedule A LME formula.',
  },
  {
    id: 'dms-3',
    dmsDocId: 'SP-DOC-1003',
    fileName: 'INV-GL-62918_GreatLakes_Q4_Alloy_Surcharge.pdf',
    library: 'invoices',
    mimeType: 'PDF',
    sizeKb: 528,
    version: 'v1.0',
    status: 'Published',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    relatedRef: 'INV-GL-62918',
    plant: 'Detroit Assembly (US-DET-01)',
    owner: 'Detroit AP Intake Bot',
    updatedAt: '2026-12-04T15:45:00Z',
    sha256Preview: '3a55f8b2...81d9',
    syncedToSccViaN8n: true,
    summary: 'Supplier invoice PDF billing 488 MT @ $4,278.50 ($2,087,908 total; +$213,988 over contract cap).',
  },
  {
    id: 'dms-4',
    dmsDocId: 'SP-DOC-1004',
    fileName: 'INV-RM-90441_RheinMetall_3000pcs.pdf',
    library: 'invoices',
    mimeType: 'PDF',
    sizeKb: 412,
    version: 'v1.0',
    status: 'Published',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    relatedRef: 'INV-RM-90441',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    owner: 'Stuttgart AP Desk',
    updatedAt: '2026-12-05T09:30:00Z',
    sha256Preview: '8a23c6e4...02a1',
    syncedToSccViaN8n: true,
    summary: 'Invoice PDF for 3,000 EA HM-4420-X billed at $429.50/EA (+$52,500 price variance vs MSA).',
  },
  {
    id: 'dms-5',
    dmsDocId: 'SP-DOC-1005',
    fileName: 'NCR-STR-2026-0451_Vanguard_Spectrometry_8D.pdf',
    library: 'quality-certs',
    mimeType: 'PDF',
    sizeKb: 1120,
    version: 'v1.0',
    status: 'Published',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    relatedRef: 'NCR-STR-2026-0451',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    owner: 'Dr. Stefan Weber',
    updatedAt: '2026-12-03T16:40:00Z',
    sha256Preview: '4d78a2b5...19e6',
    syncedToSccViaN8n: true,
    summary: '8D CAPA & coating spectrometry lab report proving 64µm under-spec thickness on 197 housings.',
  },
  {
    id: 'dms-6',
    dmsDocId: 'SP-DOC-1006',
    fileName: 'PackingList_PO-2026-44120_1020pcs_Signed.pdf',
    library: 'shipping-grns',
    mimeType: 'PDF',
    sizeKb: 274,
    version: 'v1.0',
    status: 'Published',
    supplierId: 'sup-007',
    supplierName: 'Apex Industrial Hydraulics Co.',
    contractId: 'ctr-007',
    contractNumber: 'BPA-2024-0673',
    relatedRef: 'GRN-DET-73992',
    plant: 'Detroit Assembly (US-DET-01)',
    owner: 'Detroit Dock A-12',
    updatedAt: '2026-12-02T12:10:00Z',
    sha256Preview: '8e45a1d3...32f4',
    syncedToSccViaN8n: true,
    summary: 'Signed dock packing list confirming 1,020 EA delivered (-180 units short of PO-2026-44120).',
  },
  {
    id: 'dms-7',
    dmsDocId: 'SP-DOC-1007',
    fileName: 'MSA-2024-0142_Amendment_01_VolumeRebate_2026.docx',
    library: 'amendments',
    mimeType: 'DOCX',
    sizeKb: 196,
    version: 'v1.1',
    status: 'Published',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    plant: 'Stuttgart Powertrain (DE-STR-02)',
    owner: 'Legal Counsel',
    updatedAt: '2026-06-18T11:00:00Z',
    sha256Preview: '3b21d9e0...11a9',
    syncedToSccViaN8n: true,
    summary: 'Executed Amendment #1 establishing 3.5% retroactive annual rebate above 24,000 accepted units.',
  },
]

class DocumentSimulatorStore {
  private state: DmsState
  private listeners = new Set<() => void>()

  constructor() {
    this.state = this.load()
  }

  private load(): DmsState {
    try {
      const raw = window.localStorage.getItem(DMS_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as DmsState
        if (parsed.documents && parsed.documents.length > 0) return parsed
      }
    } catch {
      // Fallback cleanly
    }
    return { documents: INITIAL_DMS_DOCUMENTS }
  }

  private persist(): void {
    try {
      window.localStorage.setItem(DMS_STORAGE_KEY, JSON.stringify(this.state))
    } catch {
      // Ignore storage errors
    }
    this.listeners.forEach((fn) => fn())
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  getSnapshot(): DmsState {
    return this.state
  }

  reset(): void {
    this.state = { documents: INITIAL_DMS_DOCUMENTS }
    this.persist()
  }

  uploadDocument(input: {
    fileName: string
    library: Exclude<DmsLibraryKey, 'all'>
    mimeType: DmsDocumentRecord['mimeType']
    supplierId: string
    relatedRef?: string
    plant: string
    owner: string
    summary: string
  }): DmsDocumentRecord {
    const sup = INITIAL_SUPPLIERS.find((s) => s.id === input.supplierId)
    const ctr = INITIAL_CONTRACTS.find((c) => c.supplierId === input.supplierId)
    const dmsDocId = `SP-DOC-${1010 + this.state.documents.length}`
    const nowIso = new Date().toISOString()

    const doc: DmsDocumentRecord = {
      id: `dms-${Date.now()}`,
      dmsDocId,
      fileName: input.fileName.trim(),
      library: input.library,
      mimeType: input.mimeType,
      sizeKb: Math.max(84, input.fileName.length * 18),
      version: 'v1.0',
      status: 'Published',
      supplierId: input.supplierId,
      supplierName: sup?.legalName ?? 'Manufacturing Supplier',
      contractId: ctr?.id,
      contractNumber: ctr?.contractNumber,
      relatedRef: input.relatedRef?.trim() || undefined,
      plant: input.plant,
      owner: input.owner,
      updatedAt: nowIso,
      sha256Preview: `${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
      syncedToSccViaN8n: true,
      summary: input.summary.trim(),
    }

    this.state = {
      documents: [doc, ...this.state.documents],
    }
    this.persist()

    n8nEventBus.publishFromSource({
      sourceKey: 'DMS',
      eventType: 'Document Published',
      sourceSystem: 'ApexDMS (SharePoint Sim)',
      supplierId: doc.supplierId,
      supplierName: doc.supplierName,
      plant: doc.plant,
      contractId: doc.contractId,
      contractNumber: doc.contractNumber,
      relatedRef: doc.dmsDocId,
      processingStatus: 'Processed',
      severity: 'Low',
      summary: `Document Simulator published "${doc.fileName}" (${doc.dmsDocId} v1.0) and routed metadata to SCC via n8n WF-DMS-04.`,
      payloadPreview: {
        dmsDocId: doc.dmsDocId,
        fileName: doc.fileName,
        library: doc.library,
        version: doc.version,
      },
    })

    return doc
  }

  publishRevision(docId: string): DmsDocumentRecord | null {
    const existing = this.state.documents.find((d) => d.id === docId)
    if (!existing) return null
    const major = Number(existing.version.replace('v', '').split('.')[0]) || 1
    const nextVersion = `v${major + 1}.0`
    const nowIso = new Date().toISOString()

    const revised: DmsDocumentRecord = {
      ...existing,
      id: `dms-${Date.now()}`,
      dmsDocId: `${existing.dmsDocId}-R${major + 1}`,
      version: nextVersion,
      status: 'Published',
      updatedAt: nowIso,
      sha256Preview: `${Math.random().toString(16).slice(2, 10)}...${Math.random().toString(16).slice(2, 6)}`,
      syncedToSccViaN8n: true,
    }

    this.state = {
      documents: [
        revised,
        ...this.state.documents.map((d) =>
          d.id === docId ? { ...d, status: 'Superseded' as const } : d
        ),
      ],
    }
    this.persist()

    n8nEventBus.publishFromSource({
      sourceKey: 'DMS',
      eventType: 'Document Revised',
      sourceSystem: 'ApexDMS (SharePoint Sim)',
      supplierId: revised.supplierId,
      supplierName: revised.supplierName,
      plant: revised.plant,
      contractId: revised.contractId,
      contractNumber: revised.contractNumber,
      relatedRef: revised.dmsDocId,
      processingStatus: 'Pending Review',
      severity: 'Medium',
      summary: `Document Simulator published ${nextVersion} of "${revised.fileName}", superseding ${existing.version} (routed via n8n WF-DMS-04).`,
      payloadPreview: {
        dmsDocId: revised.dmsDocId,
        supersededVersion: existing.version,
        newVersion: nextVersion,
      },
    })

    return revised
  }
}

export const documentSimulatorStore = new DocumentSimulatorStore()
