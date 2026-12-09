import { RouterProvider } from 'react-router-dom'
import { ToastProvider } from '@/components/shared/ToastProvider'
import { appRouter } from './app/router'

export function App() {
  return (
    <ToastProvider>
      <RouterProvider router={appRouter} />
    </ToastProvider>
  )
}

export default App
