import { describe, expect, it } from 'vitest';
import { describe as describeSchedule, isDue, nextRun, parseRecipients, type Schedule } from '../schedule.ts';

const base: Schedule = {
  id: 's', reportId: 'r', frequency: 'daily', hour: 8, minute: 0, recipients: [], format: 'html',
  includeAnalysis: false, enabled: true, createdAt: new Date(2026, 11, 10, 9, 0).toISOString(),
};

describe('nextRun', () => {
  it('daily rolls to tomorrow when today has passed', () => {
    expect(nextRun(base, new Date(2026, 11, 10, 9, 0))).toEqual(new Date(2026, 11, 11, 8, 0));
    expect(nextRun(base, new Date(2026, 11, 10, 7, 0))).toEqual(new Date(2026, 11, 10, 8, 0));
  });
  it('weekly lands on the requested weekday', () => {
    const s = { ...base, frequency: 'weekly' as const, weekday: 1 }; // Monday
    const n = nextRun(s, new Date(2026, 11, 10, 9, 0)); // Thursday
    expect(n.getDay()).toBe(1);
    expect(n).toEqual(new Date(2026, 11, 14, 8, 0));
  });
  it('monthly rolls into next month and over year end', () => {
    const s = { ...base, frequency: 'monthly' as const, dayOfMonth: 5 };
    expect(nextRun(s, new Date(2026, 11, 10, 9, 0))).toEqual(new Date(2027, 0, 5, 8, 0));
    expect(nextRun(s, new Date(2026, 11, 1, 9, 0))).toEqual(new Date(2026, 11, 5, 8, 0));
  });
});

describe('isDue', () => {
  it('is due once the next run passes and not after it ran', () => {
    expect(isDue(base, new Date(2026, 11, 11, 7, 59))).toBe(false);
    expect(isDue(base, new Date(2026, 11, 11, 8, 0))).toBe(true);
    expect(isDue({ ...base, lastRunAt: new Date(2026, 11, 11, 8, 0).toISOString() }, new Date(2026, 11, 11, 12, 0))).toBe(false);
  });
  it('collapses missed runs into a single catch-up', () => {
    const s = { ...base, lastRunAt: new Date(2026, 11, 1, 8, 0).toISOString() };
    expect(isDue(s, new Date(2026, 11, 10, 12, 0))).toBe(true);
  });
  it('never fires when disabled', () => {
    expect(isDue({ ...base, enabled: false }, new Date(2030, 0, 1))).toBe(false);
  });
});

describe('helpers', () => {
  it('describes schedules', () => {
    expect(describeSchedule({ ...base, frequency: 'weekly', weekday: 1 })).toBe('Weekly on Monday at 08:00');
  });
  it('validates recipients', () => {
    expect(parseRecipients('a@x.com, bad; b@y.org')).toEqual({ ok: ['a@x.com', 'b@y.org'], bad: ['bad'] });
  });
});
