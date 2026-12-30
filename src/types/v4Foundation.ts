/** SCC V4 Wave 1 — Platform, Organisation Hierarchy, Reference Data & Configuration Types. */

export interface V4RefCountry {
  code: string;
  alpha3Code: string;
  name: string;
  regionCode: string;
}

export interface V4RefCurrency {
  code: string;
  name: string;
  minorUnit: number;
  symbol: string;
}

export interface V4RefUnitOfMeasure {
  code: string;
  name: string;
  category: string;
}

export interface V4RefIncoterm {
  code: string;
  name: string;
  versionYear: number;
}

export interface V4RefLanguage {
  code: string;
  name: string;
}

export interface V4ReferenceDataBundle {
  countries: V4RefCountry[];
  currencies: V4RefCurrency[];
  unitsOfMeasure: V4RefUnitOfMeasure[];
  incoterms: V4RefIncoterm[];
  languages: V4RefLanguage[];
}

export interface V4TenantSummary {
  id: string;
  tenantKey: string;
  name: string;
  status: string;
  residencyRegion: string;
  deploymentTier: string;
}

export interface V4CorporateOrganisation {
  id: string;
  orgCode: string;
  name: string;
  countryCode: string;
  defaultCurrencyCode: string;
  status: string;
}

export interface V4BusinessUnit {
  id: string;
  corporateOrgId: string;
  unitCode: string;
  name: string;
  costCenter: string | null;
  status: string;
}

export interface V4SiteCalendar {
  id: string;
  plantId: string | null;
  calendarCode: string;
  name: string;
  timezone: string;
  workDays: string[];
  isDefault: boolean;
}

export interface V4OrgHierarchyBundle {
  tenant: V4TenantSummary | null;
  corporateOrganisations: V4CorporateOrganisation[];
  businessUnits: V4BusinessUnit[];
  siteCalendars: V4SiteCalendar[];
}

export interface V4ToleranceProfile {
  id: string;
  profileCode: string;
  name: string;
  domainScope: string;
  priceVariancePct: string;
  qtyVariancePct: string;
  amountThreshold: string;
  currencyCode: string;
  effectiveFrom: string;
  effectiveTo: string | null;
  isActive: boolean;
}

export interface V4ApprovalMatrix {
  id: string;
  matrixCode: string;
  name: string;
  domainScope: string;
  minAmount: string;
  maxAmount: string | null;
  currencyCode: string;
  requiredRoleKey: string;
  requireSod: boolean;
  slaHours: number;
  isActive: boolean;
}
