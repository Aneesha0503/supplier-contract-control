/**
 * Independent Email Simulator Domain Store (ApexMail — Enterprise Supplier Communications).
 *
 * SYSTEM BOUNDARY:
 * - Owns simulated enterprise inboxes, sent folders, supplier threads, replies, and attachments
 *   under its own isolated localStorage namespace (`sim_email_state_v1`).
 * - Publishes normalized communication events to SCC strictly through the simulated n8n bus (WF-MAIL-02).
 * - SCC consumes email evidence strictly read-only via `sccSourceAdapter` and never mutates mail state.
 */

import { INITIAL_CONTRACTS, INITIAL_SUPPLIERS } from '@/mocks/manufacturingData'
import { n8nEventBus } from '@/integrations/n8nOrchestrationAdapter'
import type { EmailAttachment, SimulatedEmail } from '@/types/platformWorkspaces'

const EMAIL_STORAGE_KEY = 'sim_email_state_v1'

export interface EmailState {
  emails: SimulatedEmail[]
}

export const INITIAL_SIMULATED_EMAILS: SimulatedEmail[] = [
  {
    id: 'email-101',
    emailCode: 'EMAIL-2026-101',
    subject: 'Price Revision Request & Q4 Invoice INV-RM-90441 — PO-2026-44812',
    scenarioTag: 'Price Revision Request',
    folder: 'inbox',
    fromName: 'Klaus Lindemann',
    fromEmail: 'k.lindemann@rheinmetall-precision.de',
    fromRole: 'VP Key Accounts',
    toEmail: 'procurement-ops@apex-manufacturing.com',
    supplierId: 'sup-001',
    supplierName: 'RheinMetall Precision Systems GmbH',
    contractId: 'ctr-001',
    contractNumber: 'MSA-2024-0142',
    poNumber: 'PO-2026-44812',
    invoiceNumber: 'INV-RM-90441',
    caseId: 'cas-003',
    caseNumber: 'SAC-2026-0109',
    correlationChainId: 'chain-rm-price',
    receivedAt: '2026-12-05T09:14:00Z',
    read: false,
    flagged: true,
    preview:
      'Due to 7075 aluminum billet energy surcharges in Q4, we have adjusted unit billing to $429.50 on INV-RM-90441 (3,000 units)...',
    thread: [
      {
        id: 'm-101-1',
        senderName: 'Klaus Lindemann',
        senderEmail: 'k.lindemann@rheinmetall-precision.de',
        recipientEmail: 'procurement-ops@apex-manufacturing.com',
        timestamp: '2026-12-05T09:14:00Z',
        body: `Dear Elena & Accounts Payable Team,\n\nPlease find attached Invoice INV-RM-90441 covering 3,000 units of HM-4420-X Hydraulic Valve Manifolds delivered under PO-2026-44812 (GRN-STR-88210).\n\nDue to Q4 European CNC machining energy costs and raw 7075 billet increases, we are requesting a unit price revision from $412.00 to $429.50/unit (+4.25%), reflected on the submitted invoice totaling $1,288,500.\n\nPlease confirm acceptance so we can maintain priority January slot allocation.\n\nBest regards,\nKlaus Lindemann\nVP Key Accounts, RheinMetall Precision Systems GmbH`,
      },
      {
        id: 'm-101-2',
        senderName: 'Elena Rostova',
        senderEmail: 'e.rostova@apex-manufacturing.com',
        recipientEmail: 'k.lindemann@rheinmetall-precision.de',
        timestamp: '2026-12-05T14:32:00Z',
        body: `Hi Klaus,\n\nThank you for sending the invoice. Under MSA-2024-0142 Schedule B, unit pricing for HM-4420-X is fixed at $412.00/unit with a maximum variance tolerance of 1.5% unless a bilateral written amendment is signed prior to shipment.\n\nOur Supplier Contract Control system has flagged the +$52,500 variance on INV-RM-90441. Please issue a revised invoice or credit memo at $412.00/unit while we review any 2027 indexation proposal separately.\n\nRegards,\nElena Rostova`,
      },
    ],
    attachments: [
      {
        id: 'att-101-1',
        fileName: 'INV-RM-90441_RheinMetall_3000pcs.pdf',
        fileType: 'PDF',
        sizeKb: 412,
        extractedSummary:
          'Billed 3,000 EA @ $429.50 = $1,288,500 (Contract rate $412.00 = $1,236,000; +$52,500 overbill)',
        linkedDocCode: 'DOC-INV-90441',
      },
      {
        id: 'att-101-2',
        fileName: 'Q4_Aluminum_Energy_Surcharge_Proposal.xlsx',
        fileType: 'XLSX',
        sizeKb: 186,
        extractedSummary:
          'Unilateral supplier cost breakdown (+4.25%) without executed contract amendment signature.',
      },
    ],
    evidenceRelation: 'Contradicts Contract',
    evidenceNote:
      'Confirms supplier applied an unapproved +4.25% price increase ($17.50/unit) without executing an MSA amendment.',
  },
  {
    id: 'email-102',
    emailCode: 'EMAIL-2026-102',
    subject: 'Updated Invoice INV-GL-62918 — LME Nickel Surcharge Notice (PO-2026-44790)',
    scenarioTag: 'Updated Invoice',
    folder: 'inbox',
    fromName: 'Marcus Vance',
    fromEmail: 'mvance@greatlakesalloys.com',
    fromRole: 'Commercial Director',
    toEmail: 'ap-detroit@apex-manufacturing.com',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    poNumber: 'PO-2026-44790',
    invoiceNumber: 'INV-GL-62918',
    caseId: 'cas-001',
    caseNumber: 'SAC-2026-0114',
    correlationChainId: 'chain-gl-surcharge',
    receivedAt: '2026-12-04T15:40:00Z',
    read: false,
    flagged: true,
    preview:
      'Attached is updated invoice INV-GL-62918 for 488 MT of 316L Cold-Rolled Stainless Coil reflecting our Q4 LME alloy adjustment...',
    thread: [
      {
        id: 'm-102-1',
        senderName: 'Marcus Vance',
        senderEmail: 'mvance@greatlakesalloys.com',
        recipientEmail: 'ap-detroit@apex-manufacturing.com',
        timestamp: '2026-12-04T15:40:00Z',
        body: `Detroit AP & Procurement,\n\nAttached is updated invoice INV-GL-62918 for 488 MT of 316L Stainless Coils delivered to Detroit Assembly (GRN-DET-74105, PO-2026-44790).\n\nDue to spot nickel volatility, our unit rate includes an $438.50/MT alloy pass-through bringing the unit rate to $4,278.50/MT (Total: $2,087,908). Mill Test Certificate MTC-GL-2026-8834 is enclosed.\n\nMarcus Vance\nCommercial Director, Great Lakes Specialty Alloys Inc.`,
      },
    ],
    attachments: [
      {
        id: 'att-102-1',
        fileName: 'INV-GL-62918_Updated_Alloy_Surcharge.pdf',
        fileType: 'PDF',
        sizeKb: 528,
        extractedSummary:
          '488 MT @ $4,278.50 vs MSA-2023-0891 Sec 6.3 cap ($3,840.00). Variance: +$213,988.',
        linkedDocCode: 'DOC-INV-62918',
      },
      {
        id: 'att-102-2',
        fileName: 'MTC-GL-2026-8834_HeatCert.pdf',
        fileType: 'PDF',
        sizeKb: 940,
        extractedSummary:
          'Mill Test Certificate verified compliant with ASTM A240 316L chemical composition.',
      },
    ],
    evidenceRelation: 'Contradicts Contract',
    evidenceNote:
      'Primary evidence for SAC-2026-0114: billing exceeds MSA-2023-0891 Section 6.3 hard surcharge ceiling by $213,988.',
  },
  {
    id: 'email-103',
    emailCode: 'EMAIL-2026-103',
    subject: 'Partial Shipment Confirmation — PO-2026-44120 (1,020 of 1,200 Valves)',
    scenarioTag: 'Partial Shipment',
    folder: 'inbox',
    fromName: 'Derek Holloway',
    fromEmail: 'd.holloway@apexhydraulics.example',
    fromRole: 'Supply Chain Operations',
    toEmail: 'detroit-receiving@apex-manufacturing.com',
    supplierId: 'sup-007',
    supplierName: 'Apex Industrial Hydraulics Co.',
    contractId: 'ctr-007',
    contractNumber: 'BPA-2024-0673',
    poNumber: 'PO-2026-44120',
    invoiceNumber: 'INV-AX-31004',
    caseId: 'cas-005',
    caseNumber: 'SAC-2026-0094',
    correlationChainId: 'chain-ax-shortfall',
    receivedAt: '2026-12-02T11:22:00Z',
    read: true,
    flagged: true,
    preview:
      'Confirming partial dispatch of 1,020 Proportional Relief Valves against PO-2026-44120. Remaining 180 units backordered due to spool shortage...',
    thread: [
      {
        id: 'm-103-1',
        senderName: 'Derek Holloway',
        senderEmail: 'd.holloway@apexhydraulics.example',
        recipientEmail: 'detroit-receiving@apex-manufacturing.com',
        timestamp: '2026-12-02T11:22:00Z',
        body: `Hello Detroit Receiving,\n\nWe are confirming partial shipment of 1,020 units of HV-9020-PR against PO-2026-44120 (ordered 1,200 units). The remaining 180 units are delayed due to sub-tier hardened spool machining bottlenecks and will ship Dec 19.\n\nNote: Our automated ERP billing batch inadvertently generated INV-AX-31004 for the full 1,200 units ($326,004). Please hold the $48,901 shortfall balance until our credit memo posts.\n\nRegards,\nDerek Holloway`,
      },
    ],
    attachments: [
      {
        id: 'att-103-1',
        fileName: 'PackingList_PO-2026-44120_1020pcs.pdf',
        fileType: 'PDF',
        sizeKb: 274,
        extractedSummary:
          'Packing list confirms physical dispatch of 1,020 EA matching GRN-DET-73992 (180 EA short).',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote:
      'Supplier explicitly confirms 180-unit partial delivery while INV-AX-31004 billed all 1,200 units (+$48,901 overbill).',
  },
  {
    id: 'email-104',
    emailCode: 'EMAIL-2026-104',
    subject: 'Response to NCR-STR-2026-0451 Quality Rejection & Replacement Batch Schedule',
    scenarioTag: 'Quality Rejection Response',
    folder: 'inbox',
    fromName: 'Claire Beaumont',
    fromEmail: 'c.beaumont@vanguardcoatings.co.uk',
    fromRole: 'Quality Assurance Director',
    toEmail: 'stuttgart-qms@apex-manufacturing.com',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    poNumber: 'PO-2026-44651',
    invoiceNumber: 'INV-VG-11824',
    caseId: 'cas-002',
    caseNumber: 'SAC-2026-0112',
    correlationChainId: 'chain-vg-quality',
    receivedAt: '2026-12-03T16:08:00Z',
    read: false,
    flagged: true,
    preview:
      'We have reviewed NCR-STR-2026-0451 covering 197 rejected TBC-coated housings on GRN-STR-88142. Plasma spray booth #2 nozzle drift identified...',
    thread: [
      {
        id: 'm-104-1',
        senderName: 'Claire Beaumont',
        senderEmail: 'c.beaumont@vanguardcoatings.co.uk',
        recipientEmail: 'stuttgart-qms@apex-manufacturing.com',
        timestamp: '2026-12-03T16:08:00Z',
        body: `Dear Dr. Weber & Elena,\n\nWe acknowledge receipt of NCR-STR-2026-0451 rejecting 197 units from GRN-STR-88142 (PO-2026-44651) for sub-spec 64µm thermal barrier coating thickness.\n\nRoot cause analysis traced the variance to plasma spray booth #2 powder feeder drift. We accept rework credit for the coating fee ($14,677 on INV-VG-11824), but we are reviewing the $112,900 customer-furnished core scrap claim under TOL-2024-0229 Sec 7.3 pending joint metallography.\n\nReplacement stripping & recoating batch of 197 units is scheduled for dispatch Dec 14.\n\nClaire Beaumont\nQuality Assurance Director`,
      },
    ],
    attachments: [
      {
        id: 'att-104-1',
        fileName: '8D_CAPA_Report_NCR-STR-2026-0451.pdf',
        fileType: 'PDF',
        sizeKb: 1120,
        extractedSummary:
          '8D root cause confirms booth #2 nozzle drift; supplier disputes full core replacement value.',
      },
      {
        id: 'att-104-2',
        fileName: 'Coating_Micron_Spectrometry_Log.csv',
        fileType: 'CSV',
        sizeKb: 94,
        extractedSummary: 'Batch telemetry showing coating drop from 92µm to 64µm across lot #B-442.',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote:
      'Confirms root cause on 197 rejected units ($14,677 invoice hold + $112,900 disputed core scrap claim in SAC-2026-0112).',
  },
  {
    id: 'email-105',
    emailCode: 'EMAIL-2026-105',
    subject: 'Delivery Delay Alert — Monterrey Container Batch PO-2026-44962',
    scenarioTag: 'Delivery Delay',
    folder: 'inbox',
    fromName: 'Lukas Brenner',
    fromEmail: 'l.brenner@bavariafreight.de',
    fromRole: 'Key Account Logistics',
    toEmail: 'monterrey-logistics@apex-manufacturing.com',
    supplierId: 'sup-006',
    supplierName: 'Bavaria Heavy Packaging & Freight AG',
    contractId: 'ctr-006',
    contractNumber: 'LOG-2025-0104',
    poNumber: 'PO-2026-44962',
    invoiceNumber: 'INV-BV-40218',
    receivedAt: '2026-12-06T07:50:00Z',
    read: true,
    flagged: false,
    preview:
      'Port of Veracruz customs congestion has delayed 4 containers on PO-2026-44962 by 72 hours. Updated rail transfer schedule attached...',
    thread: [
      {
        id: 'm-105-1',
        senderName: 'Lukas Brenner',
        senderEmail: 'l.brenner@bavariafreight.de',
        recipientEmail: 'monterrey-logistics@apex-manufacturing.com',
        timestamp: '2026-12-06T07:50:00Z',
        body: `Monterrey Logistics Team,\n\nPlease be advised that 4 of 18 containers under PO-2026-44962 are experiencing a 72-hour customs clearance delay at Veracruz. Revised Monterrey plant gate ETA is Dec 11.\n\nWe will provide gate-in timestamps once released to substantiate any detention charges per LOG-2025-0104 Sec 6.8.\n\nLukas Brenner`,
      },
    ],
    attachments: [
      {
        id: 'att-105-1',
        fileName: 'Veracruz_Rail_Manifest_PO44962.pdf',
        fileType: 'PDF',
        sizeKb: 318,
        extractedSummary:
          'Confirms 72-hour port delay; missing signed gate detention logs for Sec 6.8 compliance.',
      },
    ],
    evidenceRelation: 'Contextual Evidence',
    evidenceNote:
      'Correlates with EXC-2026-0380 (detention accessorials lacking security gate timestamps).',
  },
  {
    id: 'email-106',
    emailCode: 'EMAIL-2026-106',
    subject: 'Material Shortage Advisory — Grade 5 Titanium Billet Melt Schedule (PO-2026-44888)',
    scenarioTag: 'Material Shortage',
    folder: 'inbox',
    fromName: 'Marcus Vance',
    fromEmail: 'mvance@greatlakesalloys.com',
    fromRole: 'Commercial Director',
    toEmail: 'procurement-ops@apex-manufacturing.com',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    poNumber: 'PO-2026-44888',
    invoiceNumber: 'INV-GL-62971',
    receivedAt: '2026-12-01T13:18:00Z',
    read: true,
    flagged: false,
    preview:
      'Titanium sponge allocation tightening across Q1 2027. Two replacement billets for Monterrey NCR-MTY-2026-0194 prioritized for Dec 18 melt...',
    thread: [
      {
        id: 'm-106-1',
        senderName: 'Marcus Vance',
        senderEmail: 'mvance@greatlakesalloys.com',
        recipientEmail: 'procurement-ops@apex-manufacturing.com',
        timestamp: '2026-12-01T13:18:00Z',
        body: `David,\n\nWe are alerting Apex of global aerospace-grade titanium sponge tightness affecting Q1 2027 deliveries. For the 2 billets rejected under NCR-MTY-2026-0194 (PO-2026-44888), we have reserved melt slot #441 on Dec 18.\n\nMarcus Vance`,
      },
    ],
    attachments: [],
    evidenceRelation: 'Contextual Evidence',
    evidenceNote:
      'Documents supply constraint and replacement melt commitment for 2 rejected billets on GRN-MTY-51204.',
  },
  {
    id: 'email-107',
    emailCode: 'EMAIL-2026-107',
    subject: 'Replacement Material Dispatch Confirmed — Tracking & Zero-Cost Replacement Memo',
    scenarioTag: 'Replacement Dispatch',
    folder: 'inbox',
    fromName: 'Claire Beaumont',
    fromEmail: 'c.beaumont@vanguardcoatings.co.uk',
    fromRole: 'Quality Assurance Director',
    toEmail: 'stuttgart-receiving@apex-manufacturing.com',
    supplierId: 'sup-005',
    supplierName: 'Vanguard Surface Coatings Ltd.',
    contractId: 'ctr-005',
    contractNumber: 'TOL-2024-0229',
    poNumber: 'PO-2026-44651',
    caseId: 'cas-002',
    caseNumber: 'SAC-2026-0112',
    correlationChainId: 'chain-vg-quality',
    receivedAt: '2026-12-09T07:25:00Z',
    read: false,
    flagged: false,
    preview:
      'Confirming air-freight dispatch of 197 reworked TBC turbine housings with full 94µm post-recalibration inspection certificates...',
    thread: [
      {
        id: 'm-107-1',
        senderName: 'Claire Beaumont',
        senderEmail: 'c.beaumont@vanguardcoatings.co.uk',
        recipientEmail: 'stuttgart-receiving@apex-manufacturing.com',
        timestamp: '2026-12-09T07:25:00Z',
        body: `Stuttgart Receiving & Quality,\n\n197 replacement coated housings under NCR-STR-2026-0451 have departed Coventry via DHL Freight Express (AWB 774-9920-41). Every housing passed post-recalibration coating spectrometry at 93–96µm.\n\nZero-charge replacement delivery note is attached.\n\nClaire Beaumont`,
      },
    ],
    attachments: [
      {
        id: 'att-107-1',
        fileName: 'Replacement_Dispatch_AWB_774992041.pdf',
        fileType: 'PDF',
        sizeKb: 248,
        extractedSummary:
          'Confirms zero-charge replacement dispatch of 197 reworked housings; pending Stuttgart GRN verification.',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote:
      'Provides CAPA remediation evidence toward SAC-2026-0112 closure once Stuttgart receiving confirms inspection.',
  },
  {
    id: 'email-108',
    emailCode: 'EMAIL-2026-108',
    subject: 'Formal Discrepancy Notice Issued — SAC-2026-0114 Alloy Surcharge Recovery ($214,000)',
    scenarioTag: 'Updated Invoice',
    folder: 'sent',
    fromName: 'David Chen',
    fromEmail: 'd.chen@apex-manufacturing.com',
    fromRole: 'North America Contract Lead',
    toEmail: 'mvance@greatlakesalloys.com',
    supplierId: 'sup-002',
    supplierName: 'Great Lakes Specialty Alloys Inc.',
    contractId: 'ctr-002',
    contractNumber: 'MSA-2023-0891',
    poNumber: 'PO-2026-44790',
    invoiceNumber: 'INV-GL-62918',
    caseId: 'cas-001',
    caseNumber: 'SAC-2026-0114',
    correlationChainId: 'chain-gl-surcharge',
    receivedAt: '2026-12-06T18:05:00Z',
    read: true,
    flagged: false,
    preview:
      'Formal contractual recovery notice for Case SAC-2026-0114 requesting $214,000 invoice offset under MSA-2023-0891 Section 6.3...',
    thread: [
      {
        id: 'm-108-1',
        senderName: 'David Chen',
        senderEmail: 'd.chen@apex-manufacturing.com',
        recipientEmail: 'mvance@greatlakesalloys.com',
        timestamp: '2026-12-06T18:05:00Z',
        body: `Marcus,\n\nAttached is our formal Supplier Assurance Case evidence pack (SAC-2026-0114) documenting $213,988 in unapproved Q4 alloy surcharges on INV-GL-62918 exceeding the MSA-2023-0891 Section 6.3 ceiling.\n\nPayment of the excess surcharge portion remains on AP hold pending credit memo issuance.\n\nDavid Chen\nNorth America Contract Lead`,
      },
    ],
    attachments: [
      {
        id: 'att-108-1',
        fileName: 'SAC-2026-0114_Evidence_Pack.pdf',
        fileType: 'PDF',
        sizeKb: 1480,
        extractedSummary:
          'Compiled SCC audit pack linking MSA-2023-0891 §6.3, PO-2026-44790, GRN-DET-74105, and INV-GL-62918.',
      },
    ],
    evidenceRelation: 'Supports Finding',
    evidenceNote: 'Outbound formal recovery claim notice issued to supplier for SAC-2026-0114.',
  },
]

function buildInitialEmailState(): EmailState {
  return {
    emails: INITIAL_SIMULATED_EMAILS,
  }
}

class EmailSimulatorStore {
  private state: EmailState
  private listeners = new Set<() => void>()

  constructor() {
    this.state = this.loadState()
  }

  private loadState(): EmailState {
    try {
      const raw = window.localStorage.getItem(EMAIL_STORAGE_KEY)
      if (raw) {
        const parsed = JSON.parse(raw) as EmailState
        if (Array.isArray(parsed.emails) && parsed.emails.length > 0) {
          return parsed
        }
      }
    } catch {
      // Fall back cleanly to initial seeded emails
    }
    return buildInitialEmailState()
  }

  private persist(): void {
    try {
      window.localStorage.setItem(EMAIL_STORAGE_KEY, JSON.stringify(this.state))
    } catch {
      // Ignore storage quota errors
    }
    this.listeners.forEach((fn) => fn())
  }

  subscribe(listener: () => void): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  getSnapshot(): EmailState {
    return this.state
  }

  reset(): void {
    this.state = buildInitialEmailState()
    this.persist()
  }

  markEmailRead(emailId: string): void {
    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) => (e.id === emailId ? { ...e, read: true } : e)),
    }
    this.persist()
  }

  toggleEmailFlag(emailId: string): void {
    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) => (e.id === emailId ? { ...e, flagged: !e.flagged } : e)),
    }
    this.persist()
  }

  archiveEmail(emailId: string): void {
    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) =>
        e.id === emailId ? { ...e, folder: e.folder === 'archived' ? 'inbox' : 'archived' } : e
      ),
    }
    this.persist()
  }

  receiveSupplierEmail(input: {
    supplierId: string
    poNumber?: string
    invoiceNumber?: string
    subject: string
    scenarioTag: SimulatedEmail['scenarioTag']
    body: string
    evidenceRelation: SimulatedEmail['evidenceRelation']
    evidenceNote: string
    attachmentName?: string
  }): SimulatedEmail {
    const supplier = INITIAL_SUPPLIERS.find((s) => s.id === input.supplierId) ?? INITIAL_SUPPLIERS[0]
    const contract =
      INITIAL_CONTRACTS.find((c) => c.supplierId === supplier.id) ?? INITIAL_CONTRACTS[0]
    const nowIso = new Date().toISOString()
    const codeNum = 101 + this.state.emails.length
    const emailCode = `EMAIL-2026-${codeNum}`
    const trimmedPo = input.poNumber?.trim() || undefined
    const trimmedInv = input.invoiceNumber?.trim() || undefined

    const attachments: EmailAttachment[] = input.attachmentName?.trim()
      ? [
          {
            id: `att-${Date.now()}`,
            fileName: input.attachmentName.trim(),
            fileType: input.attachmentName.toLowerCase().endsWith('.xlsx')
              ? 'XLSX'
              : input.attachmentName.toLowerCase().endsWith('.csv')
                ? 'CSV'
                : 'PDF',
            sizeKb: 310,
            extractedSummary: input.evidenceNote.trim() || input.subject.trim(),
          },
        ]
      : []

    const newEmail: SimulatedEmail = {
      id: `email-${Date.now()}`,
      emailCode,
      subject: input.subject.trim(),
      scenarioTag: input.scenarioTag,
      folder: 'inbox',
      fromName: supplier.primaryContact.name,
      fromEmail: supplier.primaryContact.email,
      fromRole: supplier.primaryContact.role,
      toEmail: 'procurement-ops@apex-manufacturing.com',
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      contractId: contract.id,
      contractNumber: contract.contractNumber,
      poNumber: trimmedPo,
      invoiceNumber: trimmedInv,
      receivedAt: nowIso,
      read: false,
      flagged: input.evidenceRelation === 'Contradicts Contract',
      preview: input.body.trim().slice(0, 140),
      thread: [
        {
          id: `msg-${Date.now()}`,
          senderName: supplier.primaryContact.name,
          senderEmail: supplier.primaryContact.email,
          recipientEmail: 'procurement-ops@apex-manufacturing.com',
          timestamp: nowIso,
          body: input.body.trim(),
        },
      ],
      attachments,
      evidenceRelation: input.evidenceRelation,
      evidenceNote: input.evidenceNote.trim() || input.subject.trim(),
    }

    this.state = {
      ...this.state,
      emails: [newEmail, ...this.state.emails],
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'EMAIL',
      eventType: 'Supplier Email Received',
      sourceSystem: 'ApexMail (Exchange Sim)',
      supplierId: supplier.id,
      supplierName: supplier.legalName,
      plant: supplier.plantsServed[0] ?? 'Procurement Desk',
      contractId: contract.id,
      contractNumber: contract.contractNumber,
      relatedRef: emailCode,
      processingStatus:
        input.evidenceRelation === 'Contradicts Contract' ? 'Action Required' : 'Processed',
      severity: input.evidenceRelation === 'Contradicts Contract' ? 'High' : 'Low',
      summary: `Inbound supplier email ${emailCode} (${input.scenarioTag})${trimmedPo ? ` referencing ${trimmedPo}` : ''}: ${input.subject.trim()}`,
      payloadPreview: {
        emailCode,
        poNumber: trimmedPo ?? 'N/A',
        contractNumber: contract.contractNumber,
        evidenceRelation: input.evidenceRelation,
      },
    })

    this.persist()
    return newEmail
  }

  replyToEmail(emailId: string, body: string, senderName: string, senderEmail: string): void {
    const email = this.state.emails.find((e) => e.id === emailId)
    if (!email || !body.trim()) return
    const nowIso = new Date().toISOString()

    this.state = {
      ...this.state,
      emails: this.state.emails.map((e) =>
        e.id === emailId
          ? {
              ...e,
              read: true,
              thread: [
                ...e.thread,
                {
                  id: `msg-${Date.now()}`,
                  senderName,
                  senderEmail,
                  recipientEmail: e.fromEmail,
                  timestamp: nowIso,
                  body: body.trim(),
                },
              ],
            }
          : e
      ),
    }

    n8nEventBus.publishFromSource({
      sourceKey: 'EMAIL',
      eventType: 'Supplier Email Received',
      sourceSystem: 'ApexMail (Exchange Sim)',
      supplierId: email.supplierId,
      supplierName: email.supplierName,
      plant: 'Procurement Desk',
      contractId: email.contractId,
      contractNumber: email.contractNumber,
      relatedRef: email.emailCode,
      processingStatus: 'Processed',
      severity: 'Low',
      relatedCaseId: email.caseId,
      relatedCaseNumber: email.caseNumber,
      correlationChainId: email.correlationChainId,
      summary: `Recorded supplier communication reply on thread ${email.emailCode} (${email.subject}).`,
      payloadPreview: {
        emailCode: email.emailCode,
        contractNumber: email.contractNumber,
        poNumber: email.poNumber ?? 'N/A',
      },
    })

    this.persist()
  }
}

export const emailSimulatorStore = new EmailSimulatorStore()
