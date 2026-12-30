/** SCC V4 Wave 2 — 3-Tier Supplier Identity, Site Approvals & Merge Queue Types. */

export interface V4SupplierGroup {
  id: string;
  groupCode: string;
  name: string;
  headquartersCountryCode: string;
  status: string;
}

export interface V4SupplierLegalEntity {
  id: string;
  supplierGroupId: string;
  legacySupplierId: string | null;
  entityCode: string;
  legalName: string;
  countryCode: string;
  jurisdictionalTaxId: string | null;
  dunsNumber: string | null;
  status: string;
}

export interface V4SupplierSite {
  id: string;
  supplierLegalEntityId: string;
  siteCode: string;
  name: string;
  siteType: string;
  countryCode: string;
  city: string | null;
  timezone: string;
  status: string;
}

export interface V4SupplierSiteApproval {
  id: string;
  supplierSiteId: string;
  plantId: string | null;
  approvalScope: string;
  certificateType: string;
  certificateNumber: string | null;
  validFrom: string;
  validTo: string | null;
  status: string;
}

export interface V4SupplierHierarchyBundle {
  groups: V4SupplierGroup[];
  legalEntities: V4SupplierLegalEntity[];
  sites: V4SupplierSite[];
  siteApprovals: V4SupplierSiteApproval[];
}
