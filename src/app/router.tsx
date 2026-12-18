import { createBrowserRouter, Navigate } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { SuppliersPage } from '@/features/suppliers/SuppliersPage'
import { SupplierDetailPage } from '@/features/suppliers/SupplierDetailPage'
import { ContractsPage } from '@/features/contracts/ContractsPage'
import { ContractDetailPage } from '@/features/contracts/ContractDetailPage'
import { GoodsAssurancePage } from '@/features/goods-assurance/GoodsAssurancePage'
import { ServicesAssurancePage } from '@/features/services-assurance/ServicesAssurancePage'
import { ObligationsRecoveryPage } from '@/features/obligations-recovery/ObligationsRecoveryPage'
import { AssuranceCasesPage } from '@/features/assurance-cases/AssuranceCasesPage'
import { AssuranceCaseDetailPage } from '@/features/assurance-cases/AssuranceCaseDetailPage'
import { DocumentsPage } from '@/features/documents/DocumentsPage'
import { WorkflowsPage } from '@/features/workflows/WorkflowsPage'
import { AuditTrailPage } from '@/features/audit-trail/AuditTrailPage'
import { SettingsPage } from '@/features/settings/SettingsPage'

export const appRouter = createBrowserRouter([
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'suppliers', element: <SuppliersPage /> },
      { path: 'suppliers/:supplierId', element: <SupplierDetailPage /> },
      { path: 'contracts', element: <ContractsPage /> },
      { path: 'contracts/:contractId', element: <ContractDetailPage /> },
      { path: 'goods-assurance', element: <GoodsAssurancePage /> },
      { path: 'services-assurance', element: <ServicesAssurancePage /> },
      { path: 'obligations-recovery', element: <ObligationsRecoveryPage /> },
      { path: 'assurance-cases', element: <AssuranceCasesPage /> },
      { path: 'assurance-cases/:caseId', element: <AssuranceCaseDetailPage /> },
      { path: 'documents', element: <DocumentsPage /> },
      { path: 'workflows', element: <WorkflowsPage /> },
      { path: 'audit-trail', element: <AuditTrailPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])
