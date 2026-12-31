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
  Plug,
  Scale,
  Settings,
  Sparkles,
  Wrench,
  type LucideIcon,
} from 'lucide-react'

export type NavGroup =
  | 'Overview & AI'
  | 'Supplier & Contract Intelligence'
  | 'Assurance Engines'
  | 'Cases & Recovery'
  | 'Integrations & Governance'

export interface NavItem {
  label: string
  path: string
  icon: LucideIcon
  group: NavGroup
  shortDescription: string
  badge?: string
}

export const APP_NAVIGATION: NavItem[] = [
  // Overview & AI
  {
    label: 'Executive Dashboard',
    path: '/',
    icon: LayoutDashboard,
    group: 'Overview & AI',
    shortDescription: 'Executive compliance, exposure and recovery posture',
  },
  {
    label: 'V4 7-Capability Hub',
    path: '/v4-command-center',
    icon: Activity,
    group: 'Overview & AI',
    shortDescription: 'End-to-end V4 flow across all 7 core product capabilities & 21 canonical schemas',
    badge: 'V4',
  },
  {
    label: 'Conversational AI',
    path: '/ai-assistant',
    icon: Sparkles,
    group: 'Overview & AI',
    shortDescription: 'Planned agentic investigator workspace (not yet connected)',
  },
  // Supplier & Contract Intelligence
  {
    label: 'Supplier Intelligence',
    path: '/suppliers',
    icon: Building2,
    group: 'Supplier & Contract Intelligence',
    shortDescription: 'Integrated supplier registry, discovered records, identity queue & provenance',
  },
  {
    label: 'Contract Intelligence',
    path: '/contracts',
    icon: FileText,
    group: 'Supplier & Contract Intelligence',
    shortDescription: 'Contract registry, master mappings, obligations & planned version history',
  },
  {
    label: 'Document Repository',
    path: '/documents',
    icon: FolderOpen,
    group: 'Supplier & Contract Intelligence',
    shortDescription: 'Controlled document metadata registry & planned extraction queue',
  },
  // Assurance Engines
  {
    label: 'Goods Assurance',
    path: '/goods-assurance',
    icon: PackageCheck,
    group: 'Assurance Engines',
    shortDescription: 'PO, GRN, quality acceptance & invoice deterministic evaluation',
  },
  {
    label: 'Services Assurance',
    path: '/services-assurance',
    icon: Wrench,
    group: 'Assurance Engines',
    shortDescription: 'Maintenance work orders, SLA response & rate card evaluation',
  },
  {
    label: 'Evidence Correlation',
    path: '/evidence-correlation',
    icon: Network,
    group: 'Assurance Engines',
    shortDescription: 'Live cross-system correlation links & financial evaluations',
  },
  // Cases & Recovery
  {
    label: 'Findings & Recovery',
    path: '/obligations-recovery',
    icon: Scale,
    group: 'Cases & Recovery',
    shortDescription: 'Monitored contractual obligations, findings & recovery posture',
  },
  {
    label: 'Assurance Cases',
    path: '/assurance-cases',
    icon: Briefcase,
    group: 'Cases & Recovery',
    shortDescription: 'Investigations, evidence verification, settlement & verified closure',
  },
  {
    label: 'Workflows & Approvals',
    path: '/workflows',
    icon: GitPullRequestDraft,
    group: 'Cases & Recovery',
    shortDescription: 'Approval inbox, Segregation of Duties & escalations',
  },
  // Integrations & Governance
  {
    label: 'Integrations',
    path: '/integrations',
    icon: Plug,
    group: 'Integrations & Governance',
    shortDescription: 'Enterprise sources, unified mappings, events, checkpoints & quarantine',
  },
  {
    label: 'Event Monitoring',
    path: '/event-monitoring',
    icon: Activity,
    group: 'Integrations & Governance',
    shortDescription: 'Live enterprise business event ingestion & worker queue stream',
  },
  {
    label: 'Audit Trail',
    path: '/audit-trail',
    icon: History,
    group: 'Integrations & Governance',
    shortDescription: 'Immutable compliance, verification & approval log',
  },
  {
    label: 'Settings',
    path: '/settings',
    icon: Settings,
    group: 'Integrations & Governance',
    shortDescription: 'Platform connection, FastAPI auth, organization governance & rules catalog',
  },
]

export const NAV_GROUPS: NavGroup[] = [
  'Overview & AI',
  'Supplier & Contract Intelligence',
  'Assurance Engines',
  'Cases & Recovery',
  'Integrations & Governance',
]
