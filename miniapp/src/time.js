// Date helpers. The API stores UTC; the student sees their own timezone (users.timezone).
import { strings } from './strings';

function partsIn(timeZone, date) {
  const fmt = new Intl.DateTimeFormat('en-US', {
    timeZone,
    hourCycle: 'h23',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
  const parts = fmt.formatToParts(date);
  const get = (type) => Number(parts.find((p) => p.type === type)?.value ?? 0);
  return { year: get('year'), month: get('month'), day: get('day'), hour: get('hour'), minute: get('minute') };
}

const pad = (n) => String(n).padStart(2, '0');

/** 'YYYY-MM-DD' of an instant in the given timezone. These strings sort in date order. */
export function dateKey(timeZone, date) {
  const p = partsIn(timeZone, date);
  return `${p.year}-${pad(p.month)}-${pad(p.day)}`;
}

function addDays(key, days) {
  const [y, m, d] = key.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())}`;
}

/** Minutes the timezone is ahead of UTC at that instant (Phnom Penh: +420). */
function offsetMinutes(timeZone, date) {
  const p = partsIn(timeZone, date);
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute);
  return Math.round((asUtc - Math.floor(date.getTime() / 60000) * 60000) / 60000);
}

/** Form inputs ('2026-12-20', '23:59') in the student's timezone -> ISO UTC string. */
export function localInputsToIso(timeZone, date, time) {
  const [y, m, d] = date.split('-').map(Number);
  const [hh, mm] = (time || '23:59').split(':').map(Number);
  const guess = Date.UTC(y, m - 1, d, hh, mm);
  const first = guess - offsetMinutes(timeZone, new Date(guess)) * 60000;
  const exact = guess - offsetMinutes(timeZone, new Date(first)) * 60000; // handles DST edges
  return new Date(exact).toISOString();
}

/** ISO UTC string -> form inputs { date, time } in the student's timezone. */
export function isoToLocalInputs(timeZone, iso) {
  const p = partsIn(timeZone, new Date(iso));
  return { date: `${p.year}-${pad(p.month)}-${pad(p.day)}`, time: `${pad(p.hour)}:${pad(p.minute)}` };
}

/** Same rule as the backend: today = not done and due by the end of today (overdue included). */
export function tabOf(task, timeZone, now = new Date()) {
  if (task.status === 'done') return 'done';
  if (!task.due_at) return 'upcoming';
  return dateKey(timeZone, new Date(task.due_at)) <= dateKey(timeZone, now) ? 'today' : 'upcoming';
}

export function isOverdue(task, now = new Date()) {
  return task.status === 'todo' && !!task.due_at && new Date(task.due_at).getTime() < now.getTime();
}

export function isSameLocalDay(timeZone, iso, now = new Date()) {
  return !!iso && dateKey(timeZone, new Date(iso)) === dateKey(timeZone, now);
}

/** "Today, 23:59" / "Tomorrow, 11:30" / "Fri 19 Dec, 11:30" */
export function formatWhen(timeZone, iso, now = new Date()) {
  const date = new Date(iso);
  const time = new Intl.DateTimeFormat('en-GB', { timeZone, hour: '2-digit', minute: '2-digit' }).format(date);
  const key = dateKey(timeZone, date);
  const today = dateKey(timeZone, now);
  let day;
  if (key === today) day = strings.today;
  else if (key === addDays(today, 1)) day = strings.tomorrow;
  else if (key === addDays(today, -1)) day = strings.yesterday;
  else {
    const sameYear = key.slice(0, 4) === today.slice(0, 4);
    day = new Intl.DateTimeFormat('en-GB', {
      timeZone,
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      ...(sameYear ? {} : { year: 'numeric' }),
    }).format(date);
  }
  return `${day}, ${time}`;
}
