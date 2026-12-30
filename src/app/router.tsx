import { createBrowserRouter, Navigate } from 'react-router-dom'
import { AppShell } from '@/components/layout/AppShell'
import { DashboardPage } from '@/features/dashboard/DashboardPage'
import { ConversationalAiPage } from '@/features/ai-assistant/ConversationalAiPage'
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
import { EventMonitoringPage } from '@/features/event-monitoring/EventMonitoringPage'
import { EvidenceCorrelationPage } from '@/features/evidence-correlation/EvidenceCorrelationPage'
import { IntegrationsPage } from '@/features/integrations/IntegrationsPage'
import { WorkflowsPage } from '@/features/workflows/WorkflowsPage'
import { AuditTrailPage } from '@/features/audit-trail/AuditTrailPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { ErpSimulatorPage } from '@/features/erp-simulator/ErpSimulatorPage'
import { EmailSimulatorPage } from '@/features/email-simulator/EmailSimulatorPage'
import { QmsSimulatorPage } from '@/features/qms-simulator/QmsSimulatorPage'
import { DocumentSimulatorPage } from '@/features/document-simulator/DocumentSimulatorPage'
import { V4CommandCenterPage } from '@/features/v4-command-center/V4CommandCenterPage'

export const appRouter = createBrowserRouter([
  // Separate standalone external demo simulators (NOT native SCC modules)
  {
    path: '/erp-simulator',
    element: <ErpSimulatorPage />,
  },
  {
    path: '/email-simulator',
    element: <EmailSimulatorPage />,
  },
  {
    path: '/qms-simulator',
    element: <QmsSimulatorPage />,
  },
  {
    path: '/document-simulator',
    element: <DocumentSimulatorPage />,
  },
  // Core Supplier Contract Control (SCC) Enterprise Application
  {
    path: '/',
    element: <AppShell />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: 'v4-command-center', element: <V4CommandCenterPage /> },
      { path: 'ai-assistant', element: <ConversationalAiPage /> },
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
      { path: 'evidence-correlation', element: <EvidenceCorrelationPage /> },
      { path: 'integrations', element: <IntegrationsPage /> },
      { path: 'event-monitoring', element: <EventMonitoringPage /> },
      { path: 'workflows', element: <WorkflowsPage /> },
      { path: 'audit-trail', element: <AuditTrailPage /> },
      { path: 'settings', element: <SettingsPage /> },
      { path: '*', element: <Navigate to="/" replace /> },
    ],
  },
])
