// Shared TypeScript contracts for Conversational AI, ERP Simulator, Email Simulator,
// Event Monitoring, and Evidence Correlation workspaces (UI-First Mock Data Contracts)

export interface AiCitation {
  id: string
  type: 'Contract' | 'Purchase Order' | 'Goods Receipt' | 'Quality NCR' | 'Invoice' | 'Email' | 'Assurance Case'
  reference: string
  sourceSystem: string
  excerpt: string
  verified: boolean
  route?: string
}

export interface AiComparisonRow {
  label: string
  expected: string
  actual: string
  variance: string
  status: 'Matched' | 'Price Variance' | 'Quantity Shortfall' | 'Quality Hold' | 'Unapproved Surcharge' | 'SLA Breach'
}

export interface AiStructuredBlock {
  executiveSummary: string
  status: 'Potential Discrepancy' | 'Confirmed Non-Compliance' | 'Evidence Insufficient' | 'Compliant'
  confidencePct: number
  evidenceCompletenessPct: number
  supplier?: {
    id: string
    name: string
    code: string
    plant?: string
  }
  contract?: {
    id: string
    number: string
    obligationClause: string
    obligationTitle: string
  }
  financialImpact?: {
    amountUsd: number
    label: string
    calculationNote: string
  }
  keyFindings: string[]
  expectedVsActual: AiComparisonRow[]
  citations: AiCitation[]
  recommendedAction: string
  relatedRefs: {
    caseId?: string
    caseNumber?: string
    poNumber?: string
    invoiceNumber?: string
    correlationChainId?: string
    emailId?: string
  }
  followUpQuestions: string[]
}

export interface AiChatMessage {
  id: string
  role: 'user' | 'assistant'
  timestamp: string
  content: string
  structured?: AiStructuredBlock
  error?: string
}

export interface AiConversation {
  id: string
  title: string
  updatedAt: string
  category: 'Price Variance' | 'Delivery & Quantity' | 'Quality' | 'Exposure & Obligations' | 'General'
  messages: AiChatMessage[]
}

// ── ERP Simulator Types (Standalone External ERP Environment) ───────────────

export type ErpPoStatus = 'Open' | 'Partially Delivered' | 'Delivered' | 'Delayed' | 'Closed'

export interface ErpPoLineItem {
  lineNumber: number
  skuCode: string
  materialDescription: string
  uom: string
  orderedQty: number
  receivedQty: number
  unitPriceUsd: number
  lineTotalUsd: number
}

export interface ErpPurchaseOrder {
  id: string
  poNumber: string
  supplierId: string
  supplierCode: string
  supplierName: string
  plant: string
  contractId: string
  contractNumber: string
  materialSku: string
  materialDescription: string
  orderedQty: number
  unitPriceUsd: number
  totalAmountUsd: number
  orderDate: string
  expectedDeliveryDate: string
  status: ErpPoStatus
  lineItems: ErpPoLineItem[]
}

export interface ErpGoodsReceipt {
  id: string
  grnNumber: string
  poNumber: string
  supplierId: string
  supplierName: string
  plant: string
  materialSku: string
  receivedQty: number
  acceptedQty: number
  rejectedQty: number
  receiptDate: string
  inspectionStatus: 'Passed' | 'Quality Hold' | 'Pending Inspection'
  warehouseDock: string
}

export interface ErpQualityRecord {
  id: string
  inspectionNumber: string
  grnNumber: string
  poNumber: string
  supplierName: string
  plant: string
  materialSku: string
  inspectedQty: number
  acceptedQty: number
  rejectedQty: number
  defectSummary: string
  inspector: string
  inspectionDate: string
  result: 'Passed' | 'Inspection Failed' | 'Pending Inspection'
}

export interface ErpInvoice {
  id: string
  invoiceNumber: string
  poNumber: string
  grnNumber?: string
  supplierId: string
  supplierName: string
  contractNumber: string
  invoiceDate: string
  dueDate: string
  contractedAmountUsd: number
  invoiceAmountUsd: number
  taxUsd: number
  totalWithTaxUsd: number
  varianceUsd: number
  invoiceStatus: 'Matched' | 'Price Variance' | 'Quantity Shortfall' | 'Quality Hold' | 'Unapproved Surcharge'
  paymentStatus: 'Paid' | 'Pending Payment' | 'Payment Scheduled' | 'Payment Held' | 'Overdue'
}

export interface ErpPayment {
  id: string
  paymentRef: string
  invoiceNumber: string
  supplierName: string
  amountUsd: number
  paymentDate: string
  method: 'ACH / Wire' | 'SEPA Transfer' | 'Invoice Offset'
  status: 'Paid' | 'Payment Scheduled' | 'Payment Held'
}

