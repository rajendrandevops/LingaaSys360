import type { api } from './api/client';

export type DashboardSummary = Awaited<
  ReturnType<typeof api.monitoringSummary>
>;

const countFields = [
  'managed_devices',
  'online_devices',
  'offline_devices',
  'stale_devices',
  'never_connected_devices',
  'assigned_devices',
  'unassigned_devices',
  'employees',
  'departments',
  'open_alerts',
  'usage_observations',
] as const;

/** Reject incomplete responses rather than rendering missing counts as zero or restricted. */
export function validateDashboardSummary(value: unknown): DashboardSummary {
  const message =
    'The server returned an incomplete or inconsistent dashboard summary.';
  if (!value || typeof value !== 'object') throw new Error(message);
  const data = value as DashboardSummary;
  if (
    countFields.some(
      (key) => !Number.isSafeInteger(data[key]) || data[key] < 0,
    ) ||
    typeof data.as_of !== 'string' ||
    !Number.isFinite(Date.parse(data.as_of)) ||
    typeof data.telemetry_available !== 'boolean' ||
    data.agent_collection !== 'not_implemented' ||
    data.online_devices + data.offline_devices !== data.managed_devices ||
    data.assigned_devices + data.unassigned_devices !== data.managed_devices ||
    data.stale_devices + data.never_connected_devices > data.offline_devices
  ) {
    throw new Error(message);
  }
  return data;
}

/** Follow the existing server's inclusive UTC date-filter contract. */
export function dashboardRangeError(
  from: string,
  through: string,
): string | null {
  if (through === '9999-12-31') return 'Choose an end date before 9999-12-31.';
  if (!from || !through) return null;
  const days = (Date.parse(through) - Date.parse(from)) / 86_400_000;
  if (!Number.isFinite(days) || days < 0)
    return 'Choose an end date on or after the start date.';
  return days > 366 ? 'Choose a date range of at most 366 days.' : null;
}

export function dashboardDeviceShare(count: number, total: number): string {
  return total === 0
    ? 'No managed devices'
    : `${Math.round((count / total) * 100)}% of managed devices`;
}
