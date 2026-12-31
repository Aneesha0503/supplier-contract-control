import {
  Activity,
  Briefcase,
  Building2,
  FileText,
  FolderOpen,
  GitPullRequestDraft,
  History,
  LayoutDashboard,
  Network,
  PackageCheck,
  Scale,
  Settings,
  Sparkles,
  Wrench,
  type LucideIcon,
} from 'lucide-react'

export type NavGroup =
  | 'Executive Command Centre'
  | 'Data Ingestion & Obligations'
  | 'Compliance Assurance'
  | 'Investigation & Recovery'
  | 'Monitoring & Governance'

export interface NavItem {
  label: string
  path: string
  icon: LucideIcon
  group: NavGroup
  shortDescription: string
  badge?: string
}

export const APP_NAVIGATION: NavItem[] = [
  // Executive Command Centre
  {
    label: 'Executive Dashboard',
    path: '/',
    icon: LayoutDashboard,
    group: 'Executive Command Centre',
    shortDescription: 'Management reporting: compliance posture, financial exposure & recovery',
  },
  // Data Ingestion & Obligations
  {
    label: 'Documents & Extraction',
    path: '/documents',
    icon: FolderOpen,
    group: 'Data Ingestion & Obligations',
    shortDescription: 'Discovered contracts, amendments & AI-assisted obligation extraction review',
  },
  {
    label: 'Obligation Intelligence',
    path: '/contracts',
    icon: FileText,
    group: 'Data Ingestion & Obligations',
    shortDescription: 'Monitored contracts, effective amendments, clauses & contractual obligations',
  },
  {
    label: 'Monitored Suppliers',
    path: '/suppliers',
    icon: Building2,
    group: 'Data Ingestion & Obligations',
    shortDescription: 'Automatically discovered supplier profiles, provenance & qualification status',
  },
  // Compliance Assurance
  {
    label: 'Goods Compliance',
    path: '/goods-assurance',
    icon: PackageCheck,
    group: 'Compliance Assurance',
    shortDescription: 'Scenario 1: Warranty replacements, quality rejections, PO/GRN & invoice checks',
  },
  {
    label: 'Services Compliance',
    path: '/services-assurance',
    icon: Wrench,
    group: 'Compliance Assurance',
    shortDescription: 'Scenario 2: Preventive maintenance, work order completion & rate-card checks',
  },
  {
    label: 'Evidence Correlation',
    path: '/evidence-correlation',
    icon: Network,
    group: 'Compliance Assurance',
    shortDescription: 'Automated obligation-to-evidence matching across ERP, QMS, CMMS & invoices',
  },
  // Investigation & Recovery
  {
    label: 'Assurance Cases',
    path: '/assurance-cases',
    icon: Briefcase,
    group: 'Investigation & Recovery',
    shortDescription: 'Evidence-backed exception investigations, supplier clarifications & closure',
  },
  {
    label: 'Credits & Recovery',
    path: '/obligations-recovery',
    icon: Scale,
    group: 'Investigation & Recovery',
    shortDescription: 'Scenario 4: Unreceived supplier credits, rebates & recovery tracking',
  },
  {
    label: 'Human Approvals',
    path: '/workflows',
    icon: GitPullRequestDraft,
    group: 'Investigation & Recovery',
    shortDescription: 'Human-in-the-loop approval inbox & Segregation of Duties governance',
  },
  {
    label: 'AI Investigator',
    path: '/ai-assistant',
    icon: Sparkles,
    group: 'Investigation & Recovery',
    shortDescription: 'Guided evidence explanation & discrepancy Q&A (Demo Simulation)',
  },
  // Monitoring & Governance
  {
    label: 'Continuous Monitoring',
    path: '/event-monitoring',
    icon: Activity,
    group: 'Monitoring & Governance',
    shortDescription: 'Live business events, emerging compliance risks & exception alerts',
  },
  {
    label: 'Compliance Audit Log',
    path: '/audit-trail',
    icon: History,
    group: 'Monitoring & Governance',
    shortDescription: 'Immutable audit ledger of automated checks & human approvals',
  },
  {
    label: 'Governance & Rules',
    path: '/settings',
    icon: Settings,
    group: 'Monitoring & Governance',
    shortDescription: 'Compliance rule thresholds, tenant isolation & platform configuration',
  },
]

export const NAV_GROUPS: NavGroup[] = [
  'Executive Command Centre',
  'Data Ingestion & Obligations',
  'Compliance Assurance',
  'Investigation & Recovery',
  'Monitoring & Governance',
]
