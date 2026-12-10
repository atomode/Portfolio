import { useState } from 'react';
import type { ReportSpec } from '../lib/engine.ts';
import { describe, nextRun, parseRecipients, type Frequency, type Schedule } from '../lib/schedule.ts';
import { uid } from '../lib/store.ts';

interface Props {
  reports: ReportSpec[];
  schedules: Schedule[];
  setSchedules: (fn: (s: Schedule[]) => Schedule[]) => void;
  runNow: (s: Schedule) => Promise<void>;
  initialReportId?: string;
  now: Date;
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

export function Schedules({ reports, schedules, setSchedules, runNow, initialReportId, now }: Props) {
  const soon = new Date(now.getTime() + 2 * 60 * 1000);
  const [reportId, setReportId] = useState(initialReportId ?? reports[0]?.id ?? '');
  const [frequency, setFrequency] = useState<Frequency>('weekly');
  const [time, setTime] = useState('08:00');
  const [weekday, setWeekday] = useState(1);
  const [dayOfMonth, setDayOfMonth] = useState(1);
  const [recipients, setRecipients] = useState('benefits-team@example.com');
  const [format, setFormat] = useState<'html' | 'csv'>('html');
  const [includeAnalysis, setIncludeAnalysis] = useState(true);
  const [error, setError] = useState('');
  const [running, setRunning] = useState<string | null>(null);

  const create = (demo = false) => {
    const { ok, bad } = parseRecipients(recipients);
    if (!reportId) return setError('Pick a report to schedule.');
    if (!ok.length || bad.length) return setError(bad.length ? `Not a valid email: ${bad.join(', ')}` : 'Add at least one recipient.');
    const [h, m] = (demo ? `${soon.getHours()}:${soon.getMinutes()}` : time).split(':').map(Number);
    const s: Schedule = {
      id: uid('s'), reportId, frequency: demo ? 'daily' : frequency, hour: h, minute: m, weekday, dayOfMonth,
      recipients: ok, format, includeAnalysis, enabled: true, createdAt: new Date().toISOString(),
    };
    setSchedules((xs) => [...xs, s]);
    setError('');
  };

  const exportConfig = () => {
    const used = new Set(schedules.map((x) => x.reportId));
    const json = JSON.stringify({ reports: reports.filter((r) => used.has(r.id)), schedules }, null, 2);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([json], { type: 'application/json' }));
    a.download = 'delivery.config.json';
    a.click();
    URL.revokeObjectURL(a.href);
  };

  const nameOf = (id: string) => reports.find((r) => r.id === id)?.name ?? '(deleted report)';

  return (
    <div className="stack">
      <div className="card">
        <h3>New schedule</h3>
        <p className="muted small">Deliveries render the report (and optionally an AI summary) into an email with a CSV attachment. In this static demo they land in the Outbox tab instead of a mail server; the scheduler runs while this page is open and catches up on missed runs when you return. The <code>npm run deliver</code> script runs the same engine from cron or CI.</p>
        <div className="form-grid">
          <label>Report
            <select value={reportId} onChange={(e) => setReportId(e.target.value)}>
              {reports.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          </label>
          <label>Frequency
            <select value={frequency} onChange={(e) => setFrequency(e.target.value as Frequency)}>
              <option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option>
            </select>
          </label>
          {frequency === 'weekly' && (
            <label>Day
              <select value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
            </label>
          )}
          {frequency === 'monthly' && (
            <label>Day of month
              <input type="number" min={1} max={28} value={dayOfMonth} onChange={(e) => setDayOfMonth(Number(e.target.value))} />
            </label>
          )}
          <label>Time (local)<input type="time" value={time} onChange={(e) => setTime(e.target.value)} /></label>
          <label className="span2">Recipients<input value={recipients} onChange={(e) => setRecipients(e.target.value)} placeholder="name@example.com, team@example.com" /></label>
          <label>Format
            <select value={format} onChange={(e) => setFormat(e.target.value as 'html' | 'csv')}><option value="html">HTML email + CSV</option><option value="csv">CSV only</option></select>
          </label>
          <label className="check"><input type="checkbox" checked={includeAnalysis} onChange={(e) => setIncludeAnalysis(e.target.checked)} /> Include AI analysis</label>
        </div>
        {error && <p className="error">{error}</p>}
        <div className="row gap">
          <button className="primary" onClick={() => create()}>Create schedule</button>
          <button onClick={() => create(true)} title="Creates a daily schedule whose first run is about two minutes from now">Create demo schedule (first run in ~2 min)</button>
        </div>
      </div>

      <div className="card">
        <div className="row between wrap gap">
          <h3>Active schedules</h3>
          <button className="ghost small" disabled={!schedules.length} onClick={exportConfig} title="Download the reports and schedules as JSON for the command-line delivery script">Export for CLI delivery</button>
        </div>
        {!schedules.length ? <p className="muted">No schedules yet.</p> : (
          <table className="data">
            <thead><tr><th>Report</th><th>When</th><th>Recipients</th><th>Next run</th><th>Last run</th><th /></tr></thead>
            <tbody>
              {schedules.map((s) => (
                <tr key={s.id} className={s.enabled ? '' : 'disabled'}>
                  <td>{nameOf(s.reportId)}<div className="muted small">{s.format === 'html' ? 'HTML + CSV' : 'CSV'}{s.includeAnalysis ? ' · AI analysis' : ''}</div></td>
                  <td>{describe(s)}</td>
                  <td className="small">{s.recipients.join(', ')}</td>
                  <td>{s.enabled ? nextRun(s, new Date(Math.max(now.getTime(), new Date(s.lastRunAt ?? s.createdAt).getTime()))).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) : 'Paused'}</td>
                  <td>{s.lastRunAt ? new Date(s.lastRunAt).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' }) : '—'}</td>
                  <td className="row gap nowrap">
                    <button disabled={running === s.id} onClick={async () => { setRunning(s.id); await runNow(s); setRunning(null); }}>{running === s.id ? 'Sending…' : 'Run now'}</button>
                    <button onClick={() => setSchedules((xs) => xs.map((x) => (x.id === s.id ? { ...x, enabled: !x.enabled } : x)))}>{s.enabled ? 'Pause' : 'Resume'}</button>
                    <button className="ghost danger" onClick={() => setSchedules((xs) => xs.filter((x) => x.id !== s.id))}>Delete</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
