import { useMemo, useState } from 'react';
import type { Dataset } from '../lib/data.ts';
import { EMPLOYERS } from '../lib/data.ts';
import { runReport, type Filter, type ReportSpec } from '../lib/engine.ts';
import { formatValue, type MeasureId } from '../lib/fields.ts';
import { AnalysisPanel } from './AnalysisPanel.tsx';
import { ReportChart } from './ReportChart.tsx';

type Period = 'last12' | 'ytd' | 'all';
const PERIODS: Record<Period, string> = { last12: 'Last 12 complete months', ytd: '2026 year to date', all: 'All complete months' };

function monthsFor(p: Period, all: string[]): { cur: string[]; prev: string[] } {
  // The latest service month still has pending claims, so dashboards stop at the last complete month.
  const months = all.slice(0, -1);
  if (p === 'all') return { cur: months, prev: [] };
  if (p === 'ytd') {
    const cur = months.filter((m) => m.startsWith('2026'));
    return { cur, prev: months.filter((m) => m.startsWith('2025') && cur.some((c) => c.slice(5) === m.slice(5))) };
  }
  return { cur: months.slice(-12), prev: months.slice(-23, -12) };
}

const KPIS: { id: MeasureId; label: string; goodWhenUp: boolean }[] = [
  { id: 'totalPaid', label: 'Total paid', goodWhenUp: false },
  { id: 'pmpm', label: 'Paid PMPM', goodWhenUp: false },
  { id: 'claimCount', label: 'Claims', goodWhenUp: false },
  { id: 'denialRate', label: 'Denial rate', goodWhenUp: false },
  { id: 'avgDays', label: 'Avg days to process', goodWhenUp: false },
  { id: 'oonShare', label: 'Out-of-network share', goodWhenUp: false },
];
const FORMATS: Record<string, 'usd' | 'int' | 'pct' | 'days'> = { totalPaid: 'usd', pmpm: 'usd', claimCount: 'int', denialRate: 'pct', avgDays: 'days', oonShare: 'pct' };

export function Dashboard({ ds, apiKey, model }: { ds: Dataset; apiKey: string; model: string }) {
  const [employer, setEmployer] = useState('');
  const [period, setPeriod] = useState<Period>('last12');
  const { cur, prev } = monthsFor(period, ds.months);
  const base: Filter[] = employer ? [{ field: 'employer', values: [employer] }] : [];
  const f = (months: string[]): Filter[] => [...base, { field: 'serviceMonth', values: months }];

  const kpi = useMemo(() => {
    const spec = (months: string[]): ReportSpec => ({ id: 'k', name: 'k', rows: [], values: KPIS.map((k) => k.id), filters: f(months), chart: 'table' });
    const now = runReport(ds, spec(cur)).rows[0] ?? {};
    const before = prev.length ? runReport(ds, spec(prev)).rows[0] ?? {} : null;
    return { now, before };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ds, employer, period]);

  const trend: ReportSpec = { id: 'd_trend', name: `Paid PMPM by month${employer ? ` · ${employer}` : ''}`, rows: ['serviceMonth'], values: ['pmpm', 'totalPaid', 'claimCount'], filters: f(cur), chart: 'line' };
  const split: ReportSpec = employer
    ? { id: 'd_split', name: 'Paid PMPM by claim type', rows: ['claimType'], values: ['pmpm'], filters: f(cur), chart: 'bar' }
    : { id: 'd_split', name: 'Paid PMPM by employer', rows: ['employer'], values: ['pmpm'], filters: f(cur), chart: 'bar' };
  const cats: ReportSpec = { id: 'd_cat', name: 'Top service categories by paid', rows: ['category'], values: ['totalPaid'], filters: f(cur), chart: 'bar', limit: 10 };
  const denials: ReportSpec = { id: 'd_den', name: 'Denied claims by reason', rows: ['denialReason'], values: ['claimCount'], filters: [...f(cur), { field: 'status', values: ['Denied'] }], chart: 'bar' };
  const denialTrend: ReportSpec = { id: 'd_dent', name: 'Denial rate by month', rows: ['serviceMonth'], values: ['denialRate'], filters: f(cur), chart: 'line' };
  const network: ReportSpec = { id: 'd_net', name: 'Claims by network', rows: ['network'], values: ['claimCount'], filters: f(cur), chart: 'pie' };

  const results = useMemo(
    () => Object.fromEntries([trend, split, cats, denials, denialTrend, network].map((s) => [s.id, runReport(ds, s)])),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [ds, employer, period],
  );

  return (
    <div className="dash">
      <div className="filters row gap wrap">
        <label>Employer
          <select value={employer} onChange={(e) => setEmployer(e.target.value)}>
            <option value="">All employers (book of business)</option>
            {EMPLOYERS.map((e) => <option key={e.name}>{e.name}</option>)}
          </select>
        </label>
        <label>Period
          <select value={period} onChange={(e) => setPeriod(e.target.value as Period)}>
            {Object.entries(PERIODS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </label>
        <span className="muted small">Service months {cur[0]} to {cur[cur.length - 1]}. November 2026 is left out because its claims are still pending; the report builder includes it.</span>
      </div>

      <div className="kpis">
        {KPIS.map((k) => {
          const v = Number(kpi.now[k.id] ?? 0);
          // Totals are compared on a per-month basis in case the prior window is shorter.
          const scale = (k.id === 'totalPaid' || k.id === 'claimCount') && prev.length ? cur.length / prev.length : 1;
          const p = kpi.before ? Number(kpi.before[k.id] ?? 0) * scale : null;
          const delta = p ? (v - p) / p : null;
          const up = delta !== null && delta > 0;
          const good = delta === null ? null : up === k.goodWhenUp;
          return (
            <div className="kpi card" key={k.id}>
              <div className="kpi-label">{k.label}</div>
              <div className="kpi-value">{formatValue(v, FORMATS[k.id])}</div>
              {delta !== null && Math.abs(delta) >= 0.0005 ? (
                <div className={`kpi-delta ${good ? 'good' : 'bad'}`}>{up ? '▲' : '▼'} {Math.abs(delta * 100).toFixed(1)}% <span className="muted">vs prior period</span></div>
              ) : <div className="kpi-delta muted">{delta === null ? 'No prior period to compare' : 'Flat vs prior period'}</div>}
            </div>
          );
        })}
      </div>

      <div className="grid2">
        <Panel spec={trend} result={results.d_trend} />
        <Panel spec={split} result={results.d_split} />
        <Panel spec={cats} result={results.d_cat} />
        <Panel spec={denials} result={results.d_den} />
        <Panel spec={denialTrend} result={results.d_dent} />
        <Panel spec={network} result={results.d_net} />
      </div>

      <AnalysisPanel spec={trend} result={results.d_trend} apiKey={apiKey} model={model} />
    </div>
  );
}

function Panel({ spec, result }: { spec: ReportSpec; result: ReturnType<typeof runReport> }) {
  return (
    <div className="card">
      <h3 className="chart-title">{spec.name}</h3>
      <ReportChart spec={spec} result={result} height={260} />
    </div>
  );
}
