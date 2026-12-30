/** SCC V4 Wave 3 — Multi-Party Contracts, Unified Lines, Effective-Dated Pricing & Document Versions Types. */

export interface V4ContractParty {
  id: string;
  partyRole: string;
  supplierLegalEntityId: string | null;
  corporateOrgId: string | null;
  isPrimary: boolean;
}

export interface V4ContractLine {
  id: string;
  lineNumber: number;
  lineType: string;
  itemCode: string;
  description: string;
  uomCode: string;
  currencyCode: string;
  contractedQuantity: string | null;
  unitPrice: string;
  status: string;
}

export interface V4ContractOverview {
  contractId: string;
  parties: V4ContractParty[];
  lines: V4ContractLine[];
}

export interface V4ResolvedLinePrice {
  pricingTermId: string;
  contractLineId: string;
  asOf: string;
  unitPrice: string;
  currencyCode: string;
  validFrom: string;
  validTo: string | null;
}

export interface V4DocumentVersion {
  id: string;
  documentId: string;
  versionNumber: number;
  storageUri: string;
  sha256Checksum: string;
  mimeType: string;
  byteSize: number;
  isCurrent: boolean;
}
