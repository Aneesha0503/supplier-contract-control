import * as React from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  LogOut,
  Menu,
  Play,
  Search,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react'
import { APP_NAVIGATION, NAV_GROUPS } from './navigation'
import { cn } from '@/lib/utils'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { supplierService } from '@/services/supplierService'
import { Button } from '@/components/ui/button'
import { OnDemandInvestigationDialog } from '@/features/assurance-cases/components/OnDemandInvestigationDialog'
import { DemoDocumentUploadDialog } from '@/components/shared/DemoDocumentUploadDialog'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'

interface AppShellContextValue {
  selectedPlant: string
  setSelectedPlant: (plant: string) => void
  openOnDemandInvestigation: (opts?: { supplierId?: string; contractId?: string }) => void
}

const AppShellContext = React.createContext<AppShellContextValue>({
  selectedPlant: 'ALL',
  setSelectedPlant: () => {},
  openOnDemandInvestigation: () => {},
})

export function usePlantScope() {
  return React.useContext(AppShellContext)
}

function getRouteMeta(pathname: string, search: string): { section: string; detailLabel?: string } {
  if (pathname.startsWith('/suppliers/')) {
    return { section: 'Supplier Intelligence', detailLabel: 'Supplier Provenance & Governance' }
  }
  if (pathname.startsWith('/contracts/')) {
    return { section: 'Contract Intelligence', detailLabel: 'Contract Control Record' }
  }
  if (pathname.startsWith('/assurance-cases/')) {
    return { section: 'Assurance Cases', detailLabel: 'Case Investigation Workbench' }
  }
  if (pathname === '/integrations') {
    return { section: 'Integrations Hub' }
  }
  if (pathname === '/ai-assistant') {
    return { section: 'Overview & AI', detailLabel: 'Conversational AI' }
  }
  if (pathname === '/event-monitoring') {
    return { section: 'Integrations & Governance', detailLabel: 'Event Monitoring' }
  }
  if (pathname === '/evidence-correlation') {
    return { section: 'Assurance Engines', detailLabel: 'Evidence Correlation' }
  }
  const fullTarget = `${pathname}${search}`
  const exactQueryMatch = APP_NAVIGATION.find((item) => item.path === fullTarget)
  if (exactQueryMatch) {
    return { section: exactQueryMatch.group, detailLabel: exactQueryMatch.label }
  }
  const match = APP_NAVIGATION.find((item) =>
    item.path === '/' ? pathname === '/' : !item.path.includes('?') && pathname.startsWith(item.path)
  )
  return { section: match?.label ?? 'Executive Dashboard' }
}

function isNavItemActive(itemPath: string, pathname: string, search: string): boolean {
  if (itemPath === '/') return pathname === '/'
  const [basePath, queryPart] = itemPath.split('?')
  if (queryPart) {
    return pathname === basePath && search === `?${queryPart}`
  }
  if (pathname === basePath && search.includes('tab=')) {
    return false
  }
  return pathname === basePath || pathname.startsWith(`${basePath}/`)
}

