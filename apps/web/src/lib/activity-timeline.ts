/** UTC interval contract. An absent interval is UNKNOWN, never idle or break. */
export type ActivityState =
  'ACTIVE' | 'IDLE' | 'LOCKED' | 'BREAK' | 'OFFLINE' | 'UNKNOWN';
export type ActivityInterval = {
  id: string;
  state: ActivityState;
  started_at: string;
  ended_at: string;
  detail?: string | null;
};
export type EmployeeActivity = {
  employee_id: string;
  date: string;
  time_zone: 'UTC';
  collection_status: 'not_implemented' | 'available';
  system_boot_at: string | null;
  session_login_at: string | null;
  first_activity_at: string | null;
  last_activity_at: string | null;
  intervals: ActivityInterval[];
};
export type TimelineSegment = {
  state: ActivityState;
  start: number;
  end: number;
  conflict: boolean;
};

const states: ActivityState[] = [
  'ACTIVE',
  'IDLE',
  'LOCKED',
  'BREAK',
  'OFFLINE',
  'UNKNOWN',
];

/** Clips to one UTC day, deduplicates identical observations, marks conflicts UNKNOWN. */
export function calculateTimeline(intervals: ActivityInterval[], date: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) throw new Error('Invalid UTC date');
  const dayStart = Date.parse(`${date}T00:00:00.000Z`);
  if (
    !Number.isFinite(dayStart) ||
    new Date(dayStart).toISOString().slice(0, 10) !== date
  )
    throw new Error('Invalid UTC date');
  const dayEnd = dayStart + 86_400_000;
  const valid = intervals
    .map((item) => ({
      state: item.state,
      start: Math.max(Date.parse(item.started_at), dayStart),
      end: Math.min(Date.parse(item.ended_at), dayEnd),
      aware:
        /(?:Z|[+-]\d{2}:\d{2})$/i.test(item.started_at) &&
        /(?:Z|[+-]\d{2}:\d{2})$/i.test(item.ended_at),
    }))
    .filter(
      (item) =>
        item.aware &&
        states.includes(item.state) &&
        Number.isFinite(item.start) &&
        Number.isFinite(item.end) &&
        item.end > item.start,
    );
  const boundaries = [
    ...new Set(valid.flatMap((item) => [item.start, item.end])),
  ].sort((a, b) => a - b);
  const segments: TimelineSegment[] = [];
  for (let index = 0; index < boundaries.length - 1; index++) {
    const start = boundaries[index];
    const end = boundaries[index + 1];
    const covering = new Set(
      valid
        .filter((item) => item.start < end && item.end > start)
        .map((item) => item.state),
    );
    const conflict = covering.size > 1;
    const state = covering.size === 1 ? [...covering][0] : 'UNKNOWN';
    const previous = segments.at(-1);
    if (
      previous?.state === state &&
      previous.conflict === conflict &&
      previous.end === start
    )
      previous.end = end;
    else segments.push({ state, start, end, conflict });
  }
  const durationMs = Object.fromEntries(
    states.map((state) => [state, 0]),
  ) as Record<ActivityState, number>;
  for (const segment of segments)
    durationMs[segment.state] += segment.end - segment.start;
  return {
    segments,
    durationMs,
    observedMs: durationMs.ACTIVE + durationMs.IDLE + durationMs.BREAK,
    first: boundaries[0] ?? null,
    last: boundaries.at(-1) ?? null,
  };
}

/** Deterministic, in-memory preview; never sent to the API or stored. */
export function sampleActivity(
  employeeId: string,
  date: string,
): EmployeeActivity {
  const stamp = (time: string) => `${date}T${time}:00Z`;
  const row = (
    id: string,
    state: ActivityState,
    start: string,
    end: string,
  ): ActivityInterval => ({
    id,
    state,
    started_at: stamp(start),
    ended_at: stamp(end),
  });
  return {
    employee_id: employeeId,
    date,
    time_zone: 'UTC',
    collection_status: 'not_implemented',
    system_boot_at: stamp('09:05'),
    session_login_at: stamp('09:12'),
    first_activity_at: stamp('09:20'),
    last_activity_at: stamp('13:00'),
    intervals: [
      row('sample-1', 'ACTIVE', '09:20', '10:00'),
      row('sample-2', 'IDLE', '10:00', '10:10'),
      row('sample-3', 'ACTIVE', '10:10', '11:00'),
      row('sample-4', 'BREAK', '11:00', '11:20'),
      row('sample-5', 'ACTIVE', '11:20', '12:00'),
      row('sample-6', 'OFFLINE', '12:00', '12:30'),
      row('sample-7', 'ACTIVE', '12:30', '13:00'),
    ],
  };
}
