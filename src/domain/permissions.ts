export type UserRole =
  | 'VP_PROCUREMENT'
  | 'PROCUREMENT_LEAD'
  | 'COMPLIANCE_AUDITOR'
  | 'FINANCE_CONTROLLER'
  | 'ORG_ADMIN'
  | 'PLATFORM_ADMIN'

export type PermissionAction =
  | 'supplier:create'
  | 'supplier:update'
  | 'supplier:configure_monitoring'
  | 'supplier:review_identity_candidates'
  | 'supplier:verify_mapping'
  | 'supplier:manage_integration_exceptions'
  | 'contract:create'
  | 'obligation:verify_activate'
  | 'investigation:run_on_demand'
  | 'case:create'
  | 'case:reassign'
  | 'case:verify_evidence'
  | 'case:run_ai_investigation'
  | 'case:verified_closure'
  | 'workflow:approve_recovery'
  | 'workflow:delegate'
  | 'recovery:record_settlement'
  | 'rules:edit'
  | 'integrations:configure'
  | 'integrations:sync'
  | 'mapping:edit'
  | 'mapping:resolve_quarantine'
  | 'org:manage'
  | 'platform:manage'
  | 'service:manage_sla_waiver'

export interface ActiveUserProfile {
  id: string
  name: string
  initials: string
  title: string
  email: string
  role: UserRole
  roleLabel: string
  organizationId: string
}

export const DEMO_USER_PROFILES: ActiveUserProfile[] = [
  {
    id: 'usr-vp',
    name: 'Catherine Alvarez',
    initials: 'CA',
    title: 'VP Global Procurement',
    email: 'c.alvarez@apex-manufacturing.com',
    role: 'VP_PROCUREMENT',
    roleLabel: 'VP Procurement',
    organizationId: 'org-apex',
  },
  {
    id: 'usr-lead',
    name: 'David Chen',
    initials: 'DC',
    title: 'North America Contract Lead',
    email: 'd.chen@apex-manufacturing.com',
    role: 'PROCUREMENT_LEAD',
    roleLabel: 'Procurement Lead',
    organizationId: 'org-apex',
  },
  {
    id: 'usr-aud',
    name: 'Marcus Klein',
    initials: 'MK',
    title: 'Internal Compliance Auditor',
    email: 'm.klein@apex-manufacturing.com',
    role: 'COMPLIANCE_AUDITOR',
    roleLabel: 'Compliance Auditor',
    organizationId: 'org-apex',
  },
  {
    id: 'usr-fin',
    name: 'Richard Sterling',
    initials: 'RS',
    title: 'Corporate Finance Controller',
    email: 'r.sterling@apex-manufacturing.com',
    role: 'FINANCE_CONTROLLER',
    roleLabel: 'Finance Controller',
    organizationId: 'org-apex',
  },
  {
    id: 'usr-orgadmin',
    name: 'Sophia Lindholm',
    initials: 'SL',
    title: 'Enterprise Operations & Org Admin',
    email: 's.lindholm@apex-manufacturing.com',
    role: 'ORG_ADMIN',
    roleLabel: 'Organization Admin',
    organizationId: 'org-apex',
  },
  {
    id: 'usr-platadmin',
    name: 'Rajesh Verma',
    initials: 'RV',
    title: 'Global Platform & Integration Admin',
    email: 'r.verma@apex-manufacturing.com',
    role: 'PLATFORM_ADMIN',
    roleLabel: 'Platform Admin',
    organizationId: 'org-apex',
  },
]

export const ROLE_PERMISSIONS: Record<UserRole, PermissionAction[]> = {
  VP_PROCUREMENT: [
    'supplier:create',
    'supplier:update',
    'supplier:configure_monitoring',
    'supplier:review_identity_candidates',
    'supplier:verify_mapping',
    'supplier:manage_integration_exceptions',
    'contract:create',
    'obligation:verify_activate',
    'investigation:run_on_demand',
    'case:create',
    'case:reassign',
    'case:verify_evidence',
    'case:run_ai_investigation',
    'case:verified_closure',
    'workflow:approve_recovery',
    'workflow:delegate',
    'recovery:record_settlement',
    'rules:edit',
    'integrations:sync',
    'service:manage_sla_waiver',
  ],
  PROCUREMENT_LEAD: [
    'supplier:create',
    'supplier:update',
    'supplier:configure_monitoring',
    'supplier:review_identity_candidates',
    'supplier:manage_integration_exceptions',
    'contract:create',
    'obligation:verify_activate',
    'investigation:run_on_demand',
    'case:create',
    'case:reassign',
    'case:verify_evidence',
    'case:run_ai_investigation',
    'rules:edit',
    'mapping:resolve_quarantine',
  ],
  COMPLIANCE_AUDITOR: [
    'supplier:review_identity_candidates',
    'supplier:verify_mapping',
    'investigation:run_on_demand',
    'case:verify_evidence',
    'case:run_ai_investigation',
  ],
  FINANCE_CONTROLLER: [
    'investigation:run_on_demand',
    'case:verify_evidence',
    'case:verified_closure',
    'workflow:approve_recovery',
    'workflow:delegate',
    'recovery:record_settlement',
  ],
  ORG_ADMIN: [
    'supplier:create',
    'supplier:update',
    'supplier:configure_monitoring',
    'supplier:review_identity_candidates',
    'supplier:verify_mapping',
    'supplier:manage_integration_exceptions',
    'contract:create',
    'integrations:configure',
    'integrations:sync',
    'mapping:edit',
    'mapping:resolve_quarantine',
    'rules:edit',
    'org:manage',
    'workflow:delegate',
  ],
  PLATFORM_ADMIN: [
    'supplier:create',
    'supplier:update',
    'supplier:configure_monitoring',
    'supplier:review_identity_candidates',
    'supplier:verify_mapping',
    'supplier:manage_integration_exceptions',
    'contract:create',
    'obligation:verify_activate',
    'investigation:run_on_demand',
    'case:create',
    'case:reassign',
    'case:verify_evidence',
    'case:run_ai_investigation',
    'case:verified_closure',
    'workflow:approve_recovery',
    'workflow:delegate',
    'recovery:record_settlement',
    'rules:edit',
    'integrations:configure',
    'integrations:sync',
    'mapping:edit',
    'mapping:resolve_quarantine',
    'org:manage',
    'platform:manage',
    'service:manage_sla_waiver',
  ],
}

/**
 * Integration-first fallback restriction: manual supplier and contract creation
 * are visible only to Organization Admin and authorized Procurement Lead users.
 */
export function canUseManualMasterFallback(
  role: UserRole,
  canFn: (action: PermissionAction) => boolean,
  entity: 'supplier' | 'contract'
): boolean {
  const requiredAction: PermissionAction =
    entity === 'supplier' ? 'supplier:create' : 'contract:create'
  return (role === 'ORG_ADMIN' || role === 'PROCUREMENT_LEAD') && canFn(requiredAction)
}

export function hasPermission(role: UserRole, action: PermissionAction): boolean {
  return ROLE_PERMISSIONS[role].includes(action)
}

export function getRequiredRolesLabel(action: PermissionAction): string {
  const roles = (Object.entries(ROLE_PERMISSIONS) as Array<[UserRole, PermissionAction[]]>)
    .filter(([, perms]) => perms.includes(action))
    .map(([r]) => r.replace(/_/g, ' '))
  return roles.join(', ')
}
