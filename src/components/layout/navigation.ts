import {
  LayoutDashboard,
  Building2,
  FileText,
  PackageCheck,
  Wrench,
  Scale,
  Briefcase,
  FolderOpen,
  GitPullRequestDraft,
  History,
  Settings,
  type LucideIcon,
} from 'lucide-react'

export interface NavItem {
  label: string
  path: string
  icon: LucideIcon
  group: 'Core Assurance' | 'Verification Modules' | 'Governance & Control'
  shortDescription: string
}

export const APP_NAVIGATION: NavItem[] = [
  {
    label: 'Overview Dashboard',
    path: '/',
    icon: LayoutDashboard,
    group: 'Core Assurance',
    shortDescription: 'Executive compliance, exposure and recovery posture',
  },
  {
    label: 'Suppliers',
    path: '/suppliers',
    icon: Building2,
    group: 'Core Assurance',
    shortDescription: 'Manufacturing supplier master, risk & performance',
  },
  {
    label: 'Contracts',
    path: '/contracts',
    icon: FileText,
    group: 'Core Assurance',
    shortDescription: 'Active agreements, obligations, price schedules & SLAs',
  },
  {
    label: 'Goods Assurance',
    path: '/goods-assurance',
    icon: PackageCheck,
    group: 'Verification Modules',
    shortDescription: '3-way PO, GRN, quality acceptance & invoice matching',
  },
  {
    label: 'Services Assurance',
    path: '/services-assurance',
    icon: Wrench,
    group: 'Verification Modules',
    shortDescription: 'Maintenance work orders, SLA response & rate cards',
  },
  {
    label: 'Obligations & Recovery',
    path: '/obligations-recovery',
    icon: Scale,
    group: 'Verification Modules',
    shortDescription: 'Contractual obligations tracker & recovery pipeline',
  },
  {
    label: 'Supplier Assurance Cases',
    path: '/assurance-cases',
    icon: Briefcase,
    group: 'Verification Modules',
    shortDescription: 'Evidence-backed discrepancy & recovery case management',
  },
  {
    label: 'Document Repository',
    path: '/documents',
    icon: FolderOpen,
    group: 'Governance & Control',
    shortDescription: 'Contracts, certificates, GRNs, invoices & evidence packs',
  },
  {
    label: 'Workflows & Approvals',
    path: '/workflows',
    icon: GitPullRequestDraft,
    group: 'Governance & Control',
    shortDescription: 'Controlled claim issuance & settlement sign-off queues',
  },
  {
    label: 'Audit Trail',
    path: '/audit-trail',
    icon: History,
    group: 'Governance & Control',
    shortDescription: 'Immutable compliance, verification & approval log',
  },
  {
    label: 'Settings',
    path: '/settings',
    icon: Settings,
    group: 'Governance & Control',
    shortDescription: 'FastAPI connection, tolerances & escalation thresholds',
  },
]

export const NAV_GROUPS: Array<NavItem['group']> = [
  'Core Assurance',
  'Verification Modules',
  'Governance & Control',
]
