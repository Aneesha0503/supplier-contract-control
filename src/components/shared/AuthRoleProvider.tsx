import * as React from 'react'
import {
  getRequiredRolesLabel,
  hasPermission,
  type ActiveUserProfile,
  type PermissionAction,
  type UserRole,
} from '@/domain/permissions'
import {
  getStoredAuthSession,
  getStoredBackendConnection,
  loginFastApi,
  logoutFastApi,
  type FastApiAuthSession,
} from '@/services/apiClient'
import { LiveLoginGate } from './LiveLoginGate'

interface AuthRoleContextValue {
  user: ActiveUserProfile
  session: FastApiAuthSession | null
  isAuthenticated: boolean
  setRole: (role: UserRole) => void
  login: (apiBaseUrl: string, email: string, password: string) => Promise<void>
  logout: () => Promise<void>
  can: (action: PermissionAction) => boolean
  requiredRolesFor: (action: PermissionAction) => string
}

const UNAUTH_PROFILE: ActiveUserProfile = {
  id: '',
  name: 'Unauthenticated',
  initials: '--',
  title: '',
  email: '',
  role: 'COMPLIANCE_AUDITOR',
  roleLabel: 'Signed Out',
  organizationId: '',
}

function sessionToProfile(session: FastApiAuthSession | null): ActiveUserProfile {
  if (!session) return UNAUTH_PROFILE
  return {
    id: session.user.id,
    name: session.user.name,
    initials: session.user.initials,
    title: session.user.title,
    email: session.user.email,
    role: session.user.role as UserRole,
    roleLabel: session.user.roleLabel,
    organizationId: session.user.organizationId,
  }
}

const AuthRoleContext = React.createContext<AuthRoleContextValue>({
  user: UNAUTH_PROFILE,
  session: null,
  isAuthenticated: false,
  setRole: () => {},
  login: async () => {},
  logout: async () => {},
  can: () => false,
  requiredRolesFor: () => '',
})

export function AuthRoleProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = React.useState<FastApiAuthSession | null>(() =>
    getStoredAuthSession()
  )

  React.useEffect(() => {
    const onExpired = () => setSession(null)
    window.addEventListener('scc:auth-expired', onExpired)
    return () => window.removeEventListener('scc:auth-expired', onExpired)
  }, [])

  const login = React.useCallback(async (apiBaseUrl: string, email: string, password: string) => {
    const nextSession = await loginFastApi(apiBaseUrl, email, password)
    setSession(nextSession)
  }, [])

  const logout = React.useCallback(async () => {
    const conn = getStoredBackendConnection()
    await logoutFastApi(conn.apiBaseUrl)
    setSession(null)
  }, [])

  const user = React.useMemo(() => sessionToProfile(session), [session])

  const can = React.useCallback(
    (action: PermissionAction) => {
      if (!session) return false
      if (session.user.permissions?.length) {
        return session.user.permissions.includes(action) || hasPermission(user.role, action)
      }
      return hasPermission(user.role, action)
    },
    [session, user.role]
  )

  const requiredRolesFor = React.useCallback(
    (action: PermissionAction) => getRequiredRolesLabel(action),
    []
  )

  const value = React.useMemo<AuthRoleContextValue>(
    () => ({
      user,
      session,
      isAuthenticated: session !== null,
      setRole: () => {
        // Role is strictly bound to authenticated PostgreSQL JWT session in Live Mode.
      },
      login,
      logout,
      can,
      requiredRolesFor,
    }),
    [user, session, login, logout, can, requiredRolesFor]
  )

  return (
    <AuthRoleContext.Provider value={value}>
      {session ? children : <LiveLoginGate onLogin={login} />}
    </AuthRoleContext.Provider>
  )
}

export function useAuthRole() {
  return React.useContext(AuthRoleContext)
}
