// Field catalogue used by the report builder, the engine and the AI prompt.
export type DimensionId =
  | 'serviceMonth' | 'quarter' | 'employer' | 'industry' | 'region' | 'plan' | 'planType'
  | 'relationship' | 'gender' | 'ageBand' | 'claimType' | 'category' | 'network' | 'status' | 'denialReason';

export type MeasureId =
  | 'claimCount' | 'totalPaid' | 'totalBilled' | 'totalAllowed' | 'avgPaid'
  | 'denialRate' | 'avgDays' | 'pmpm' | 'uniqueMembers' | 'networkDiscount' | 'oonShare';

export interface DimensionDef { id: DimensionId; label: string; level: 'member' | 'claim'; ordered?: boolean }
export interface MeasureDef { id: MeasureId; label: string; format: 'int' | 'usd' | 'pct' | 'days'; help: string }

export const DIMENSIONS: DimensionDef[] = [
  { id: 'serviceMonth', label: 'Service month', level: 'member', ordered: true },
  { id: 'quarter', label: 'Quarter', level: 'member', ordered: true },
  { id: 'employer', label: 'Employer', level: 'member' },
  { id: 'industry', label: 'Industry', level: 'member' },
  { id: 'region', label: 'Region', level: 'member' },
  { id: 'plan', label: 'Plan', level: 'member' },
  { id: 'planType', label: 'Plan type', level: 'member' },
  { id: 'relationship', label: 'Relationship', level: 'member' },
  { id: 'gender', label: 'Gender', level: 'member' },
  { id: 'ageBand', label: 'Age band', level: 'member', ordered: true },
  { id: 'claimType', label: 'Claim type', level: 'claim' },
  { id: 'category', label: 'Service category', level: 'claim' },
  { id: 'network', label: 'Network', level: 'claim' },
  { id: 'status', label: 'Claim status', level: 'claim' },
  { id: 'denialReason', label: 'Denial reason', level: 'claim' },
];

export const MEASURES: MeasureDef[] = [
  { id: 'claimCount', label: 'Claims', format: 'int', help: 'Number of claims' },
  { id: 'totalPaid', label: 'Total paid', format: 'usd', help: 'Plan paid amount' },
  { id: 'totalBilled', label: 'Total billed', format: 'usd', help: 'Provider billed amount' },
  { id: 'totalAllowed', label: 'Total allowed', format: 'usd', help: 'Allowed amount after network pricing' },
  { id: 'avgPaid', label: 'Avg paid / paid claim', format: 'usd', help: 'Total paid ÷ paid claims' },
  { id: 'denialRate', label: 'Denial rate', format: 'pct', help: 'Denied ÷ adjudicated claims' },
  { id: 'avgDays', label: 'Avg days to process', format: 'days', help: 'Receipt to adjudication' },
  { id: 'pmpm', label: 'Paid PMPM', format: 'usd', help: 'Paid per member per month (member months from enrollment)' },
  { id: 'uniqueMembers', label: 'Members with claims', format: 'int', help: 'Distinct utilizing members' },
  { id: 'networkDiscount', label: 'Network discount', format: 'pct', help: '(Billed − allowed) ÷ billed' },
  { id: 'oonShare', label: 'Out-of-network share', format: 'pct', help: 'Out-of-network claims ÷ all claims' },
];

export const dimLabel = (id: string) => DIMENSIONS.find((d) => d.id === id)?.label ?? id;
export const measureDef = (id: string) => MEASURES.find((m) => m.id === id);

export function formatValue(v: number | string | null | undefined, format?: MeasureDef['format']): string {
  if (v === null || v === undefined || (typeof v === 'number' && Number.isNaN(v))) return '—';
  if (typeof v === 'string') return v;
  switch (format) {
    case 'usd':
      if (Math.abs(v) >= 1e6) return `$${(v / 1e6).toFixed(2)}M`;
      return `$${v.toLocaleString('en-US', { maximumFractionDigits: Math.abs(v) < 1000 ? 2 : 0, minimumFractionDigits: Math.abs(v) < 1000 ? 2 : 0 })}`;
    case 'pct':
      return `${(v * 100).toFixed(1)}%`;
    case 'days':
      return `${v.toFixed(1)} d`;
    default:
      return Math.round(v).toLocaleString('en-US');
  }
}
