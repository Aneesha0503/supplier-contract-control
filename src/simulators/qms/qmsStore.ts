/**
 * Independent QMS Simulator Domain Store (ApexQMS — Quality & Inspection Management).
 *
 * SYSTEM BOUNDARY:
 * - Owns its own quality inspection lots, Non-Conformance Reports (NCRs), lab certificates,
 *   and supplier CAPA corrective records under its own localStorage namespace (`sim_qms_state_v1`).
 * - Publishes normalized quality events to SCC strictly through the simulated n8n integration bus.
 * - SCC never directly mutates QMS records.
 */

import {
  INITIAL_CONTRACTS,
  INITIAL_GOODS_RECEIPTS,
  INITIAL_SUPPLIERS,
} from '@/mocks/manufacturingData'
import { n8nEventBus } from '@/integrations/n8nOrchestrationAdapter'

const QMS_STORAGE_KEY = 'sim_qms_state_v1'

export interface QmsInspectionLot {
  id: string
  lotNumber: string
  grnNumber: string
  poNumber: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  plant: string
  materialSku: string
  materialDescription: string
  inspectedQty: number
  acceptedQty: number
  rejectedQty: number
  measuredSpec: string
  requiredSpec: string
  inspector: string
  inspectionDate: string
  disposition: 'Passed' | 'Quality Hold' | 'Inspection Failed' | 'Pending Inspection'
  certificateRef: string
}

export interface QmsNcrRecord {
  id: string
  ncrNumber: string
  lotNumber: string
  grnNumber: string
  poNumber: string
  supplierId: string
  supplierName: string
  contractNumber: string
  plant: string
  severity: 'Critical' | 'High' | 'Medium' | 'Low'
  rejectedQty: number
  estimatedScrapUsd: number
  defectCategory: 'Coating Thickness' | 'Metallurgical Void' | 'Dimensional Drift' | 'Missing MTC'
  defectDetails: string
  status: 'Open' | 'Under Investigation' | 'Awaiting Supplier' | 'Resolved'
  openedDate: string
  linkedCaseId?: string
  linkedCaseNumber?: string
}

export interface QmsCertificate {
  id: string
  certificateNumber: string
  type: 'Mill Test Certificate (MTC)' | 'CMM Dimensional Report' | 'Ultrasonic NDT Scan' | 'Spectrometry Lab Sheet'
  supplierName: string
  poNumber: string
  grnNumber: string
  issuedDate: string
  verifiedStatus: 'Verified' | 'Rejected' | 'Pending Verification'
  labFacility: string
}

export interface QmsState {
  inspectionLots: QmsInspectionLot[]
  ncrs: QmsNcrRecord[]
  certificates: QmsCertificate[]
}

