import { RouterProvider } from 'react-router-dom'
import { AuthRoleProvider } from '@/components/shared/AuthRoleProvider'
import { ToastProvider } from '@/components/shared/ToastProvider'
import { appRouter } from './app/router'

export function App() {
  return (
    <AuthRoleProvider>
      <ToastProvider>
        <RouterProvider router={appRouter} />
      </ToastProvider>
    </AuthRoleProvider>
  )
}

export default App
