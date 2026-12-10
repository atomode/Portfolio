// Starter reports so the builder and scheduler have something to show on first load.
import type { ReportSpec } from './engine.ts';

export const PRESET_REPORTS: ReportSpec[] = [
  { id: 'r_pmpm_employer', name: 'Paid PMPM by employer', rows: ['employer'], values: ['pmpm', 'totalPaid', 'claimCount'], filters: [], chart: 'bar' },
  { id: 'r_monthly_trend', name: 'Monthly paid claims trend', rows: ['serviceMonth'], values: ['totalPaid', 'claimCount'], filters: [], chart: 'line' },
  { id: 'r_denials', name: 'Denials by reason (2026)', rows: ['denialReason'], values: ['claimCount'], filters: [{ field: 'status', values: ['Denied'] }, { field: 'quarter', values: ['2026-Q1', '2026-Q2', '2026-Q3', '2026-Q4'] }], chart: 'bar' },
  { id: 'r_harbor_rx', name: 'Harbor Logistics pharmacy by category', rows: ['serviceMonth', 'category'], values: ['totalPaid'], filters: [{ field: 'employer', values: ['Harbor Logistics'] }, { field: 'claimType', values: ['Pharmacy'] }], chart: 'stacked' },
  { id: 'r_oon', name: 'Out-of-network share by employer', rows: ['employer'], values: ['oonShare', 'networkDiscount', 'claimCount'], filters: [], chart: 'bar' },
];