export interface ErpMaterial {
  skuCode: string
  description: string
  category: string
  uom: string
  standardCostUsd: number
  preferredSupplier: string
  activePlant: string
  inspectionRequired: boolean
}

export interface ErpTransactionEntry {
  id: string
  timestamp: string
  txnCode: string
  module: 'PO' | 'GRN' | 'QMS' | 'AP Invoice' | 'Treasury Payment'
  reference: string
  supplierName: string
  plant: string
  amountUsd?: number
  summary: string
  emittedToScc: boolean
}

// ── Email Simulator Types (Standalone External Mail Environment) ────────────

export type EmailFolder = 'inbox' | 'sent' | 'conversations' | 'flagged' | 'attachments' | 'archived'

export interface EmailAttachment {
  id: string
  fileName: string
  fileType: 'PDF' | 'XLSX' | 'CSV' | 'PNG'
  sizeKb: number
  extractedSummary: string
  linkedDocCode?: string
}

export interface EmailThreadMessage {
  id: string
  senderName: string
  senderEmail: string
  recipientEmail: string
  timestamp: string
  body: string
}

export interface SimulatedEmail {
  id: string
  emailCode: string
  subject: string
  scenarioTag:
    | 'Delivery Delay'
    | 'Price Revision Request'
    | 'Partial Shipment'
    | 'Material Shortage'
    | 'Updated Invoice'
    | 'Quality Rejection Response'
    | 'Replacement Dispatch'
  folder: 'inbox' | 'sent' | 'archived'
  fromName: string
  fromEmail: string
  fromRole: string
  toEmail: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  poNumber?: string
  invoiceNumber?: string
  caseId?: string
  caseNumber?: string
  correlationChainId?: string
  receivedAt: string
  read: boolean
  flagged: boolean
  preview: string
  thread: EmailThreadMessage[]
  attachments: EmailAttachment[]
  evidenceRelation: 'Supports Finding' | 'Contradicts Contract' | 'Contextual Evidence'
  evidenceNote: string
}

// ── Event Monitoring Types ──────────────────────────────────────────────────

export type BusinessEventType =
  | 'Purchase Order Created'
  | 'Purchase Order Updated'
  | 'Goods Receipt Recorded'
  | 'Invoice Submitted'
  | 'Payment Processed'
  | 'Quality Inspection Failed'
  | 'Delivery Delayed'
  | 'Supplier Email Received'
  | 'Document Published'
  | 'Document Revised'
  | 'Obligation Due Approaching'

export interface BusinessEventRecord {
  id: string
  eventCode: string
  eventType: BusinessEventType
  sourceSystem:
    | 'ApexERP (SAP S/4HANA Sim)'
    | 'Manhattan WMS'
    | 'ETQ Reliance QMS'
    | 'Oracle Fusion AP'
    | 'ApexMail (Exchange Sim)'
    | 'ApexDMS (SharePoint Sim)'
    | 'SCC Contract Monitor'
  supplierId: string
  supplierName: string
  plant: string
  contractId?: string
  contractNumber?: string
  relatedRef: string
  timestamp: string
  processingStatus: 'Processed' | 'Case Triggered' | 'Pending Review' | 'Action Required'
  severity: 'Low' | 'Medium' | 'High' | 'Critical'
  relatedCaseId?: string
  relatedCaseNumber?: string
  correlationChainId?: string
  summary: string
  payloadPreview: Record<string, string | number>
}

// ── Evidence Correlation Types ──────────────────────────────────────────────

export type CorrelationNodeType =
  | 'Contract'
  | 'Obligation'
  | 'Purchase Order'
  | 'Goods Receipt'
  | 'Quality Inspection'
  | 'Supplier Email'
  | 'Invoice'
  | 'Assurance Finding'
  | 'Assurance Case'

export interface CorrelationNode {
  id: string
  stepOrder: number
  type: CorrelationNodeType
  reference: string
  title: string
  sourceSystem: string
  timestamp: string
  verificationStatus: 'Verified' | 'Pending Verification' | 'Disputed'
  alignment: 'Supports' | 'Contradicts' | 'Contextual'
  keyMetrics: Array<{ label: string; value: string }>
  summary: string
  provenanceHash: string
  route?: string
}

export interface CorrelationChain {
  id: string
  chainCode: string
  title: string
  supplierId: string
  supplierName: string
  contractId: string
  contractNumber: string
  obligationRef: string
  obligationSummary: string
  plant: string
  poNumber: string
  invoiceNumber: string
  caseId?: string
  caseNumber?: string
  financialVarianceUsd: number
  evidenceCompletenessPct: number
  overallStatus: 'Potential Discrepancy' | 'Confirmed Non-Compliance' | 'Matched'
  nodes: CorrelationNode[]
}