function buildInitialQmsState(): QmsState {
  const lots: QmsInspectionLot[] = INITIAL_GOODS_RECEIPTS.map((g, idx) => ({
    id: `qms-lot-${idx + 1}`,
    lotNumber: `LOT-2026-${4100 + idx}`,
    grnNumber: g.grnNumber,
    poNumber: g.poNumber,
    supplierId: g.supplierId,
    supplierName: g.supplierName,
    contractId: g.contractId,
    contractNumber: g.contractNumber,
    plant: g.plant,
    materialSku: g.materialSku,
    materialDescription: g.materialDescription,
    inspectedQty: g.receivedQty,
    acceptedQty: g.acceptedQty,
    rejectedQty: g.rejectedQty,
    measuredSpec:
      g.qualityCertificateRef === 'NCR-STR-2026-0451'
        ? '64µm thermal coating (below spec)'
        : g.qualityCertificateRef === 'NCR-MTY-2026-0194'
          ? '1.4mm ultrasonic internal inclusion'
          : '100% within tolerance',
    requiredSpec:
      g.qualityCertificateRef === 'NCR-STR-2026-0451'
        ? '90µm ± 5µm (Annex D)'
        : g.qualityCertificateRef === 'NCR-MTY-2026-0194'
          ? 'Zero voids > 0.8mm (AMS 4928)'
          : 'Contract Annex A Spec',
    inspector: g.plant.includes('Stuttgart') ? 'Dr. Stefan Weber' : 'Rachel Kim',
    inspectionDate: g.receivedDate,
    disposition: g.rejectedQty > 0 ? 'Inspection Failed' : 'Passed',
    certificateRef: g.qualityCertificateRef,
  }))

  const ncrs: QmsNcrRecord[] = [
    {
      id: 'qms-ncr-1',
      ncrNumber: 'NCR-STR-2026-0451',
      lotNumber: 'LOT-2026-4103',
      grnNumber: 'GRN-STR-88142',
      poNumber: 'PO-2026-44651',
      supplierId: 'sup-005',
      supplierName: 'Vanguard Surface Coatings Ltd.',
      contractNumber: 'TOL-2024-0229',
      plant: 'Stuttgart Powertrain (DE-STR-02)',
      severity: 'Critical',
      rejectedQty: 197,
      estimatedScrapUsd: 112900,
      defectCategory: 'Coating Thickness',
      defectDetails:
        '197 turbine housings measured 64µm TBC coating thickness vs 90µm Annex D minimum due to spray booth #2 nozzle drift.',
      status: 'Awaiting Supplier',
      openedDate: '2026-12-01',
      linkedCaseId: 'cas-002',
      linkedCaseNumber: 'SAC-2026-0112',
    },
    {
      id: 'qms-ncr-2',
      ncrNumber: 'NCR-MTY-2026-0194',
      lotNumber: 'LOT-2026-4105',
      grnNumber: 'GRN-MTY-51204',
      poNumber: 'PO-2026-44888',
      supplierId: 'sup-002',
      supplierName: 'Great Lakes Specialty Alloys Inc.',
      contractNumber: 'MSA-2023-0891',
      plant: 'Monterrey Stamping (MX-MTY-03)',
      severity: 'High',
      rejectedQty: 2,
      estimatedScrapUsd: 52800,
      defectCategory: 'Metallurgical Void',
      defectDetails:
        'Ultrasonic NDT scan detected 1.4mm subsurface voids in 2 Grade 5 Titanium forging billets.',
      status: 'Under Investigation',
      openedDate: '2026-12-02',
    },
  ]

  const certificates: QmsCertificate[] = INITIAL_GOODS_RECEIPTS.map((g, idx) => ({
    id: `qms-cert-${idx + 1}`,
    certificateNumber: g.qualityCertificateRef,
    type: g.qualityCertificateRef.startsWith('MTC')
      ? 'Mill Test Certificate (MTC)'
      : g.qualityCertificateRef.startsWith('NDT') || g.qualityCertificateRef.includes('0194')
        ? 'Ultrasonic NDT Scan'
        : g.qualityCertificateRef.includes('0451')
          ? 'Spectrometry Lab Sheet'
          : 'CMM Dimensional Report',
    supplierName: g.supplierName,
    poNumber: g.poNumber,
    grnNumber: g.grnNumber,
    issuedDate: g.receivedDate,
    verifiedStatus: g.rejectedQty > 0 ? 'Rejected' : 'Verified',
    labFacility: g.plant.includes('Stuttgart')
      ? 'Stuttgart Metallurgy Lab'
      : g.plant.includes('Monterrey')
        ? 'Monterrey NDT Center'
        : 'Detroit Receiving QA Lab',
  }))

  return { inspectionLots: lots, ncrs, certificates }
}

class QmsSimulatorStore {
  private state: QmsState
  private listeners = new Set<() => void>()

  constructor() {
    this.state = this.load()
  }

  private load(): QmsState {
    try {
      const raw = window.localStorage.getItem(QMS_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as QmsState
        if (parsed.inspectionLots && parsed.ncrs && parsed.certificates) return parsed
      }
    } catch {
      // Fallback cleanly
    }
    return buildInitialQmsState()
  }

