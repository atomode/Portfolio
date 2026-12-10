// Builds the prompt sent to Claude and the rule-based "demo mode" analysis used
// when no API key is configured. Only aggregated report rows are ever sent:
// no member-level records leave the browser.
import type { ReportResult, ReportSpec } from './engine.ts';
import { DIMENSIONS, dimLabel, formatValue, measureDef } from './fields.ts';

export const SYSTEM_PROMPT = `You are a senior benefits analytics consultant at a third-party administrator (TPA) for self-funded employer health plans.
You receive one aggregated report (never member-level data) and write a short analysis for an account manager who will act on it with the employer client.

Write in Markdown with exactly these sections:
## Summary
Two or three sentences with the single most important takeaway.
## Key findings
Three to five bullets. Each bullet cites specific numbers from the table and says why it matters for plan cost, member experience or operations.
## Watch items
One to three bullets on risks, anomalies or data caveats (for example incomplete recent months or small groups).
## Recommended next steps
Two or three concrete actions or follow-up reports.

Rules: use only numbers present in the data or simple arithmetic on them, and show the arithmetic when you derive a figure. Say so plainly when the data cannot support a conclusion. The data is synthetic demo data. Keep the whole response under 350 words.`;

export function resultToMarkdownTable(spec: ReportSpec, result: ReportResult, maxRows = 150): string {
  const cols = result.columns;
  const head = `| ${cols.map((c) => measureDef(c)?.label ?? dimLabel(c)).join(' | ')} |`;
  const sep = `| ${cols.map(() => '---').join(' | ')} |`;
  const body = result.rows.slice(0, maxRows).map(
    (r) => `| ${cols.map((c) => (spec.rows.includes(c as never) ? String(r[c]) : formatValue(r[c] as number, measureDef(c)?.format))).join(' | ')} |`,
  );
  const more = result.rows.length > maxRows ? `\n(${result.rows.length - maxRows} more rows omitted)` : '';
  return [head, sep, ...body].join('\n') + more;
}

export function buildUserPrompt(spec: ReportSpec, result: ReportResult): string {
  const filters = spec.filters.filter((f) => f.values.length).map((f) => `${dimLabel(f.field)} in [${f.values.join(', ')}]`);
  return [
    `Report: ${spec.name}`,
    `Grouped by: ${spec.rows.map(dimLabel).join(', ') || '(none, grand total)'}`,
    `Measures: ${spec.values.map((v) => `${measureDef(v)?.label} (${measureDef(v)?.help})`).join('; ')}`,
    `Filters: ${filters.join('; ') || 'none'}`,
    `Data window: service months 2024-12 through 2026-11. Claims in 2026-11 are partly still pending, so that month is incomplete.`,
    `Claims scanned: ${result.claimsScanned.toLocaleString('en-US')}`,
    '',
    resultToMarkdownTable(spec, result),
  ].join('\n');
}

// ---------------------------------------------------------------- demo mode

const num = (v: unknown) => (typeof v === 'number' ? v : Number(v));

