import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Builder } from './components/Builder.tsx';
import { Dashboard } from './components/Dashboard.tsx';
import { Outbox } from './components/Outbox.tsx';
import { Schedules } from './components/Schedules.tsx';
import { Settings } from './components/Settings.tsx';
import { SYSTEM_PROMPT, buildUserPrompt, demoAnalysis } from './lib/analysis.ts';
import { DEFAULT_MODEL, analyzeWithClaude } from './lib/claude.ts';
import { getDataset } from './lib/data.ts';
import { buildDelivery, type Delivery } from './lib/delivery.ts';
import { runReport, type ReportSpec } from './lib/engine.ts';
import { PRESET_REPORTS } from './lib/presets.ts';
import { isDue, type Schedule } from './lib/schedule.ts';
import { usePersistent } from './lib/store.ts';

type Tab = 'dashboard' | 'builder' | 'schedules' | 'outbox' | 'settings';
const TABS: { id: Tab; label: string }[] = [
  { id: 'dashboard', label: 'Dashboard' },
  { id: 'builder', label: 'Report builder' },
  { id: 'schedules', label: 'Schedules' },
  { id: 'outbox', label: 'Outbox' },
  { id: 'settings', label: 'Settings' },
];

export default function App() {
  const ds = useMemo(() => getDataset(), []);
  const [tab, setTab] = useState<Tab>(() => (TABS.find((t) => `#${t.id}` === window.location.hash)?.id ?? 'dashboard'));
  const [reports, setReports] = usePersistent<ReportSpec[]>('riq.reports', PRESET_REPORTS);
  const [schedules, setSchedules] = usePersistent<Schedule[]>('riq.schedules', []);
  const [deliveries, setDeliveries] = usePersistent<Delivery[]>('riq.outbox', []);
  const [apiKey, setApiKey] = usePersistent<string>('riq.key', '', 'session');
  const [model, setModel] = usePersistent<string>('riq.model', DEFAULT_MODEL);
  const [scheduleFor, setScheduleFor] = useState<string | undefined>();
  const [now, setNow] = useState(() => new Date());
  const [toast, setToast] = useState('');
  const inFlight = useRef(new Set<string>());

  useEffect(() => { window.location.hash = tab; }, [tab]);

  const deliver = useCallback(async (s: Schedule, trigger: Delivery['trigger']) => {
    const spec = reports.find((r) => r.id === s.reportId);
    if (!spec || inFlight.current.has(s.id)) return;
    inFlight.current.add(s.id);
    try {
      let analysis = '';
      let source: Delivery['analysisSource'] = 'none';
      if (s.includeAnalysis) {
        const result = runReport(ds, spec);
        if (apiKey) {
          try {
            analysis = await analyzeWithClaude({ apiKey, model, system: SYSTEM_PROMPT, prompt: buildUserPrompt(spec, result), onText: () => {} });
            source = 'claude';
          } catch {
            analysis = `${demoAnalysis(spec, result)}\n\n*Claude was unavailable for this run, so the rule-based analysis was used.*`;
            source = 'demo';
          }
        } else {
          analysis = demoAnalysis(spec, result);
          source = 'demo';
        }
      }
      const d = buildDelivery(ds, spec, { schedule: s, recipients: s.recipients, format: s.format, analysis, analysisSource: source, trigger });
      setDeliveries((xs) => [d, ...xs].slice(0, 40)); // cap to stay inside localStorage limits
      setSchedules((xs) => xs.map((x) => (x.id === s.id ? { ...x, lastRunAt: new Date().toISOString() } : x)));
      setToast(`Delivered "${spec.name}" to ${s.recipients.length} recipient(s). See Outbox.`);
      window.setTimeout(() => setToast(''), 4000);
    } finally {
      inFlight.current.delete(s.id);
    }
  }, [reports, ds, apiKey, model, setDeliveries, setSchedules]);

  // The in-browser scheduler: checks every 15 s and on load (which catches up missed runs).
  useEffect(() => {
    const tick = () => {
      const t = new Date();
      setNow(t);
      for (const s of schedules) if (isDue(s, t)) void deliver(s, 'schedule');
    };
    tick();
    const h = window.setInterval(tick, 15000);
    return () => window.clearInterval(h);
  }, [schedules, deliver]);

  const reset = () => {
    setReports(PRESET_REPORTS); setSchedules([]); setDeliveries([]);
  };

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <span className="logo" aria-hidden>▦</span>
          <div>
            <div className="brand-name">ReportIQ</div>
            <div className="muted small">Self-service reporting for TPA claims data · synthetic demo data</div>
          </div>
        </div>
        <nav className="tabs" role="tablist">
          {TABS.map((t) => (
            <button key={t.id} role="tab" aria-selected={tab === t.id} className={tab === t.id ? 'tab on' : 'tab'} onClick={() => setTab(t.id)}>
              {t.label}{t.id === 'outbox' && deliveries.length > 0 && <span className="count">{deliveries.length}</span>}
            </button>
          ))}
        </nav>
        <button className={`badge ${apiKey ? 'badge-ai' : 'badge-demo'} clickable`} onClick={() => setTab('settings')}>
          {apiKey ? `Claude · ${model}` : 'Demo mode (no API key)'}
        </button>
      </header>

      <main>
        {tab === 'dashboard' && <Dashboard ds={ds} apiKey={apiKey} model={model} />}
        {tab === 'builder' && <Builder ds={ds} reports={reports} setReports={setReports} apiKey={apiKey} model={model} onSchedule={(id) => { setScheduleFor(id); setTab('schedules'); }} />}
        {tab === 'schedules' && <Schedules key={scheduleFor} reports={reports} schedules={schedules} setSchedules={setSchedules} runNow={(s) => deliver(s, 'manual')} initialReportId={scheduleFor} now={now} />}
        {tab === 'outbox' && <Outbox deliveries={deliveries} clear={() => setDeliveries([])} />}
        {tab === 'settings' && <Settings apiKey={apiKey} setApiKey={setApiKey} model={model} setModel={setModel} reset={reset} />}
      </main>

      {toast && <div className="toast" role="status">{toast}</div>}
      <footer className="muted small">ReportIQ is a portfolio prototype. All employers, members and claims are fictional and generated in your browser. <a href="https://github.com/atomode/portfolio/tree/main/reportiq">Source on GitHub</a></footer>
    </div>
  );
}
