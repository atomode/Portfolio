// Renders a report into a deliverable (email-ready HTML or CSV attachment).
import { runReport, toCsv, type ReportSpec } from './engine.ts';
import type { Dataset } from './data.ts';
import { dimLabel, formatValue, measureDef } from './fields.ts';
import { escapeHtml, markdownToHtml } from './markdown.ts';
import type { Schedule } from './schedule.ts';

export interface Delivery {
  id: string;
  scheduleId: string | null;
  reportId: string;
  reportName: string;
  deliveredAt: string;
  recipients: string[];
  format: 'html' | 'csv';
  subject: string;
  html: string;
  csv: string;
  analysis: string;
  analysisSource: 'claude' | 'demo' | 'none';
  trigger: 'schedule' | 'manual' | 'cli';
  rowCount: number;
}

const label = (c: string) => measureDef(c)?.label ?? dimLabel(c);

export function renderEmailHtml(spec: ReportSpec, rows: Record<string, string | number>[], columns: string[], analysisMd: string, when: Date): string {
  const th = columns.map((c) => `<th style="text-align:left;padding:6px 10px;border-bottom:2px solid #d0d7de;font:600 12px system-ui">${escapeHtml(label(c))}</th>`).join('');
  const trs = rows.slice(0, 50).map((r, i) => {
    const tds = columns.map((c) => {
      const def = measureDef(c);
      const v = def ? formatValue(r[c] as number, def.format) : String(r[c]);
      return `<td style="padding:5px 10px;border-bottom:1px solid #eaeef2;font:13px system-ui;${def ? 'text-align:right;' : ''}">${escapeHtml(v)}</td>`;
    }).join('');
    return `<tr style="background:${i % 2 ? '#f6f8fa' : '#fff'}">${tds}</tr>`;
  }).join('');
  const more = rows.length > 50 ? `<p style="font:12px system-ui;color:#57606a">Showing 50 of ${rows.length} rows. The full table is attached as CSV.</p>` : '';
  const analysis = analysisMd ? `<div style="font:14px/1.5 system-ui;color:#1f2328;margin:16px 0;padding:12px 16px;background:#f6f8fa;border-left:4px solid #6b4eff">${markdownToHtml(analysisMd)}</div>` : '';
  return `<style>h3{font-size:15px;margin:12px 0 4px}p{margin:4px 0}ul{margin:4px 0;padding-left:20px}</style>
<div style="max-width:760px;margin:0 auto;font-family:system-ui">
<p style="font:600 12px system-ui;color:#6b4eff;letter-spacing:.06em;text-transform:uppercase;margin:0">ReportIQ scheduled report</p>
<h1 style="font:600 22px system-ui;margin:4px 0 2px">${escapeHtml(spec.name)}</h1>
<p style="font:13px system-ui;color:#57606a;margin:0 0 12px">Generated ${escapeHtml(when.toLocaleString('en-US'))} · synthetic demo data</p>
${analysis}
<table style="border-collapse:collapse;width:100%">${'<thead><tr>' + th + '</tr></thead>'}<tbody>${trs}</tbody></table>
${more}
</div>`;
}

export function buildDelivery(
  ds: Dataset,
  spec: ReportSpec,
  opts: { schedule?: Schedule; recipients: string[]; format: 'html' | 'csv'; analysis: string; analysisSource: Delivery['analysisSource']; trigger: Delivery['trigger']; now?: Date },
): Delivery {
  const now = opts.now ?? new Date();
  const result = runReport(ds, { ...spec, limit: undefined });
  const csv = toCsv(result, label);
  const html = renderEmailHtml(spec, result.rows, result.columns, opts.analysis, now);
  return {
    id: `d_${now.getTime().toString(36)}_${Math.random().toString(36).slice(2, 7)}`,
    scheduleId: opts.schedule?.id ?? null,
    reportId: spec.id,
    reportName: spec.name,
    deliveredAt: now.toISOString(),
    recipients: opts.recipients,
    format: opts.format,
    subject: `[ReportIQ] ${spec.name} · ${now.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })}`,
    html,
    csv,
    analysis: opts.analysis,
    analysisSource: opts.analysisSource,
    trigger: opts.trigger,
    rowCount: result.rows.length,
  };
}
