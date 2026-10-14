const TIME_ZONE = 'Asia/Kolkata';

const dateTimeFormatter = new Intl.DateTimeFormat('en-US', {
  timeZone: TIME_ZONE,
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h12',
});

function parts(value: Date) {
  return Object.fromEntries(
    dateTimeFormatter
      .formatToParts(value)
      .map((part) => [part.type, part.value]),
  );
}

/** Only timezone-qualified timestamps may be labelled IST. */
export function formatIstTimestamp(
  value: string | number | null | undefined,
  fallback = '—',
) {
  if (value === null || value === undefined || value === '') return fallback;
  if (
    typeof value === 'string' &&
    (!/[T ]\d{2}:\d{2}/.test(value) || !/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value))
  )
    return fallback;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return fallback;
  const { day, month, year, hour, minute, dayPeriod } = parts(date);
  return `${day}/${month}/${year}, ${hour}:${minute} ${dayPeriod} IST`;
}

/** Date-only values are calendar dates, not instants. */
export function formatDateOnly(
  value: string | null | undefined,
  fallback = '—',
) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value ?? '');
  if (!match) return fallback;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const parsed = new Date(Date.UTC(year, month - 1, day));
  if (
    parsed.getUTCFullYear() !== year ||
    parsed.getUTCMonth() !== month - 1 ||
    parsed.getUTCDate() !== day
  )
    return fallback;
  return `${match[3]}/${match[2]}/${match[1]}`;
}
