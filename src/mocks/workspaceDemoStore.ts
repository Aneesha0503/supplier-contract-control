/**
 * Legacy compatibility re-export module.
 *
 * All four simulated enterprise source systems now own independent stores:
 * - ERP Simulator:      src/simulators/erp/erpStore.ts         (`sim_erp_state_v1`)
 * - Email Simulator:    src/simulators/email/emailStore.ts     (`sim_email_state_v1`)
 * - QMS Simulator:      src/simulators/qms/qmsStore.ts         (`sim_qms_state_v1`)
 * - Document Simulator: src/simulators/documents/documentStore.ts (`sim_dms_state_v1`)
 *
 * Dynamic cross-system correlation is computed deterministically via:
 * - src/domain/evidenceCorrelationEngine.ts
 * - src/integrations/sccSourceAdapter.ts (`getDynamicCorrelationChains()`)
 */

export { ERP_MATERIAL_MASTER, erpSimulatorStore } from '@/simulators/erp/erpStore'
export { INITIAL_SIMULATED_EMAILS, emailSimulatorStore } from '@/simulators/email/emailStore'
