import { useState } from 'react';
import type { Delivery } from '../lib/delivery.ts';

export function Outbox({ deliveries, clear }: { deliveries: Delivery[]; clear: () => void }) {
  const [openId, setOpenId] = useState<string | null>(deliveries[0]?.id ?? null);
  const open = deliveries.find((d) => d.id === openId) ?? deliveries[0];

  const downloadCsv = (d: Delivery) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([d.csv], { type: 'text/csv' }));
    a.download = `${d.reportName.replace(/[^\w-]+/g, '_')}_${d.deliveredAt.slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(a.href);
  };

  if (!deliveries.length) {
    return <div className="card empty">Nothing delivered yet. Create a schedule (the demo schedule fires in about two minutes) or press <b>Run now</b> on one.</div>;
  }
  return (
    <div className="outbox">
      <div className="card list">
        <div className="row between"><h3>Outbox</h3><button className="ghost small" onClick={clear}>Clear</button></div>
        {deliveries.map((d) => (
          <button key={d.id} className={`mail${open?.id === d.id ? ' on' : ''}`} onClick={() => setOpenId(d.id)}>
            <div className="mail-subj">{d.subject}</div>
            <div className="muted small">To {d.recipients.join(', ')}</div>
            <div className="muted small">{new Date(d.deliveredAt).toLocaleString('en-US', { dateStyle: 'medium', timeStyle: 'short' })} · {d.trigger === 'schedule' ? 'scheduled' : 'manual'} · {d.rowCount} rows{d.analysisSource !== 'none' ? ` · ${d.analysisSource === 'claude' ? 'Claude' : 'demo'} analysis` : ''}</div>
          </button>
        ))}
      </div>
      {open && (
        <div className="card preview">
          <div className="row between wrap gap">
            <div>
              <div className="muted small">Subject</div><b>{open.subject}</b>
              <div className="muted small">To: {open.recipients.join(', ')} · Attachment: {open.reportName.replace(/[^\w-]+/g, '_')}.csv</div>
            </div>
            <button onClick={() => downloadCsv(open)}>Download CSV attachment</button>
          </div>
          {open.format === 'html' ? (
            <iframe title="Email preview" sandbox="" srcDoc={open.html} className="email-frame" />
          ) : <pre className="prompt">{open.csv.split('\n').slice(0, 30).join('\n')}</pre>}
        </div>
      )}
    </div>
  );
}
