import {
  Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import type { ReportResult, ReportSpec } from '../lib/engine.ts';
import { dimLabel, formatValue, measureDef } from '../lib/fields.ts';

// Categorical slots in fixed order (validated palette, light surface).
const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
const MAX_SERIES = 7; // the 8th slot becomes "Other"

interface Props { spec: ReportSpec; result: ReportResult; height?: number }

export function ReportChart({ spec, result, height = 320 }: Props) {
  const measure = spec.values[0];
  if (!measure || spec.chart === 'table' || !spec.rows.length || !result.rows.length) return null;
  const def = measureDef(measure)!;
  const fmt = (v: number) => formatValue(v, def.format);
  const axisFmt = (v: number) => (def.format === 'usd' ? (v >= 1000 ? `$${v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : (v / 1e3).toFixed(0) + 'K'}` : `$${v}`) : def.format === 'pct' ? `${(v * 100).toFixed(0)}%` : v.toLocaleString('en-US'));
  const [d1, d2] = spec.rows;

  // Two dimensions: pivot so the second dimension becomes series.
  if (d2 && (spec.chart === 'stacked' || spec.chart === 'line' || spec.chart === 'bar')) {
    const totals = new Map<string, number>();
    for (const r of result.rows) totals.set(String(r[d2]), (totals.get(String(r[d2])) ?? 0) + Number(r[measure]));
    const ranked = [...totals.entries()].sort((a, b) => b[1] - a[1]).map(([k]) => k);
    const keep = ranked.slice(0, MAX_SERIES);
    // Colors follow the entity: assign by sorted name, not by rank.
    const colorOf = new Map([...keep].sort().map((k, i) => [k, SERIES[i]]));
    const hasOther = ranked.length > MAX_SERIES;
    const additive = !['pct', 'days'].includes(def.format) && measure !== 'avgPaid' && measure !== 'pmpm';
    const pivot = new Map<string, Record<string, string | number>>();
    for (const r of result.rows) {
      const x = String(r[d1]);
      const s = keep.includes(String(r[d2])) ? String(r[d2]) : 'Other';
      if (s === 'Other' && !additive) continue;
      const row = pivot.get(x) ?? { [d1]: x };
      row[s] = Number(row[s] ?? 0) + Number(r[measure]);
      pivot.set(x, row);
    }
    const data = [...pivot.values()];
    const series = [...keep.sort(), ...(hasOther && additive ? ['Other'] : [])];
    const color = (s: string) => colorOf.get(s) ?? '#8c959f';
    return (
      <ResponsiveContainer width="100%" height={height}>
        {spec.chart === 'line' ? (
          <LineChart data={data} margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
            <CartesianGrid stroke="#eaeef2" vertical={false} />
            <XAxis dataKey={d1} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" />
            <YAxis tickFormatter={axisFmt} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" width={64} />
            <Tooltip formatter={(v) => fmt(Number(v))} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {series.map((s) => <Line isAnimationActive={false} key={s} dataKey={s} stroke={color(s)} strokeWidth={2} dot={false} activeDot={{ r: 4 }} />)}
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
            <CartesianGrid stroke="#eaeef2" vertical={false} />
            <XAxis dataKey={d1} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" />
            <YAxis tickFormatter={axisFmt} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" width={64} />
            <Tooltip formatter={(v) => fmt(Number(v))} cursor={{ fill: '#f6f8fa' }} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {series.map((s) => (
              <Bar isAnimationActive={false} key={s} dataKey={s} stackId={spec.chart === 'stacked' && additive ? 'a' : undefined} fill={color(s)} stroke="#fff" strokeWidth={spec.chart === 'stacked' ? 1 : 0} maxBarSize={48} />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    );
  }

  const data = result.rows.map((r) => ({ name: String(r[d1]), value: Number(r[measure]) }));
  if (spec.chart === 'pie') {
    const top = [...data].sort((a, b) => b.value - a.value);
    const shown = top.slice(0, MAX_SERIES);
    const rest = top.slice(MAX_SERIES).reduce((s, x) => s + x.value, 0);
    const pieData = rest > 0 ? [...shown, { name: 'Other', value: rest }] : shown;
    return (
      <ResponsiveContainer width="100%" height={height}>
        <PieChart>
          <Pie isAnimationActive={false} data={pieData} dataKey="value" nameKey="name" innerRadius="55%" outerRadius="85%" paddingAngle={1} stroke="#fff" strokeWidth={2}
            label={({ name, percent }) => `${name} ${((percent ?? 0) * 100).toFixed(0)}%`} labelLine={false} fontSize={11}>
            {pieData.map((p, i) => <Cell key={p.name} fill={p.name === 'Other' ? '#8c959f' : SERIES[i]} />)}
          </Pie>
          <Tooltip formatter={(v) => fmt(Number(v))} />
        </PieChart>
      </ResponsiveContainer>
    );
  }
  if (spec.chart === 'line') {
    return (
      <ResponsiveContainer width="100%" height={height}>
        <LineChart data={data} margin={{ top: 8, right: 16, left: 8, bottom: 8 }}>
          <CartesianGrid stroke="#eaeef2" vertical={false} />
          <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" />
          <YAxis tickFormatter={axisFmt} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" width={64} />
          <Tooltip formatter={(v) => [fmt(Number(v)), def.label]} />
          <Line isAnimationActive={false} dataKey="value" stroke={SERIES[0]} strokeWidth={2} dot={{ r: 3 }} activeDot={{ r: 5 }} />
        </LineChart>
      </ResponsiveContainer>
    );
  }
  const horizontal = data.length > 6 || data.some((d) => d.name.length > 14);
  return (
    <ResponsiveContainer width="100%" height={horizontal ? Math.max(height, data.length * 30 + 40) : height}>
      <BarChart data={data} layout={horizontal ? 'vertical' : 'horizontal'} margin={{ top: 8, right: 24, left: 8, bottom: 8 }}>
        <CartesianGrid stroke="#eaeef2" horizontal={!horizontal} vertical={horizontal} />
        {horizontal ? (
          <>
            <XAxis type="number" tickFormatter={axisFmt} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" />
            <YAxis type="category" dataKey="name" width={190} tick={{ fontSize: 12, fill: '#1f2328' }} stroke="#d0d7de" />
          </>
        ) : (
          <>
            <XAxis dataKey="name" tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" />
            <YAxis tickFormatter={axisFmt} tick={{ fontSize: 12, fill: '#57606a' }} stroke="#d0d7de" width={64} />
          </>
        )}
        <Tooltip formatter={(v) => [fmt(Number(v)), def.label]} cursor={{ fill: '#f6f8fa' }} />
        <Bar isAnimationActive={false} dataKey="value" fill={SERIES[0]} radius={horizontal ? [0, 4, 4, 0] : [4, 4, 0, 0]} maxBarSize={36} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function ResultTable({ spec, result, maxRows = 200 }: { spec: ReportSpec; result: ReportResult; maxRows?: number }) {
  return (
    <div className="table-wrap">
      <table className="data">
        <thead>
          <tr>{result.columns.map((c) => <th key={c} className={measureDef(c) ? 'num' : ''}>{measureDef(c)?.label ?? dimLabel(c)}</th>)}</tr>
        </thead>
        <tbody>
          {result.rows.slice(0, maxRows).map((r, i) => (
            <tr key={i}>
              {result.columns.map((c) => {
                const d = measureDef(c);
                return <td key={c} className={d ? 'num' : ''}>{d ? formatValue(r[c] as number, d.format) : String(r[c])}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
      {result.rows.length > maxRows && <p className="muted small">Showing {maxRows} of {result.rows.length} rows. Export CSV for the full table.</p>}
      {spec.rows.length === 0 && <p className="muted small">No grouping: showing the grand total.</p>}
    </div>
  );
}