  private persist(): void {
    try {
      window.localStorage.setItem(QMS_STORAGE_KEY, JSON.stringify(this.state))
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

  getSnapshot(): QmsState {
    return this.state
  }

  reset(): void {
    this.state = buildInitialQmsState()
    this.persist()
  }

  createNcr(input: {
    lotId: string
    rejectedQty: number
    estimatedScrapUsd: number
    defectCategory: QmsNcrRecord['defectCategory']
    defectDetails: string
    severity: QmsNcrRecord['severity']
  }): QmsNcrRecord | null {
    const lot = this.state.inspectionLots.find((l) => l.id === input.lotId)
    if (!lot) return null
    const nowDate = new Date().toISOString().slice(0, 10)
    const ncrNumber = `NCR-QMS-2026-${500 + this.state.ncrs.length}`

    const newNcr: QmsNcrRecord = {
      id: `qms-ncr-${Date.now()}`,
      ncrNumber,
      lotNumber: lot.lotNumber,
      grnNumber: lot.grnNumber,
      poNumber: lot.poNumber,
      supplierId: lot.supplierId,
      supplierName: lot.supplierName,
      contractNumber: lot.contractNumber,
      plant: lot.plant,
      severity: input.severity,
      rejectedQty: input.rejectedQty,
      estimatedScrapUsd: input.estimatedScrapUsd,
      defectCategory: input.defectCategory,
      defectDetails: input.defectDetails,
      status: 'Open',
      openedDate: nowDate,
    }

    this.state = {
      ...this.state,
      ncrs: [newNcr, ...this.state.ncrs],
      inspectionLots: this.state.inspectionLots.map((l) =>
        l.id === lot.id
          ? {
              ...l,
              rejectedQty: input.rejectedQty,
              acceptedQty: Math.max(0, l.inspectedQty - input.rejectedQty),
              disposition: 'Inspection Failed',
              certificateRef: ncrNumber,
            }
          : l
      ),
    }
    this.persist()

    // Emit decoupled webhook event via simulated n8n workflow WF-QMS-03
    n8nEventBus.publishFromSource({
      sourceKey: 'QMS',
      eventType: 'Quality Inspection Failed',
      sourceSystem: 'ETQ Reliance QMS',
      supplierId: lot.supplierId,
      supplierName: lot.supplierName,
      plant: lot.plant,
      contractId: lot.contractId,
      contractNumber: lot.contractNumber,
      relatedRef: ncrNumber,
      processingStatus: 'Case Triggered',
      severity: input.severity,
      summary: `QMS Simulator opened ${ncrNumber} on ${lot.grnNumber} (${input.rejectedQty} rejected — ${input.defectCategory}: ${input.defectDetails}).`,
      payloadPreview: {
        ncrNumber,
        lotNumber: lot.lotNumber,
        grnNumber: lot.grnNumber,
        poNumber: lot.poNumber,
        rejectedQty: input.rejectedQty,
        estimatedScrapUsd: input.estimatedScrapUsd,
      },
    })

    return newNcr
  }

  recordInspectionLot(input: {
    supplierId: string
    poNumber: string
    grnNumber: string
    plant: string
    materialSku: string
    materialDescription: string
    acceptedQty: number
    rejectedQty: number
    measuredSpec: string
    requiredSpec: string
    inspector: string
    defectCategory?: QmsNcrRecord['defectCategory']
    defectDetails?: string
    estimatedScrapUsd?: number
    issueCertificate?: boolean
  }): { lot: QmsInspectionLot; ncr?: QmsNcrRecord; certificate?: QmsCertificate } {
    const supplier = INITIAL_SUPPLIERS.find((s) => s.id === input.supplierId) ?? INITIAL_SUPPLIERS[0]
    const contract =
      INITIAL_CONTRACTS.find((c) => c.supplierId === supplier.id) ?? INITIAL_CONTRACTS[0]
    const nowDate = new Date().toISOString().slice(0, 10)
    const lotNumber = `LOT-2026-${4100 + this.state.inspectionLots.length}`
    const inspectedQty = input.acceptedQty + input.rejectedQty
    const hasReject = input.rejectedQty > 0
    const ncrNumber = hasReject ? `NCR-QMS-2026-${500 + this.state.ncrs.length}` : undefined
    const certNumber =
      input.issueCertificate !== false
        ? hasReject
          ? ncrNumber!
          : `QA-LOT-${202600 + this.state.certificates.length}`
        : 'PENDING-MTC'

    const lot: QmsInspectionLot = {
      id: `qms-lot-${Date.now()}`,
      lotNumber,
      grnNumber: input.grnNumber.trim(),
      poNumber: input.poNumber.trim(),
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      contractId: contract.id,
      contractNumber: contract.contractNumber,
      plant: input.plant,
      materialSku: input.materialSku.trim(),
      materialDescription: input.materialDescription.trim() || input.materialSku.trim(),
      inspectedQty,
      acceptedQty: input.acceptedQty,
      rejectedQty: input.rejectedQty,
      measuredSpec: input.measuredSpec.trim(),
      requiredSpec: input.requiredSpec.trim(),
      inspector: input.inspector.trim() || 'Dr. Stefan Weber',
      inspectionDate: nowDate,
      disposition: hasReject ? 'Inspection Failed' : 'Passed',
      certificateRef: certNumber,
    }

    let createdNcr: QmsNcrRecord | undefined
    if (hasReject && ncrNumber) {
      createdNcr = {
        id: `qms-ncr-${Date.now()}`,
        ncrNumber,
        lotNumber,
        grnNumber: lot.grnNumber,
        poNumber: lot.poNumber,
        supplierId: supplier.id,
        supplierName: supplier.legalName,
        contractNumber: contract.contractNumber,
        plant: lot.plant,
        severity: input.rejectedQty >= 50 ? 'Critical' : 'High',
        rejectedQty: input.rejectedQty,
        estimatedScrapUsd: input.estimatedScrapUsd ?? 0,
        defectCategory: input.defectCategory ?? 'Dimensional Drift',
        defectDetails:
          input.defectDetails?.trim() ||
          `${input.rejectedQty} units rejected during incoming QMS inspection (${input.measuredSpec} vs ${input.requiredSpec}).`,
        status: 'Open',
        openedDate: nowDate,
      }
    }

    let createdCert: QmsCertificate | undefined
    if (input.issueCertificate !== false) {
      createdCert = {
        id: `qms-cert-${Date.now()}`,
        certificateNumber: certNumber,
        type: hasReject ? 'Spectrometry Lab Sheet' : 'CMM Dimensional Report',
        supplierName: supplier.legalName,
        poNumber: lot.poNumber,
        grnNumber: lot.grnNumber,
        issuedDate: nowDate,
        verifiedStatus: hasReject ? 'Rejected' : 'Verified',
        labFacility: lot.plant.includes('Stuttgart')
          ? 'Stuttgart Metallurgy Lab'
          : lot.plant.includes('Monterrey')
            ? 'Monterrey NDT Center'
            : 'Detroit Receiving QA Lab',
      }
    }

    this.state = {
      inspectionLots: [lot, ...this.state.inspectionLots],
      ncrs: createdNcr ? [createdNcr, ...this.state.ncrs] : this.state.ncrs,
      certificates: createdCert ? [createdCert, ...this.state.certificates] : this.state.certificates,
    }
    this.persist()

    n8nEventBus.publishFromSource({
      sourceKey: 'QMS',
      eventType: hasReject ? 'Quality Inspection Failed' : 'Goods Receipt Recorded',
      sourceSystem: 'ETQ Reliance QMS',
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      plant: lot.plant,
      contractId: contract.id,
      contractNumber: contract.contractNumber,
      relatedRef: createdNcr ? createdNcr.ncrNumber : lotNumber,
      processingStatus: hasReject ? 'Action Required' : 'Processed',
      severity: hasReject ? 'High' : 'Low',
      summary: `ApexQMS logged ${lotNumber} on ${lot.grnNumber} (${lot.poNumber}): ${input.acceptedQty} accepted, ${input.rejectedQty} rejected.${createdNcr ? ` Opened ${createdNcr.ncrNumber}.` : ''}`,
      payloadPreview: {
        lotNumber,
        ncrNumber: createdNcr?.ncrNumber ?? 'None',
        poNumber: lot.poNumber,
        grnNumber: lot.grnNumber,
        acceptedQty: input.acceptedQty,
        rejectedQty: input.rejectedQty,
      },
    })

    return { lot, ncr: createdNcr, certificate: createdCert }
  }

  updateNcrStatus(ncrId: string, status: QmsNcrRecord['status']): void {
    const target = this.state.ncrs.find((n) => n.id === ncrId)
    if (!target) return

    this.state = {
      ...this.state,
      ncrs: this.state.ncrs.map((n) => (n.id === ncrId ? { ...n, status } : n)),
    }
    this.persist()

    n8nEventBus.publishFromSource({
      sourceKey: 'QMS',
      eventType: 'Goods Receipt Recorded',
      sourceSystem: 'ETQ Reliance QMS',
      supplierId: target.supplierId,
      supplierName: target.supplierName,
      plant: target.plant,
      contractNumber: target.contractNumber,
      relatedRef: target.ncrNumber,
      processingStatus: 'Processed',
      severity: status === 'Resolved' ? 'Low' : 'Medium',
      summary: `QMS NCR ${target.ncrNumber} status updated to "${status}" in ApexQMS Simulator.`,
      payloadPreview: { ncrNumber: target.ncrNumber, status },
    })
  }
}

export const qmsSimulatorStore = new QmsSimulatorStore()
