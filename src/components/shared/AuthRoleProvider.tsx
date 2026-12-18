import * as React from 'react'
import {
  DEMO_USER_PROFILES,
  getRequiredRolesLabel,
  hasPermission,
  type ActiveUserProfile,
  type PermissionAction,
  type UserRole,
} from '@/domain/permissions'

interface AuthRoleContextValue {
  user: ActiveUserProfile
  setRole: (role: UserRole) => void
  can: (action: PermissionAction) => boolean
  requiredRolesFor: (action: PermissionAction) => string
}

const AuthRoleContext = React.createContext<AuthRoleContextValue>({
  user: DEMO_USER_PROFILES[0],
  setRole: () => {},
  can: () => true,
  requiredRolesFor: () => '',
})

export function AuthRoleProvider({ children }: { children: React.ReactNode }) {
  const [role, setRole] = React.useState<UserRole>('VP_PROCUREMENT')

  const user = React.useMemo(
    () => DEMO_USER_PROFILES.find((p) => p.role === role) ?? DEMO_USER_PROFILES[0],
    [role]
  )

  const can = React.useCallback(
    (action: PermissionAction) => hasPermission(user.role, action),
    [user.role]
  )

  const requiredRolesFor = React.useCallback(
    (action: PermissionAction) => getRequiredRolesLabel(action),
    []
  )

  return (
    <AuthRoleContext.Provider value={{ user, setRole, can, requiredRolesFor }}>
      {children}
    </AuthRoleContext.Provider>
  )
}

export function useAuthRole() {
  return React.useContext(AuthRoleContext)
}
