// The report engine: turns a ReportSpec into an aggregated table.
// It is pure and framework-free so the browser app, the unit tests and the
// scheduled-delivery script all run exactly the same code.
import type { Claim, Dataset, Member } from './data.ts';
import { DIMENSIONS, type DimensionId, type MeasureId } from './fields.ts';

export type ChartKind = 'table' | 'bar' | 'line' | 'pie' | 'stacked';

export interface Filter { field: DimensionId; values: string[] }

export interface ReportSpec {
  id: string;
  name: string;
  rows: DimensionId[]; // up to two group-by dimensions
  values: MeasureId[];
  filters: Filter[];
  chart: ChartKind;
  sort?: { by: string; dir: 'asc' | 'desc' };
  limit?: number;
}

export type Row = Record<string, string | number>;
export interface ReportResult { columns: string[]; rows: Row[]; claimsScanned: number; memberMonths: number }

interface Acc {
  claims: number; paidClaims: number; denied: number; adjudicated: number; oon: number;
  paid: number; billed: number; allowed: number; days: number; members: Set<number>;
}
const newAcc = (): Acc => ({ claims: 0, paidClaims: 0, denied: 0, adjudicated: 0, oon: 0, paid: 0, billed: 0, allowed: 0, days: 0, members: new Set() });

const MEMBER_DIMS = new Set(DIMENSIONS.filter((d) => d.level === 'member').map((d) => d.id));

function matches(rec: Record<string, unknown>, filters: Filter[], onlyMemberLevel = false): boolean {
  for (const f of filters) {
    if (!f.values.length) continue;
    if (onlyMemberLevel && !MEMBER_DIMS.has(f.field)) continue;
    if (!f.values.includes(String(rec[f.field]))) return false;
  }
  return true;
}

const keyOf = (rec: Record<string, unknown>, dims: string[]) => dims.map((d) => String(rec[d])).join('\u0001');

/** Member months by member-level group key. Claim-level dimensions do not split the denominator. */
export function memberMonths(ds: Dataset, filters: Filter[], groupDims: DimensionId[]): Map<string, number> {
  const memberDims = groupDims.filter((d) => MEMBER_DIMS.has(d));
  const out = new Map<string, number>();
  for (const m of ds.members) {
    for (let i = m.start; i <= m.end; i++) {
      const month = ds.months[i];
      const rec = memberMonthRecord(m, month);
      if (!matches(rec, filters, true)) continue;
      const k = keyOf(rec, memberDims);
      out.set(k, (out.get(k) ?? 0) + 1);
    }
  }
  return out;
}

function memberMonthRecord(m: Member, month: string): Record<string, unknown> {
  const mm = Number(month.slice(5));
  return { ...m, serviceMonth: month, quarter: `${month.slice(0, 4)}-Q${Math.ceil(mm / 3)}` };
}

export function filterClaims(ds: Dataset, filters: Filter[]): Claim[] {
  return ds.claims.filter((c) => matches(c as unknown as Record<string, unknown>, filters));
}

export function runReport(ds: Dataset, spec: ReportSpec): ReportResult {
  const groups = new Map<string, { rec: Record<string, unknown>; acc: Acc }>();
  let scanned = 0;
  for (const c of ds.claims) {
    const rec = c as unknown as Record<string, unknown>;
    if (!matches(rec, spec.filters)) continue;
    scanned++;
    const k = keyOf(rec, spec.rows);
    let g = groups.get(k);
    if (!g) { g = { rec, acc: newAcc() }; groups.set(k, g); }
    const a = g.acc;
    a.claims++;
    a.billed += c.billed;
    a.allowed += c.allowed;
    a.paid += c.paid;
    a.days += c.daysToProcess;
    a.members.add(c.memberId);
    if (c.status === 'Paid') a.paidClaims++;
    if (c.status === 'Denied') a.denied++;
    if (c.status !== 'Pending') a.adjudicated++;
    if (c.network === 'Out-of-network') a.oon++;
  }

  const needsMM = spec.values.includes('pmpm');
  const mm = needsMM ? memberMonths(ds, spec.filters, spec.rows) : new Map<string, number>();
  const memberDims = spec.rows.filter((d) => MEMBER_DIMS.has(d));
  let totalMM = 0;
  mm.forEach((v) => (totalMM += v));

  const rows: Row[] = [];
  for (const { rec, acc: a } of groups.values()) {
    const row: Row = {};
    for (const d of spec.rows) row[d] = String(rec[d]);
    for (const v of spec.values) {
      switch (v) {
        case 'claimCount': row[v] = a.claims; break;
        case 'totalPaid': row[v] = round(a.paid); break;
        case 'totalBilled': row[v] = round(a.billed); break;
        case 'totalAllowed': row[v] = round(a.allowed); break;
        case 'avgPaid': row[v] = a.paidClaims ? round(a.paid / a.paidClaims) : 0; break;
        case 'denialRate': row[v] = a.adjudicated ? a.denied / a.adjudicated : 0; break;
        case 'avgDays': row[v] = a.claims ? a.days / a.claims : 0; break;
        case 'uniqueMembers': row[v] = a.members.size; break;
        case 'networkDiscount': row[v] = a.billed ? (a.billed - a.allowed) / a.billed : 0; break;
        case 'oonShare': row[v] = a.claims ? a.oon / a.claims : 0; break;
        case 'pmpm': {
          const denom = mm.get(keyOf(rec, memberDims)) ?? 0;
          row[v] = denom ? round(a.paid / denom) : 0;
          break;
        }
      }
    }
    rows.push(row);
  }

  sortRows(rows, spec);
  const limited = spec.limit ? rows.slice(0, spec.limit) : rows;
  return { columns: [...spec.rows, ...spec.values], rows: limited, claimsScanned: scanned, memberMonths: totalMM };
}

function sortRows(rows: Row[], spec: ReportSpec) {
  const ordered = spec.rows.length > 0 && DIMENSIONS.find((d) => d.id === spec.rows[0])?.ordered;
  const by = spec.sort?.by ?? (ordered ? spec.rows[0] : spec.values[0]);
  const dir = spec.sort?.dir ?? (ordered ? 'asc' : 'desc');
  const mul = dir === 'asc' ? 1 : -1;
  rows.sort((a, b) => {
    const x = a[by];
    const y = b[by];
    if (typeof x === 'number' && typeof y === 'number') return (x - y) * mul;
    const c = String(x).localeCompare(String(y));
    if (c !== 0 || !ordered || by === spec.rows[0]) return c * mul;
    return 0;
  });
  // Keep a stable secondary order on the second dimension for time series.
  if (ordered && by === spec.rows[0] && spec.rows[1]) {
    rows.sort((a, b) => String(a[spec.rows[0]]).localeCompare(String(b[spec.rows[0]])) * mul || String(a[spec.rows[1]]).localeCompare(String(b[spec.rows[1]])));
  }
}

const round = (n: number) => Math.round(n * 100) / 100;

/** Distinct values for a dimension, for filter pickers. */
export function distinctValues(ds: Dataset, field: DimensionId): string[] {
  const s = new Set<string>();
  for (const c of ds.claims) {
    const v = String((c as unknown as Record<string, unknown>)[field]);
    if (v) s.add(v);
  }
  return [...s].sort();
}

export function toCsv(result: ReportResult, labels: (col: string) => string): string {
  const esc = (v: unknown) => {
    const s = String(v ?? '');
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const head = result.columns.map((c) => esc(labels(c))).join(',');
  const body = result.rows.map((r) => result.columns.map((c) => esc(r[c])).join(','));
  return [head, ...body].join('\n');
}
