import { describe, expect, it } from 'vitest';
import { generateDataset, getDataset } from '../data.ts';
import { memberMonths, runReport, toCsv, type ReportSpec } from '../engine.ts';
import { demoAnalysis, buildUserPrompt } from '../analysis.ts';

const ds = getDataset();
const spec = (p: Partial<ReportSpec>): ReportSpec => ({ id: 't', name: 'Test', rows: [], values: ['claimCount'], filters: [], chart: 'table', ...p });

describe('synthetic dataset', () => {
  it('is deterministic for a seed', () => {
    const a = generateDataset(7);
    const b = generateDataset(7);
    expect(a.claims.length).toBe(b.claims.length);
    expect(a.claims[123]).toEqual(b.claims[123]);
  });

  it('has a realistic size and 24 months', () => {
    expect(ds.months).toHaveLength(24);
    expect(ds.members.length).toBeGreaterThan(3000);
    expect(ds.claims.length).toBeGreaterThan(40000);
  });

  it('keeps money fields consistent', () => {
    for (const c of ds.claims.slice(0, 5000)) {
      expect(c.allowed).toBeLessThanOrEqual(c.billed);
      expect(c.paid).toBeLessThanOrEqual(c.allowed);
      if (c.status !== 'Paid') expect(c.paid).toBe(0);
    }
  });

  it('plants the Harbor Logistics specialty-drug story', () => {
    const r = runReport(ds, spec({ rows: ['quarter'], values: ['totalPaid'], filters: [{ field: 'employer', values: ['Harbor Logistics'] }, { field: 'category', values: ['Specialty Rx'] }] }));
    const byQ = Object.fromEntries(r.rows.map((x) => [x.quarter, x.totalPaid as number]));
    expect(byQ['2026-Q3']).toBeGreaterThan(byQ['2025-Q3'] * 2);
  });

  it('plants the out-of-network story at Summit Ridge Schools', () => {
    const r = runReport(ds, spec({ rows: ['employer'], values: ['oonShare'] }));
    expect(r.rows[0].employer).toBe('Summit Ridge Schools');
  });

  it('plants the prior-authorization denial spike', () => {
    const r = runReport(ds, spec({ rows: ['quarter'], values: ['claimCount'], filters: [{ field: 'denialReason', values: ['Missing prior authorization'] }] }));
    const byQ = Object.fromEntries(r.rows.map((x) => [x.quarter, x.claimCount as number]));
    expect(byQ['2026-Q3']).toBeGreaterThan(byQ['2026-Q1'] * 2);
  });
});

describe('report engine', () => {
  it('grand total equals the sum of groups', () => {
    const total = runReport(ds, spec({ values: ['totalPaid', 'claimCount'] })).rows[0];
    const byEr = runReport(ds, spec({ rows: ['employer'], values: ['totalPaid', 'claimCount'] })).rows;
    expect(byEr.reduce((s, r) => s + (r.claimCount as number), 0)).toBe(total.claimCount);
    expect(byEr.reduce((s, r) => s + (r.totalPaid as number), 0)).toBeCloseTo(total.totalPaid as number, 0);
  });

  it('applies filters', () => {
    const r = runReport(ds, spec({ rows: ['status'], filters: [{ field: 'status', values: ['Denied'] }] }));
    expect(r.rows).toHaveLength(1);
    expect(r.rows[0].status).toBe('Denied');
  });

  it('computes PMPM from enrollment member months', () => {
    const r = runReport(ds, spec({ values: ['pmpm', 'totalPaid'] })).rows[0];
    const mm = [...memberMonths(ds, [], []).values()].reduce((s, v) => s + v, 0);
    expect(r.pmpm).toBeCloseTo((r.totalPaid as number) / mm, 1);
    expect(r.pmpm).toBeGreaterThan(100);
    expect(r.pmpm).toBeLessThan(1500);
  });

  it('does not split the PMPM denominator by claim-level dimensions', () => {
    const rows = runReport(ds, spec({ rows: ['claimType'], values: ['pmpm'] })).rows;
    const total = runReport(ds, spec({ values: ['pmpm'] })).rows[0].pmpm as number;
    expect(rows.reduce((s, r) => s + (r.pmpm as number), 0)).toBeCloseTo(total, 0);
  });

  it('sorts time dimensions chronologically', () => {
    const r = runReport(ds, spec({ rows: ['serviceMonth'] }));
    expect(r.rows.map((x) => x.serviceMonth)).toEqual(ds.months);
  });

  it('exports CSV with quoting', () => {
    const csv = toCsv({ columns: ['a'], rows: [{ a: 'x, "y"' }], claimsScanned: 1, memberMonths: 0 }, (c) => c);
    expect(csv).toBe('a\n"x, ""y"""');
  });
});

describe('analysis', () => {
  it('demo analysis has all sections and real numbers', () => {
    const s = spec({ rows: ['employer'], values: ['pmpm', 'claimCount'] });
    const text = demoAnalysis(s, runReport(ds, s));
    for (const h of ['## Summary', '## Key findings', '## Watch items', '## Recommended next steps']) expect(text).toContain(h);
    expect(text).toMatch(/\$\d/);
  });

  it('demo analysis handles a time series', () => {
    const s = spec({ rows: ['serviceMonth'], values: ['totalPaid'] });
    expect(demoAnalysis(s, runReport(ds, s))).toMatch(/latest three complete months/);
  });

  it('prompt contains only aggregates', () => {
    const s = spec({ rows: ['employer'], values: ['totalPaid'] });
    const p = buildUserPrompt(s, runReport(ds, s));
    expect(p).toContain('Harbor Logistics');
    expect(p).not.toMatch(/C\d{6}/); // no claim ids
  });
});