export function demoAnalysis(spec: ReportSpec, result: ReportResult): string {
  const rows = result.rows;
  if (!rows.length || !spec.values.length) {
    return '## Summary\nThe report returned no rows, so there is nothing to analyze. Loosen the filters and try again.';
  }
  const m = spec.values[0];
  const mdef = measureDef(m)!;
  const fmt = (v: number, id = m) => formatValue(v, measureDef(id)?.format);
  const additive = ['claimCount', 'totalPaid', 'totalBilled', 'totalAllowed', 'uniqueMembers'].includes(m);
  const findings: string[] = [];
  const watch: string[] = [];
  const next: string[] = [];
  let summary = '';

  const dim = spec.rows[0];
  const ordered = dim && DIMENSIONS.find((d) => d.id === dim)?.ordered && (dim === 'serviceMonth' || dim === 'quarter');

  if (!dim) {
    summary = `Across ${result.claimsScanned.toLocaleString('en-US')} claims, ${mdef.label.toLowerCase()} is ${fmt(num(rows[0][m]))}.`;
    for (const v of spec.values.slice(1)) findings.push(`**${measureDef(v)?.label}:** ${fmt(num(rows[0][v]), v)}.`);
    next.push('Add a grouping such as Employer or Service month to see where the number comes from.');
  } else if (ordered && !spec.rows[1]) {
    // Time series: compare the last three complete periods with the three before.
    const complete = rows.filter((r) => !(dim === 'serviceMonth' && r[dim] === '2026-11') && !(dim === 'quarter' && r[dim] === '2026-Q4'));
    const series = complete.map((r) => num(r[m]));
    const k = dim === 'quarter' ? 1 : 3;
    if (series.length >= 2 * k) {
      const recent = avg(series.slice(-k));
      const prior = avg(series.slice(-2 * k, -k));
      const change = prior ? (recent - prior) / prior : 0;
      const dir = change > 0 ? 'up' : 'down';
      summary = `${mdef.label} is ${dir} ${Math.abs(change * 100).toFixed(1)}% in the latest ${k === 1 ? 'complete quarter' : 'three complete months'} versus the period before (${fmt(recent)} vs ${fmt(prior)} on average).`;
      const peakIdx = series.indexOf(Math.max(...series));
      const lowIdx = series.indexOf(Math.min(...series));
      findings.push(`**Peak:** ${complete[peakIdx][dim]} at ${fmt(series[peakIdx])}; **low:** ${complete[lowIdx][dim]} at ${fmt(series[lowIdx])}.`);
      const first = avg(series.slice(0, k));
      const yoy = first ? (recent - first) / first : 0;
      findings.push(`From the start of the window to now the ${mdef.label.toLowerCase()} moved ${(yoy * 100).toFixed(1)}% (${fmt(first)} → ${fmt(recent)}).`);
      if (Math.abs(change) > 0.1) {
        watch.push(`A ${Math.abs(change * 100).toFixed(0)}% swing is large for one period. Break it down by Employer and Claim type to find the driver before raising it with a client.`);
      }
    } else {
      summary = `${mdef.label} across ${series.length} periods.`;
    }
    if (rows.length !== complete.length) watch.push('The most recent period still has pending claims and is left out of the trend comparison.');
    next.push('Duplicate this report grouped by Employer to see which clients drive the trend.');
  } else {
    // Categorical: concentration, outliers and comparison to the average.
    const values = rows.map((r) => num(r[m]));
    const total = values.reduce((s, v) => s + v, 0);
    const label = (r: Record<string, unknown>) => spec.rows.map((d) => String(r[d])).join(' / ');
    const sorted = [...rows].sort((a, b) => num(b[m]) - num(a[m]));
    const top = sorted[0];
    const bottom = sorted[sorted.length - 1];
    if (additive && total > 0) {
      const share = num(top[m]) / total;
      const top3 = sorted.slice(0, 3).reduce((s, r) => s + num(r[m]), 0) / total;
      summary = `${label(top)} accounts for ${(share * 100).toFixed(1)}% of ${mdef.label.toLowerCase()} (${fmt(num(top[m]))} of ${fmt(total)}), and the top three groups together account for ${(top3 * 100).toFixed(1)}%.`;
    } else {
      const mean = avg(values);
      summary = `${mdef.label} ranges from ${fmt(num(bottom[m]))} (${label(bottom)}) to ${fmt(num(top[m]))} (${label(top)}), against a group average of ${fmt(mean)}.`;
    }
    const mean = avg(values);
    const sd = Math.sqrt(avg(values.map((v) => (v - mean) ** 2)));
    const outliers = sorted.filter((r) => sd > 0 && num(r[m]) > mean + 1.5 * sd).slice(0, 3);
    for (const r of outliers) {
      findings.push(`**${label(r)}** is an outlier at ${fmt(num(r[m]))}, ${((num(r[m]) / mean - 1) * 100).toFixed(0)}% above the group average of ${fmt(mean)}.`);
    }
    if (!additive && mean > 0) {
      findings.push(`**${label(top)}** runs ${((num(top[m]) / mean - 1) * 100).toFixed(1)}% above the group average and ${((num(top[m]) / num(bottom[m]) - 1) * 100).toFixed(1)}% above **${label(bottom)}**, the lowest group.`);
    }
    if (!outliers.length) findings.push(`No group sits more than 1.5 standard deviations above the average (${fmt(mean)}); the distribution is fairly even.`);
    for (const v of spec.values.slice(1, 3)) {
      const best = [...rows].sort((a, b) => num(b[v]) - num(a[v]))[0];
      findings.push(`Highest ${measureDef(v)?.label.toLowerCase()}: **${label(best)}** at ${fmt(num(best[v]), v)}.`);
    }
    const small = rows.filter((r) => typeof r.claimCount === 'number' && (r.claimCount as number) < 100);
    if (small.length) watch.push(`${small.length} group(s) have fewer than 100 claims; rates for those groups are volatile.`);
    if (m === 'denialRate' && num(top[m]) > 0.12) watch.push(`${label(top)} denies ${fmt(num(top[m]))} of adjudicated claims. Check whether one denial reason dominates.`);
    next.push(`Add Service month as a second grouping to see whether ${label(top)} is a recent change or a steady pattern.`);
  }

  if (spec.values.includes('pmpm')) next.push('Compare PMPM against the renewal assumption for each employer before the next stewardship meeting.');
  if (!watch.length) watch.push('No data-quality concerns detected in this view.');
  next.push('Schedule this report so the account team receives it automatically.');

  return [
    '## Summary', summary, '',
    '## Key findings', ...findings.map((f) => `- ${f}`), '',
    '## Watch items', ...watch.map((w) => `- ${w}`), '',
    '## Recommended next steps', ...next.map((n) => `- ${n}`),
  ].join('\n');
}

function avg(xs: number[]): number {
  return xs.length ? xs.reduce((s, v) => s + v, 0) / xs.length : 0;
}
