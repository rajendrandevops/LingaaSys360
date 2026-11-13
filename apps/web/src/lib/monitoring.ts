import { ApiError, apiErrorMessage } from './api/client';
import type { AttendanceWrite, MonitoringPageId } from './api/monitoring';

export const uuidPattern =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
function validDate(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return (
    Number.isFinite(date.valueOf()) && date.toISOString().slice(0, 10) === value
  );
}
export function initialMonitoringRange(now = new Date()) {
  const date = now.toISOString().slice(0, 10);
  return {
    date_from: new Date(Date.parse(`${date}T00:00:00Z`) - 6 * 86400000)
      .toISOString()
      .slice(0, 10),
    date_to: date,
  };
}
export function rangeError(start: string, end: string, attendance = false) {
  if (!validDate(start) || !validDate(end)) return 'Choose valid dates.';
  const days = (Date.parse(end) - Date.parse(start)) / 86400000 + 1;
  return !Number.isFinite(days) || days < 1 || days > (attendance ? 366 : 31)
    ? `Choose an ordered range of at most ${attendance ? 366 : 31} dates.`
    : '';
}
/** Live View states from which a same-device/same-purpose submission must open a new request. */
export const terminalLiveStates = new Set([
  'ended',
  'denied',
  'expired',
  'failed',
]);
/**
 * Decide whether an explicit new Live View request needs a fresh request UUID.
 * A matching key with a terminal session state is a deliberate new request;
 * network retries of a pending submission reuse the existing UUID.
 */
export function shouldRegenerateRequestId(
  currentKey: string,
  nextKey: string,
  sessionState?: string | null,
) {
  if (currentKey !== nextKey) return true;
  return sessionState ? terminalLiveStates.has(sessionState) : false;
}
export function monitoringError(reason: unknown) {
  if (reason instanceof ApiError) {
    if (reason.code === 'fresh_mfa_required')
      return 'Verify your identity again: sign out, sign in with MFA, then retry this action.';
    if (
      reason.code === 'fresh_authentication_required' ||
      reason.code === 'fresh_auth_required' ||
      reason.code === 'recent_authentication_required'
    )
      return 'Verify your identity again: sign out, sign in and complete the required verification, then retry this action.';
    if (reason.code === 'migration_required')
      return 'Monitoring requires an approved database migration. No records have been loaded.';
    if (reason.code === 'capability_unavailable')
      return 'Monitoring is disabled or this capability is not implemented. No operation was completed.';
    if (reason.status === 401)
      return 'Your session has expired or changed. Sign in again.';
    if (reason.status === 403)
      return reason.code === 'read_authorization_required'
        ? 'Read authorization expired or is unavailable. Refresh to request authorization again.'
        : 'Permission denied. This action is restricted.';
    if (reason.status === 404)
      return 'This record or monitoring endpoint is unavailable in your authorized scope.';
    if (reason.status === 409)
      return `${apiErrorMessage(reason)} Refresh the record before retrying.`;
    if (reason.status === 422) return apiErrorMessage(reason);
  }
  return apiErrorMessage(reason);
}
export function monitoringPermission(page: MonitoringPageId) {
  return page === 'apps-urls'
    ? 'apps_urls:view'
    : page === 'live-view'
      ? 'devices:view'
      : `${page}:view`;
}
export function timestamp(value: string | null) {
  if (!value) return 'Not recorded';
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? 'Invalid timestamp'
    : `${date
        .toISOString()
        .replace('T', ' ')
        .replace(/(?:\.000)?Z$/, '')} UTC`;
}
export function duration(seconds: number) {
  if (!Number.isFinite(seconds) || seconds < 0) return 'Unavailable';
  return `${Math.floor(seconds / 3600)}h ${Math.floor((seconds % 3600) / 60)}m ${Math.floor(seconds % 60)}s`;
}
export function attendanceValidation(value: AttendanceWrite) {
  if (!uuidPattern.test(value.employee_id))
    return 'Choose an employee or enter a valid employee UUID.';
  if (!validDate(value.work_date)) return 'Choose a valid work date.';
  try {
    new Intl.DateTimeFormat('en', { timeZone: value.time_zone }).format();
  } catch {
    return 'Enter a valid IANA time zone.';
  }
  if (
    value.correction_reason.trim().length < 5 ||
    value.correction_reason.trim().length > 500
  )
    return 'Enter a reason of 5 to 500 characters.';
  const validTime = (v: string | null) =>
    v && /(Z|[+-]\d{2}:\d{2})$/i.test(v) && Number.isFinite(Date.parse(v));
  if (
    value.status === 'present' &&
    (!validTime(value.clock_in_at) || !validTime(value.clock_out_at))
  )
    return 'Present requires clock-in and clock-out with a UTC offset or Z.';
  if (
    value.status === 'incomplete' &&
    (!validTime(value.clock_in_at) || value.clock_out_at)
  )
    return 'Incomplete requires clock-in with an offset, and no clock-out.';
  if (
    ['absent', 'leave'].includes(value.status) &&
    (value.clock_in_at || value.clock_out_at)
  )
    return 'Absent and leave cannot include clock times.';
  if (value.clock_in_at) {
    const parts = new Intl.DateTimeFormat('en', {
      timeZone: value.time_zone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(new Date(value.clock_in_at));
    const part = (key: string) => parts.find((p) => p.type === key)?.value;
    if (`${part('year')}-${part('month')}-${part('day')}` !== value.work_date)
      return 'Clock-in must match the work date in the specified time zone.';
  }
  if (value.clock_out_at && value.clock_in_at) {
    const elapsed =
      Date.parse(value.clock_out_at) - Date.parse(value.clock_in_at);
    if (!(elapsed > 0 && elapsed <= 36 * 3600000))
      return 'Clock-out must follow clock-in within 36 hours.';
  }
  return '';
}
