// Scheduling rules for report delivery. Pure functions so they can be unit tested
// and shared by the in-browser scheduler and the Node delivery script.
export type Frequency = 'daily' | 'weekly' | 'monthly';

export interface Schedule {
  id: string;
  reportId: string;
  frequency: Frequency;
  hour: number; // 0-23, local time
  minute: number;
  weekday?: number; // 0=Sun..6=Sat, for weekly
  dayOfMonth?: number; // 1-28, for monthly
  recipients: string[];
  format: 'html' | 'csv';
  includeAnalysis: boolean;
  enabled: boolean;
  createdAt: string; // ISO
  lastRunAt?: string; // ISO
}

/** Next run strictly after `after`. */
export function nextRun(s: Schedule, after: Date): Date {
  const d = new Date(after.getTime());
  d.setSeconds(0, 0);
  const candidate = new Date(d);
  candidate.setHours(s.hour, s.minute, 0, 0);

  if (s.frequency === 'daily') {
    if (candidate <= after) candidate.setDate(candidate.getDate() + 1);
    return candidate;
  }
  if (s.frequency === 'weekly') {
    const wd = s.weekday ?? 1;
    let delta = (wd - candidate.getDay() + 7) % 7;
    candidate.setDate(candidate.getDate() + delta);
    if (candidate <= after) candidate.setDate(candidate.getDate() + 7);
    return candidate;
  }
  // monthly
  const dom = Math.min(Math.max(s.dayOfMonth ?? 1, 1), 28);
  candidate.setDate(dom);
  if (candidate <= after) {
    candidate.setDate(1);
    candidate.setMonth(candidate.getMonth() + 1);
    candidate.setDate(dom);
  }
  return candidate;
}

/**
 * A schedule is due when its next run after the last run (or creation) is at or
 * before `now`. Missed runs collapse into one catch-up delivery rather than a burst.
 */
export function isDue(s: Schedule, now: Date): boolean {
  if (!s.enabled) return false;
  const from = new Date(s.lastRunAt ?? s.createdAt);
  return nextRun(s, from) <= now;
}

const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

export function describe(s: Schedule): string {
  const t = `${String(s.hour).padStart(2, '0')}:${String(s.minute).padStart(2, '0')}`;
  if (s.frequency === 'daily') return `Daily at ${t}`;
  if (s.frequency === 'weekly') return `Weekly on ${WEEKDAYS[s.weekday ?? 1]} at ${t}`;
  return `Monthly on day ${s.dayOfMonth ?? 1} at ${t}`;
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
export function parseRecipients(raw: string): { ok: string[]; bad: string[] } {
  const parts = raw.split(/[,;\s]+/).map((x) => x.trim()).filter(Boolean);
  return { ok: parts.filter((p) => EMAIL.test(p)), bad: parts.filter((p) => !EMAIL.test(p)) };
}
