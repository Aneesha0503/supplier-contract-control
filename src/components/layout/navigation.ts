import {
  Activity,
  Briefcase,
  Building2,
  DollarSign,
  FileText,
  FolderOpen,
  GitBranch,
  GitPullRequestDraft,
  History,
  LayoutDashboard,
  Network,
  PackageCheck,
  Plug,
  Scale,
  Settings,
  Sparkles,
  Users,
  Wrench,
  type LucideIcon,
} from 'lucide-react'

export type NavGroup =
  | 'Overview'
  | 'Intelligence'
  | 'Suppliers & Commercial'
  | 'Operations'
  | 'Evidence & Assurance'
  | 'Financial & Automation'
  | 'Integrations & Admin'

export interface NavItem {
  label: string
  path: string
  icon: LucideIcon
  group: NavGroup
  shortDescription: string
  badge?: string
}

export const APP_NAVIGATION: NavItem[] = [
  // Overview
  {
    label: 'Executive Dashboard',
    path: '/',
    icon: LayoutDashboard,
    group: 'Overview',
    shortDescription: 'Executive compliance, exposure and recovery posture',
  },
  // Intelligence
  {
    label: 'Conversational AI',
    path: '/ai-assistant',
    icon: Sparkles,
    group: 'Intelligence',
    shortDescription: 'AI obligation investigator with evidence citations & case actions',
  },
  // Suppliers & Commercial
  {
    label: 'Suppliers',
    path: '/suppliers',
    icon: Building2,
    group: 'Suppliers & Commercial',
    shortDescription: 'Supplier management, 360° profiles & performance scorecards',
  },
  {
    label: 'Contracts',
    path: '/contracts',
    icon: FileText,
    group: 'Suppliers & Commercial',
    shortDescription: 'Agreements, price schedules, SLAs & version history',
  },
  {
    label: 'Contract Obligations',
    path: '/obligations-recovery?tab=obligations',
    icon: Scale,
    group: 'Suppliers & Commercial',
    shortDescription: 'Monitored contractual obligations & clause thresholds',
  },
  // Operations
  {
    label: 'Goods Assurance',
    path: '/goods-assurance',
    icon: PackageCheck,
    group: 'Operations',
    shortDescription: 'PO, GRN, quality acceptance & invoice 4-stage reconciliation',
  },
  {
    label: 'Services Assurance',
    path: '/services-assurance',
    icon: Wrench,
    group: 'Operations',
    shortDescription: 'Maintenance work orders, SLA response & rate card checks',
  },
  // Evidence & Assurance
  {
    label: 'Documents',
    path: '/documents',
    icon: FolderOpen,
    group: 'Evidence & Assurance',
    shortDescription: 'Document repository, OCR ingestion & version lineage',
  },
  {
    label: 'Evidence Correlation',
    path: '/evidence-correlation',
    icon: Network,
    group: 'Evidence & Assurance',
    shortDescription: 'Visual cross-system lineage from Contract to Case',
  },
  {
    label: 'Assurance Cases',
    path: '/assurance-cases',
    icon: Briefcase,
    group: 'Evidence & Assurance',
    shortDescription: 'Investigations, AI analysis, CAPA & verified closure',
  },
  {
    label: 'Findings & Triage',
    path: '/obligations-recovery',
    icon: GitBranch,
    group: 'Evidence & Assurance',
    shortDescription: 'Prioritised discrepancy findings & case conversion queue',
  },
  // Financial & Automation
  {
    label: 'Recovery & Settlements',
    path: '/obligations-recovery?tab=recovery',
    icon: DollarSign,
    group: 'Financial & Automation',
    shortDescription: 'Commercial recovery pipeline, credit memos & exposure',
  },
  {
    label: 'Workflows & Approvals',
    path: '/workflows',
    icon: GitPullRequestDraft,
    group: 'Financial & Automation',
    shortDescription: 'Approval inbox, Segregation of Duties & escalations',
  },
  {
    label: 'Event Monitoring',
    path: '/event-monitoring',
    icon: Activity,
    group: 'Financial & Automation',
    shortDescription: 'Live enterprise business event ingestion & processing stream',
  },
  // Integrations & Admin
  {
    label: 'Integrations & Sources',
    path: '/settings?tab=integrations',
    icon: Plug,
    group: 'Integrations & Admin',
    shortDescription: 'ERP, Email, WMS, QMS & AP connectors and sync health',
  },
  {
    label: 'Data Mapping',
    path: '/settings?tab=mapping',
    icon: Network,
    group: 'Integrations & Admin',
    shortDescription: 'Canonical field mappings & unmatched record quarantine',
  },
  {
    label: 'Users & Roles',
    path: '/settings?tab=org',
    icon: Users,
    group: 'Integrations & Admin',
    shortDescription: 'Multi-entity governance, RBAC & approval thresholds',
  },
  {
    label: 'Audit Trail',
    path: '/audit-trail',
    icon: History,
    group: 'Integrations & Admin',
    shortDescription: 'Immutable compliance, verification & approval log',
  },
  {
    label: 'Settings',
    path: '/settings',
    icon: Settings,
    group: 'Integrations & Admin',
    shortDescription: 'Platform settings, FastAPI connection & compliance tolerances',
  },
]

export const NAV_GROUPS: NavGroup[] = [
  'Overview',
  'Intelligence',
  'Suppliers & Commercial',
  'Operations',
  'Evidence & Assurance',
  'Financial & Automation',
  'Integrations & Admin',
]
