import { DndContext, DragOverlay, KeyboardSensor, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from '@dnd-kit/core';
import { useMemo, useState } from 'react';
import type { Dataset } from '../lib/data.ts';
import { distinctValues, runReport, toCsv, type ChartKind, type ReportSpec } from '../lib/engine.ts';
import { DIMENSIONS, MEASURES, dimLabel, measureDef, type DimensionId, type MeasureId } from '../lib/fields.ts';
import { uid } from '../lib/store.ts';
import { AnalysisPanel } from './AnalysisPanel.tsx';
import { ReportChart, ResultTable } from './ReportChart.tsx';

type Zone = 'rows' | 'values' | 'filters';

interface Props {
  ds: Dataset;
  reports: ReportSpec[];
  setReports: (fn: (r: ReportSpec[]) => ReportSpec[]) => void;
  apiKey: string;
  model: string;
  onSchedule: (reportId: string) => void;
}

const BLANK: ReportSpec = { id: '', name: 'Untitled report', rows: [], values: [], filters: [], chart: 'bar' };

export function Builder({ ds, reports, setReports, apiKey, model, onSchedule }: Props) {
  const [spec, setSpec] = useState<ReportSpec>(() => reports[0] ?? { ...BLANK, id: uid('r') });
  const [dragging, setDragging] = useState<string | null>(null);
  const [notice, setNotice] = useState('');
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4 } }), useSensor(KeyboardSensor));
  const result = useMemo(() => runReport(ds, spec), [ds, spec]);
  const saved = reports.find((r) => r.id === spec.id);
  const dirty = !saved || JSON.stringify(saved) !== JSON.stringify(spec);

  const flash = (m: string) => { setNotice(m); window.setTimeout(() => setNotice(''), 2500); };

  const add = (field: string, zone: Zone) => {
    const [kind, id] = field.split(':') as ['dim' | 'measure', string];
    setSpec((s) => {
      if (zone === 'values') {
        if (kind !== 'measure') { flash('Values take measures (the green fields).'); return s; }
        if (s.values.includes(id as MeasureId)) return s;
        return { ...s, values: [...s.values, id as MeasureId] };
      }
      if (kind !== 'dim') { flash(`${zone === 'rows' ? 'Group by' : 'Filters'} take dimensions (the blue fields).`); return s; }
      if (zone === 'rows') {
        if (s.rows.includes(id as DimensionId)) return s;
        if (s.rows.length >= 2) { flash('Group by holds at most two dimensions.'); return s; }
        return { ...s, rows: [...s.rows, id as DimensionId] };
      }
      if (s.filters.some((f) => f.field === id)) return s;
      return { ...s, filters: [...s.filters, { field: id as DimensionId, values: [] }] };
    });
  };

  const onDragEnd = (e: DragEndEvent) => {
    setDragging(null);
    if (e.over) add(String(e.active.id), e.over.id as Zone);
  };

  const quickAdd = (field: string) => add(field, field.startsWith('dim:') ? 'rows' : 'values');

  const save = (asNew = false) => {
    const toSave = asNew || !spec.id ? { ...spec, id: uid('r'), name: asNew ? `${spec.name} (copy)` : spec.name } : spec;
    setReports((rs) => (rs.some((r) => r.id === toSave.id) ? rs.map((r) => (r.id === toSave.id ? toSave : r)) : [...rs, toSave]));
    setSpec(toSave);
    flash('Report saved.');
  };

  const remove = () => {
    if (!saved) return;
    setReports((rs) => rs.filter((r) => r.id !== spec.id));
    setSpec({ ...BLANK, id: uid('r') });
  };

  const download = () => {
    const blob = new Blob([toCsv(runReport(ds, { ...spec, limit: undefined }), (c) => measureDef(c)?.label ?? dimLabel(c))], { type: 'text/csv' });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `${spec.name.replace(/[^\w-]+/g, '_')}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  return (
    <DndContext sensors={sensors} onDragStart={(e) => setDragging(String(e.active.id))} onDragEnd={onDragEnd} onDragCancel={() => setDragging(null)}>
      <div className="builder">
        <aside className="palette card">
          <label className="field-label">Saved reports</label>
          <select value={saved ? spec.id : ''} onChange={(e) => { const r = reports.find((x) => x.id === e.target.value); if (r) setSpec(r); }}>
            {!saved && <option value="">— unsaved —</option>}
            {reports.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
          <button className="ghost full" onClick={() => setSpec({ ...BLANK, id: uid('r') })}>+ New blank report</button>

          <h4>Dimensions</h4>
          <p className="muted small">Drag to Group by or Filters. Click to group by.</p>
          <div className="chips">
            {DIMENSIONS.map((d) => <FieldChip key={d.id} id={`dim:${d.id}`} label={d.label} kind="dim" onClick={quickAdd} />)}
          </div>
          <h4>Measures</h4>
          <p className="muted small">Drag to Values. Click to add.</p>
          <div className="chips">
            {MEASURES.map((m) => <FieldChip key={m.id} id={`measure:${m.id}`} label={m.label} kind="measure" title={m.help} onClick={quickAdd} />)}
          </div>
        </aside>

        <div className="canvas">
          <div className="card">
            <div className="row gap wrap between">
              <input className="title-input" value={spec.name} onChange={(e) => setSpec({ ...spec, name: e.target.value })} aria-label="Report name" />
              <div className="row gap wrap">
                <button className="primary" onClick={() => save()} disabled={!dirty || !spec.values.length}>{saved ? 'Save' : 'Save report'}</button>
                {saved && <button onClick={() => save(true)}>Save as copy</button>}
                <button onClick={download} disabled={!spec.values.length}>Export CSV</button>
                <button onClick={() => (saved && !dirty ? onSchedule(spec.id) : flash('Save the report first, then schedule it.'))}>Schedule…</button>
                {saved && <button className="ghost danger" onClick={remove}>Delete</button>}
              </div>
            </div>
            {notice && <p className="notice">{notice}</p>}

            <div className="zones">
              <DropZone id="rows" title="Group by" hint="Drop up to 2 dimensions">
                {spec.rows.map((d) => <Pill key={d} kind="dim" label={dimLabel(d)} onRemove={() => setSpec({ ...spec, rows: spec.rows.filter((x) => x !== d) })} />)}
              </DropZone>
              <DropZone id="values" title="Values" hint="Drop measures">
                {spec.values.map((m) => <Pill key={m} kind="measure" label={measureDef(m)!.label} onRemove={() => setSpec({ ...spec, values: spec.values.filter((x) => x !== m) })} />)}
              </DropZone>
              <DropZone id="filters" title="Filters" hint="Drop dimensions to filter">
                {spec.filters.map((f) => (
                  <FilterPill key={f.field} field={f.field} values={f.values} options={distinctValues(ds, f.field)}
                    onChange={(values) => setSpec({ ...spec, filters: spec.filters.map((x) => (x.field === f.field ? { ...x, values } : x)) })}
                    onRemove={() => setSpec({ ...spec, filters: spec.filters.filter((x) => x.field !== f.field) })} />
                ))}
              </DropZone>
            </div>

            <div className="row gap wrap chart-kinds" role="radiogroup" aria-label="Visualization">
              {(['bar', 'stacked', 'line', 'pie', 'table'] as ChartKind[]).map((k) => (
                <button key={k} role="radio" aria-checked={spec.chart === k} className={spec.chart === k ? 'seg on' : 'seg'} onClick={() => setSpec({ ...spec, chart: k })}>{k[0].toUpperCase() + k.slice(1)}</button>
              ))}
              <span className="muted small">{result.claimsScanned.toLocaleString('en-US')} claims · {result.rows.length} rows</span>
            </div>
          </div>

          {!spec.values.length ? (
            <div className="card empty">Drag a measure such as <b>Total paid</b> into Values to start. Add a dimension such as <b>Employer</b> to Group by to split it.</div>
          ) : (
            <>
              {spec.chart !== 'table' && spec.rows.length > 0 && (
                <div className="card">
                  <h3 className="chart-title">{measureDef(spec.values[0])!.label} by {spec.rows.map(dimLabel).join(' and ')}</h3>
                  {spec.values.length > 1 && <p className="muted small">The chart plots the first measure; the table shows all of them.</p>}
                  <ReportChart spec={spec} result={result} />
                </div>
              )}
              <div className="card"><ResultTable spec={spec} result={result} /></div>
              <AnalysisPanel spec={spec} result={result} apiKey={apiKey} model={model} />
            </>
          )}
        </div>
      </div>
      <DragOverlay>{dragging ? <span className={`chip ${dragging.startsWith('dim') ? 'chip-dim' : 'chip-measure'} lifted`}>{dragging.startsWith('dim') ? dimLabel(dragging.slice(4)) : measureDef(dragging.slice(8))?.label}</span> : null}</DragOverlay>
    </DndContext>
  );
}

function FieldChip({ id, label, kind, title, onClick }: { id: string; label: string; kind: 'dim' | 'measure'; title?: string; onClick: (id: string) => void }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id });
  return (
    <button ref={setNodeRef} {...listeners} {...attributes} title={title} className={`chip chip-${kind}${isDragging ? ' ghosted' : ''}`} onClick={() => onClick(id)}>
      <span className="grip" aria-hidden>⋮⋮</span>{label}
    </button>
  );
}

function DropZone({ id, title, hint, children }: { id: Zone; title: string; hint: string; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id });
  const empty = Array.isArray(children) ? children.length === 0 : !children;
  return (
    <div ref={setNodeRef} className={`zone${isOver ? ' over' : ''}`}>
      <div className="zone-title">{title}</div>
      <div className="zone-body">{empty ? <span className="muted small">{hint}</span> : children}</div>
    </div>
  );
}

function Pill({ label, kind, onRemove }: { label: string; kind: 'dim' | 'measure'; onRemove: () => void }) {
  return <span className={`chip chip-${kind} pill`}>{label}<button className="x" aria-label={`Remove ${label}`} onClick={onRemove}>×</button></span>;
}

function FilterPill({ field, values, options, onChange, onRemove }: { field: DimensionId; values: string[]; options: string[]; onChange: (v: string[]) => void; onRemove: () => void }) {
  const [open, setOpen] = useState(values.length === 0);
  const summary = values.length === 0 ? 'any' : values.length === 1 ? values[0] : `${values.length} selected`;
  return (
    <span className="filter-pill">
      <span className="chip chip-dim pill">
        <button className="linklike" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{dimLabel(field)}: <b>{summary}</b> ▾</button>
        <button className="x" aria-label={`Remove ${dimLabel(field)} filter`} onClick={onRemove}>×</button>
      </span>
      {open && (
        <div className="popover">
          <div className="row between"><button className="linklike small" onClick={() => onChange(options)}>All</button><button className="linklike small" onClick={() => onChange([])}>Clear</button><button className="linklike small" onClick={() => setOpen(false)}>Done</button></div>
          <div className="options">
            {options.map((o) => (
              <label key={o} className="opt">
                <input type="checkbox" checked={values.includes(o)} onChange={(e) => onChange(e.target.checked ? [...values, o] : values.filter((v) => v !== o))} />
                {o}
              </label>
            ))}
          </div>
        </div>
      )}
    </span>
  );
}