export function AppShell() {
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout } = useAuthRole()
  const [sidebarCollapsed, setSidebarCollapsed] = React.useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false)
  const [selectedPlant, setSelectedPlant] = React.useState<string>('ALL')
  const [availablePlants, setAvailablePlants] = React.useState<string[]>([])
  const [quickSearch, setQuickSearch] = React.useState('')
  const [onDemandOpen, setOnDemandOpen] = React.useState(false)
  const [uploadDialogOpen, setUploadDialogOpen] = React.useState(false)
  const [onDemandPreset, setOnDemandPreset] = React.useState<{
    supplierId?: string
    contractId?: string
  }>({})

  React.useEffect(() => {
    const controller = new AbortController()
    supplierService
      .list({}, controller.signal)
      .then((res) => {
        const plantSet = new Set<string>()
        res.data.forEach((s) => s.plantsServed.forEach((p) => plantSet.add(p)))
        setAvailablePlants(Array.from(plantSet).sort())
      })
      .catch(() => {
        setAvailablePlants([])
      })
    return () => controller.abort()
  }, [])

  const openOnDemandInvestigation = React.useCallback(
    (opts?: { supplierId?: string; contractId?: string }) => {
      setOnDemandPreset(opts ?? {})
      setOnDemandOpen(true)
    },
    []
  )

  const routeMeta = getRouteMeta(location.pathname, location.search)

  React.useEffect(() => {
    setMobileMenuOpen(false)
  }, [location.pathname])

  const handleQuickSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    const trimmed = quickSearch.trim()
    if (!trimmed) return
    const upper = trimmed.toUpperCase()
    if (upper.startsWith('MSA') || upper.startsWith('SLA') || upper.startsWith('BPA') || upper.startsWith('TOL') || upper.startsWith('LOG')) {
      navigate(`/contracts?q=${encodeURIComponent(trimmed)}`)
    } else if (upper.startsWith('SUP')) {
      navigate(`/suppliers?q=${encodeURIComponent(trimmed)}`)
    } else if (upper.startsWith('SAC')) {
      navigate(`/assurance-cases`)
    } else {
      navigate(`/suppliers?q=${encodeURIComponent(trimmed)}`)
    }
    setQuickSearch('')
  }

  const renderNavLinks = (collapsed: boolean) => (
    <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5" aria-label="Primary navigation">
      {NAV_GROUPS.map((group) => {
        const items = APP_NAVIGATION.filter((item) => item.group === group)
        return (
          <div key={group}>
            {!collapsed && (
              <div className="px-2.5 pb-1.5 text-[10px] font-semibold uppercase tracking-[0.08em] text-slate-400">
                {group}
              </div>
            )}
            <ul className="space-y-0.5">
              {items.map((item) => {
                const Icon = item.icon
                const active = isNavItemActive(item.path, location.pathname, location.search)
                return (
                  <li key={item.path}>
                    <NavLink
                      to={item.path}
                      title={collapsed ? item.label : undefined}
                      className={cn(
                        'group flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px] font-medium transition-colors',
                        collapsed && 'justify-center px-2',
                        active
                          ? 'bg-blue-700 text-white shadow-xs'
                          : 'text-slate-300 hover:bg-slate-800/80 hover:text-white'
                      )}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      {!collapsed && <span className="truncate">{item.label}</span>}
                    </NavLink>
                  </li>
                )
              })}
            </ul>
          </div>
        )
      })}
    </nav>
  )

  return (
    <AppShellContext.Provider
      value={{ selectedPlant, setSelectedPlant, openOnDemandInvestigation }}
    >
      <div className="flex min-h-screen bg-slate-50 text-slate-900">
        {/* Desktop Sidebar */}
        <aside
          className={cn(
            'hidden lg:flex lg:flex-col lg:fixed lg:inset-y-0 lg:z-30 bg-[#0F172A] border-r border-slate-800 transition-[width] duration-200',
            sidebarCollapsed ? 'lg:w-[70px]' : 'lg:w-[256px]'
          )}
        >
          {/* Brand Header */}
          <div className="flex h-[60px] items-center justify-between border-b border-slate-800 px-3.5">
            <button
              type="button"
              onClick={() => navigate('/')}
              className="flex items-center gap-2.5 text-left min-w-0 cursor-pointer"
            >
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-blue-600 text-white">
                <ShieldCheck className="h-4.5 w-4.5" />
              </div>
              {!sidebarCollapsed && (
                <div
                  className="min-w-0"
                  title="SCC — Supplier Contract Control: Agentic Platform for Supplier Contract Compliance & Assurance"
                >
                  <div className="truncate text-[13px] font-semibold tracking-tight text-white">
                    Supplier Contract Control
                  </div>
                  <div className="truncate text-[10px] font-medium text-slate-400">
                    Agentic Compliance & Assurance
                  </div>
                </div>
              )}
            </button>
          </div>

          {renderNavLinks(sidebarCollapsed)}

          {/* Sidebar Footer */}
          <div className="border-t border-slate-800 p-3">
            <button
              type="button"
              onClick={() => setSidebarCollapsed((c) => !c)}
              className={cn(
                'flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs font-medium text-slate-400 hover:bg-slate-800 hover:text-slate-200 cursor-pointer',
                sidebarCollapsed && 'justify-center px-0'
              )}
              aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {sidebarCollapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <>
                  <ChevronLeft className="h-4 w-4" />
                  <span>Collapse Sidebar</span>
                </>
              )}
            </button>
          </div>
        </aside>

        {/* Mobile / Tablet Slide-over Navigation */}
        {mobileMenuOpen && (
          <div className="fixed inset-0 z-50 lg:hidden">
            <div
              className="fixed inset-0 bg-slate-950/60"
              onClick={() => setMobileMenuOpen(false)}
              aria-hidden="true"
            />
            <aside className="fixed inset-y-0 left-0 flex w-[272px] flex-col bg-[#0F172A] shadow-2xl">
              <div className="flex h-[60px] items-center justify-between border-b border-slate-800 px-4">
                <div className="flex items-center gap-2.5">
                  <div className="flex h-8 w-8 items-center justify-center rounded-md bg-blue-600 text-white">
                    <ShieldCheck className="h-4.5 w-4.5" />
                  </div>
                  <div>
                    <div className="text-[13px] font-semibold text-white">
                      Supplier Contract Control
                    </div>
                    <div className="text-[10px] text-slate-400">Agentic Compliance & Assurance</div>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setMobileMenuOpen(false)}
                  className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white cursor-pointer"
                  aria-label="Close navigation menu"
                >
                  <X className="h-4.5 w-4.5" />
                </button>
              </div>
              {renderNavLinks(false)}
            </aside>
          </div>
        )}

        {/* Main Content Column */}
        <div
          className={cn(
            'flex flex-1 flex-col min-w-0 transition-[padding] duration-200',
            sidebarCollapsed ? 'lg:pl-[70px]' : 'lg:pl-[256px]'
          )}
        >
          {/* Top Header */}
          <header className="sticky top-0 z-20 flex h-[60px] items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 lg:px-6">
            <div className="flex items-center gap-3 min-w-0">
              <button
                type="button"
                onClick={() => setMobileMenuOpen(true)}
                className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-slate-200 text-slate-600 hover:bg-slate-50 lg:hidden cursor-pointer"
                aria-label="Open navigation menu"
              >
                <Menu className="h-4.5 w-4.5" />
              </button>

              <div className="flex items-center gap-2 text-sm min-w-0">
                <span className="hidden sm:inline text-slate-400 font-medium">SCC</span>
                <span className="hidden sm:inline text-slate-300">/</span>
                <span className="font-semibold text-slate-900 truncate">{routeMeta.section}</span>
                {routeMeta.detailLabel && (
                  <>
                    <span className="text-slate-300">/</span>
                    <span className="text-slate-500 truncate">{routeMeta.detailLabel}</span>
                  </>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              {/* Global Quick Search */}
              <form onSubmit={handleQuickSearchSubmit} className="relative hidden xl:block w-40 2xl:w-52">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="search"
                  value={quickSearch}
                  onChange={(e) => setQuickSearch(e.target.value)}
                  placeholder="Jump to supplier or contract..."
                  className="h-8.5 w-full rounded-md border border-slate-200 bg-slate-50 pl-8 pr-3 text-xs text-slate-800 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-600/20"
                />
              </form>

              {/* Plant Scope Selector */}
              <div className="hidden sm:block w-36 xl:w-40">
                <Select value={selectedPlant} onValueChange={setSelectedPlant}>
                  <SelectTrigger className="h-8.5 text-xs border-slate-200 bg-slate-50">
                    <SelectValue placeholder="All Manufacturing Plants" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="ALL">All Manufacturing Plants</SelectItem>
                    {availablePlants.map((plant) => (
                      <SelectItem key={plant} value={plant}>
                        {plant}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>

              {/* Independent External Source Simulators (Browser-Local Standalone Apps) */}
              <div className="hidden lg:block w-[166px] shrink-0">
                <Select
                  value=""
                  onValueChange={(targetRoute) => {
                    if (targetRoute) navigate(targetRoute)
                  }}
                >
                  <SelectTrigger
                    className="h-8.5 text-xs border-slate-200 bg-slate-50 text-slate-700"
                    title="Launch browser-only external source system simulators (localStorage)"
                  >
                    <span className="inline-flex items-center gap-1.5 truncate">
                      <ExternalLink className="h-3 w-3 shrink-0 text-amber-600" />
                      <span className="truncate font-medium">Simulators (Local)</span>
                    </span>
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="/erp-simulator">ApexERP — Browser Simulator</SelectItem>
                    <SelectItem value="/email-simulator">ApexMail — Browser Simulator</SelectItem>
                    <SelectItem value="/qms-simulator">ApexQMS — Browser Simulator</SelectItem>
                    <SelectItem value="/document-simulator">ApexDMS — Browser Simulator</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              {/* UI-Side Document Upload Launcher (Demo & Ingestion Entry) */}
              <Button
                size="sm"
                onClick={() => setUploadDialogOpen(true)}
                className="inline-flex shrink-0 whitespace-nowrap h-8.5 bg-blue-600 text-white hover:bg-blue-700"
              >
                <Upload className="h-3.5 w-3.5 shrink-0" />
                Upload Document
              </Button>

              {/* Entry Point B Launcher */}
              <Button
                size="sm"
                variant="outline"
                onClick={() => openOnDemandInvestigation()}
                className="hidden md:inline-flex shrink-0 whitespace-nowrap h-8.5 border-blue-200 bg-blue-50/70 text-blue-800 hover:bg-blue-100"
              >
                <Play className="h-3.5 w-3.5 shrink-0" />
                On-Demand Check
              </Button>

              {/* Authenticated Live User & Sign Out */}
              <div className="flex items-center gap-1.5 shrink-0">
                <div
                  className="hidden sm:flex items-center gap-2 rounded-md border border-slate-200 bg-white px-2 h-8.5"
                  title={`${user.name} (${user.roleLabel}) — ${user.email}`}
                >
                  <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-slate-900 text-[10px] font-semibold text-white">
                    {user.initials}
                  </span>
                  <div className="leading-tight">
                    <div className="text-xs font-medium text-slate-800 max-w-[110px] truncate">
                      {user.name}
                    </div>
                    <div className="text-[10px] text-slate-500 max-w-[110px] truncate">
                      {user.roleLabel}
                    </div>
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    void logout()
                  }}
                  title="Sign out"
                  className="h-8.5 px-2.5 shrink-0 whitespace-nowrap text-slate-600 hover:text-slate-900"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  <span className="hidden xl:inline">Sign Out</span>
                </Button>
              </div>
            </div>
          </header>

          {/* Main Workspace Canvas */}
          <main className="flex-1 px-4 py-5 sm:px-6 lg:px-8">
            <div className="mx-auto max-w-[1520px]">
              <Outlet />
            </div>
          </main>
        </div>

        <OnDemandInvestigationDialog
          open={onDemandOpen}
          onOpenChange={setOnDemandOpen}
          initialSupplierId={onDemandPreset.supplierId}
          initialContractId={onDemandPreset.contractId}
        />
        <DemoDocumentUploadDialog
          open={uploadDialogOpen}
          onOpenChange={setUploadDialogOpen}
        />
      </div>
    </AppShellContext.Provider>
  )
}
