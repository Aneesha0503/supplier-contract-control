import { Building2, Factory, ShieldCheck, Users } from 'lucide-react'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { StatusBadge } from '@/components/shared/StatusBadge'
import { EmptyState, ErrorState, LoadingState, PermissionNotice } from '@/components/shared/AsyncStates'
import { useAuthRole } from '@/components/shared/AuthRoleProvider'
import { ROLE_PERMISSIONS, type UserRole } from '@/domain/permissions'
import { useAsyncData } from '@/hooks/useAsyncData'
import { enterpriseService } from '@/services/enterpriseService'

const ENTERPRISE_ROLES: Array<{ role: UserRole; label: string }> = [
  { role: 'PLATFORM_ADMIN', label: 'Platform Administrator' },
  { role: 'ORG_ADMIN', label: 'Organization Admin' },
  { role: 'VP_PROCUREMENT', label: 'VP Procurement' },
  { role: 'PROCUREMENT_LEAD', label: 'Procurement Lead' },
  { role: 'COMPLIANCE_AUDITOR', label: 'Compliance Auditor' },
  { role: 'FINANCE_CONTROLLER', label: 'Finance Controller' },
]

export function OrganizationGovernanceTab() {
  const { user, can, requiredRolesFor } = useAuthRole()

  const { data, isLoading, error, refetch } = useAsyncData(
    (signal) => enterpriseService.getGovernanceDirectory(signal).then((res) => res.data),
    []
  )

  if (isLoading && !data) return <LoadingState variant="detail" />
  if (error || !data) {
    return <ErrorState error={error ?? new Error('Unable to load organization data')} onRetry={refetch} />
  }

  return (
    <div className="space-y-6">
      {!can('org:manage') && (
        <PermissionNotice
          actionLabel="modify multi-tenant organizations, legal entities, or RBAC role assignments"
          requiredRoles={requiredRolesFor('org:manage')}
        />
      )}

      {/* Multi-Tenant Organization -> Legal Entity -> Plant Hierarchy */}
      <div className="space-y-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
            <Building2 className="h-4 w-4 text-blue-700" />
            Multi-Tenant Organization, Legal Entity & Plant Hierarchy
          </h3>
          <p className="text-xs text-slate-500">
            Enterprise data scoping structure: Organization → Legal Entity → Manufacturing Plant → Supplier → Contract.
          </p>
        </div>

        {data.organizations.length === 0 ? (
          <EmptyState
            title="Organization directory endpoint not connected"
            description={`You are currently scoped to live PostgreSQL tenant "${user.organizationId}". Detailed legal entity and plant administration APIs will appear here once enabled on the backend.`}
          />
        ) : (
          <div className="grid gap-4 lg:grid-cols-2">
            {data.organizations.map((org) => (
              <Card key={org.id}>
                <CardHeader className="pb-3">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="font-mono text-[11px] font-semibold text-blue-700">{org.code}</div>
                      <CardTitle className="mt-0.5">{org.name}</CardTitle>
                      <CardDescription>
                        {org.industry} • HQ: {org.headquarters}
                      </CardDescription>
                    </div>
                    <Badge variant="emerald" className="shrink-0">Active Tenant</Badge>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3 pt-0 text-xs">
                  <div className="flex flex-wrap gap-2 text-[11px] text-slate-600">
                    <span>
                      Currency: <strong className="text-slate-900">{org.defaultCurrency}</strong>
                    </span>
                    <span>•</span>
                    <span>
                      Timezone: <strong className="text-slate-900">{org.defaultTimezone}</strong>
                    </span>
                    <span>•</span>
                    <span>
                      Audit Retention: <strong className="text-slate-900">{org.retentionYears} years</strong>
                    </span>
                  </div>

                  <div className="space-y-2 border-t border-slate-100 pt-3">
                    {org.legalEntities.map((le) => (
                      <div
                        key={le.id}
                        className="rounded-md border border-slate-200 bg-slate-50/70 p-2.5 space-y-1.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="font-semibold text-slate-900">
                            {le.name}{' '}
                            <span className="font-mono text-[11px] font-normal text-slate-500">
                              ({le.code})
                            </span>
                          </div>
                          <span className="font-mono text-[10px] text-slate-500">
                            {le.taxRegistration} • {le.functionalCurrency}
                          </span>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {le.plants.map((p) => (
                            <Badge key={p.code} variant="blue">
                              <Factory className="h-3 w-3" />
                              {p.name} ({p.timezone})
                            </Badge>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      {/* Live Authenticated User & 6-Role RBAC Matrix */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="flex items-center gap-2">
            <Users className="h-4 w-4 text-blue-700" />
            Active Authenticated Session & 6-Role RBAC Policy
          </CardTitle>
          <CardDescription>
            Signed in via FastAPI JWT as <strong>{user.name}</strong> ({user.email}) in tenant{' '}
            <span className="font-mono">{user.organizationId}</span>. To test another role or tenant, sign out from the header and sign in with another PostgreSQL account.
          </CardDescription>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-slate-50 border-y border-slate-200 text-[10px] uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-2.5 text-left">RBAC Role</th>
                <th className="px-4 py-2.5 text-left">Granted Permission Scopes</th>
                <th className="px-4 py-2.5 text-left">Current Session</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {ENTERPRISE_ROLES.map(({ role, label }) => {
                const active = role === user.role
                const perms = ROLE_PERMISSIONS[role]
                return (
                  <tr key={role} className={active ? 'bg-blue-50/40' : ''}>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <Badge variant={active ? 'blue' : 'slate'}>
                        <ShieldCheck className="h-3 w-3" />
                        {label}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 text-[11px] text-slate-600">
                      {perms.length} granted scopes ({perms.slice(0, 4).join(', ')}
                      {perms.length > 4 ? ` +${perms.length - 4} more` : ''})
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      {active ? (
                        <StatusBadge status="Active" />
                      ) : (
                        <span className="text-[11px] text-slate-400">—</span>
                      )}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  )
}
