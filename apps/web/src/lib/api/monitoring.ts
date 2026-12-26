import { ApiError, monitoringTransport } from './client';

export type MonitoringModule =
  'attendance' | 'activity' | 'usage' | 'productivity' | 'usb' | 'screenshots';
export type MonitoringPageId =
  | Exclude<MonitoringModule, 'usage' | 'usb'>
  | 'apps-urls'
  | 'usb-events'
  | 'live-view';
export const moduleForPage = (page: MonitoringPageId): MonitoringModule =>
  page === 'apps-urls'
    ? 'usage'
    : page === 'usb-events'
      ? 'usb'
      : page === 'live-view'
        ? 'activity'
        : page;

export type Capabilities = {
  modules: Partial<
    Record<
      MonitoringModule,
      {
        read_status: 'available' | 'disabled';
        collection_status: 'not_implemented';
        retention_status:
          | 'business_policy_pending'
          | 'read_expiry_enforced_purge_manual'
          | 'not_enforced';
        reason: 'no_agent_collection';
        requires_access_authorization: boolean;
        data_status: 'available' | 'none' | null;
      }
    >
  >;
  live_view: {
    control_status: 'available' | 'disabled';
    endpoint_consent: 'not_implemented';
    streaming: 'not_implemented';
    can_request: boolean;
  };
  schema_revision_required: string;
};
export type Range = { date_from: string; date_to: string };
export type MonitoringResult<T> = {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  as_of: string;
  time_zone: string;
  collection_status: 'not_implemented';
  data_status: 'available' | 'none';
  applied_range: Range;
  limitations: string[];
};
export type AttendanceStatus = 'present' | 'absent' | 'leave' | 'incomplete';
export type Attendance = {
  id: string;
  employee_id: string;
  department_id: string;
  work_date: string;
  time_zone: string;
  clock_in_at: string | null;
  clock_out_at: string | null;
  status: AttendanceStatus;
  source: 'manual';
  revision: number;
  updated_at: string;
};
export type AttendanceWrite = Pick<
  Attendance,
  | 'employee_id'
  | 'work_date'
  | 'time_zone'
  | 'clock_in_at'
  | 'clock_out_at'
  | 'status'
> & { correction_reason: string; expected_revision?: number };
export type AttendanceRevision = {
  revision: number;
  reason: string;
  snapshot: Attendance;
  created_at: string;
};
export type Observation = {
  id: string;
  event_id: string;
  kind: 'activity' | 'application' | 'domain' | 'usb';
  device_id: string;
  employee_id: string;
  department_id: string;
  occurred_at: string;
  ended_at: string | null;
  duration_seconds: number;
  state: string | null;
  identity: string | null;
  classification: 'productive' | 'neutral' | 'unproductive';
  rule_source: string;
  classification_version: string;
  serial_display: '[redacted]' | null;
  source: 'operator_import' | 'device_agent';
  expires_at: string;
};
export type StoredScreenshot = {
  id: string;
  device_id: string;
  employee_id: string;
  department_id: string;
  captured_at: string;
  expires_at: string;
  byte_size: number;
  width: number;
  height: number;
  content_type: 'image/png';
  availability: 'available' | 'expired' | 'deleted';
};
export type Aggregate = {
  kind: 'application' | 'domain';
  identity: string;
  observed_seconds: number;
};
export type Analytics = MonitoringResult<Aggregate> & {
  matched_observations: number;
  observed_seconds: number;
  classification_seconds: Record<
    'productive' | 'neutral' | 'unproductive',
    number
  >;
  overlap_seconds: number;
  coverage_percent: null;
  employee_productivity_score: null;
  classification_basis: 'recorded_operator_observations';
};
export type LiveSession = {
  id: string;
  device_id: string;
  department_id: string;
  requester_id: string;
  purpose: string;
  state: 'pending_consent' | 'denied' | 'ended' | 'expired' | 'failed';
  operator_approved: boolean;
  endpoint_consent: 'not_implemented';
  streaming_status: 'not_implemented';
  expires_at: string;
  ended_at: string | null;
  end_reason: string | null;
};
export type ReadGrant = {
  id: string;
  expires_at: string;
  module: MonitoringModule;
  action: 'read' | 'export' | 'content';
  object_id: string | null;
  notice: string;
};
export type MonitoringQuery = Partial<Range> & {
  employee_id?: string;
  department_id?: string;
  device_id?: string;
  q?: string;
  state?: string;
  status?: string;
  classification?: string;
  kind?: string;
  page?: string;
  page_size?: string;
};
const directoryPaths: Partial<Record<MonitoringModule, string>> = {
  attendance: '/attendance/records',
  activity: '/monitoring/activity',
  usage: '/monitoring/usage/directory',
  usb: '/monitoring/usb-events',
  screenshots: '/monitoring/screenshots',
};
const exportPaths: Partial<Record<MonitoringModule, string>> = {
  attendance: '/attendance/export',
  activity: '/monitoring/activity/export',
  usage: '/monitoring/usage/export',
  usb: '/monitoring/usb-events/export',
};

/** Do not send invented filters to endpoints which do not support them. */
export function monitoringQuery(
  module: MonitoringModule,
  query: MonitoringQuery,
  analytics = false,
) {
  const keys = new Set([
    'date_from',
    'date_to',
    'employee_id',
    'department_id',
    'page',
    'page_size',
  ]);
  if (module !== 'screenshots') keys.add('q');
  if (!analytics && module !== 'attendance') keys.add('device_id');
  if (module === 'attendance') keys.add('status');
  if (!analytics && ['activity', 'usage', 'usb'].includes(module)) {
    keys.add('state');
    keys.add('classification');
    if (module === 'usage') keys.add('kind');
  }
  return new URLSearchParams(
    Object.entries(query).filter(
      ([key, value]) => keys.has(key) && Boolean(value) && value !== 'all',
    ) as [string, string][],
  ).toString();
}

/** One instance per mounted workspace. Grants are never persisted or placed in URLs. */
export class MonitoringClient {
  private grants = new Map<string, ReadGrant>();
  private pending = new Map<string, Promise<ReadGrant>>();
  private generation = monitoringTransport.generation();
  private disposed = false;

  dispose() {
    this.disposed = true;
    this.grants.clear();
    this.pending.clear();
  }
  private assertSession() {
    if (this.disposed || this.generation !== monitoringTransport.generation()) {
      this.grants.clear();
      throw new ApiError(
        'Session changed. Sign in again.',
        401,
        'session_changed',
      );
    }
  }
  capabilities(signal?: AbortSignal) {
    return monitoringTransport.json<Capabilities>('/monitoring/capabilities', {
      signal,
    });
  }
  private async grant(
    module: MonitoringModule,
    action: ReadGrant['action'],
    objectId: string | null = null,
  ) {
    this.assertSession();
    const key = `${module}:${action}:${objectId ?? ''}`;
    const cached = this.grants.get(key);
    if (cached && Date.parse(cached.expires_at) > Date.now() + 1000)
      return cached;
    const existing = this.pending.get(key);
    if (existing) return existing;
    const promise = monitoringTransport
      .json<ReadGrant>('/monitoring/access-grants', {
        method: 'POST',
        body: JSON.stringify({
          module,
          action,
          object_id: objectId,
          reason: `Authorized ${module} ${action} in monitoring workspace`,
        }),
      })
      .then((value) => {
        this.assertSession();
        if (
          !Number.isFinite(Date.parse(value.expires_at)) ||
          Date.parse(value.expires_at) <= Date.now()
        )
          throw new ApiError(
            'Read authorization expired. Verify your identity again.',
            403,
            'fresh_mfa_required',
          );
        this.grants.set(key, value);
        return value;
      })
      .finally(() => this.pending.delete(key));
    this.pending.set(key, promise);
    return promise;
  }
  private async read<T>(
    module: MonitoringModule,
    path: string,
    signal?: AbortSignal,
  ) {
    const grant = await this.grant(module, 'read');
    if (signal?.aborted) throw new DOMException('Cancelled', 'AbortError');
    const value = await monitoringTransport
      .json<T>(path, { signal, headers: { 'X-Monitoring-Access': grant.id } })
      .catch((reason: unknown) => {
        if (
          reason instanceof ApiError &&
          reason.code === 'read_authorization_required'
        )
          this.grants.delete(`${module}:read:`);
        throw reason;
      });
    this.assertSession();
    return value;
  }
  directory<T>(
    module: MonitoringModule,
    query: MonitoringQuery,
    signal?: AbortSignal,
  ) {
    const path = directoryPaths[module];
    if (!path) throw new Error('Directory is unavailable');
    return this.read<MonitoringResult<T>>(
      module,
      `${path}?${monitoringQuery(module, query)}`,
      signal,
    );
  }
  analytics(
    module: 'usage' | 'productivity',
    query: MonitoringQuery,
    signal?: AbortSignal,
  ) {
    const path =
      module === 'usage'
        ? '/monitoring/usage/summary'
        : '/productivity/analytics';
    return this.read<Analytics>(
      module,
      `${path}?${monitoringQuery(module, query, true)}`,
      signal,
    );
  }
  history(id: string, page = 1, signal?: AbortSignal) {
    return this.read<MonitoringResult<AttendanceRevision>>(
      'attendance',
      `/attendance/records/${encodeURIComponent(id)}/history?page=${page}&page_size=20`,
      signal,
    );
  }
  employeeActivity(employeeId: string, date: string, signal?: AbortSignal) {
    return this.read<import('../activity-timeline').EmployeeActivity>(
      'activity',
      `/monitoring/employees/${encodeURIComponent(employeeId)}/activity?date=${encodeURIComponent(date)}`,
      signal,
    );
  }
  saveAttendance(value: AttendanceWrite, id?: string) {
    this.assertSession();
    return monitoringTransport.json<Attendance>(
      `/attendance/records${id ? `/${encodeURIComponent(id)}` : ''}`,
      { method: id ? 'PATCH' : 'POST', body: JSON.stringify(value) },
    );
  }
  async export(
    module: MonitoringModule,
    query: MonitoringQuery,
    signal?: AbortSignal,
  ) {
    const path = exportPaths[module];
    if (!path) throw new Error('Export is unavailable');
    const grant = await this.grant(module, 'export');
    const { page: _page, page_size: _size, ...filters } = query;
    void _page;
    void _size;
    const blob = await monitoringTransport
      .blob(`${path}?${monitoringQuery(module, filters)}`, {
        signal,
        headers: { 'X-Monitoring-Access': grant.id },
      })
      .catch((reason: unknown) => {
        if (
          reason instanceof ApiError &&
          reason.code === 'read_authorization_required'
        )
          this.grants.delete(`${module}:export:`);
        throw reason;
      });
    this.assertSession();
    return blob;
  }
  async image(value: StoredScreenshot, signal?: AbortSignal) {
    const grant = await this.grant('screenshots', 'content', value.id);
    const blob = await monitoringTransport
      .blob(
        `/monitoring/screenshots/${encodeURIComponent(value.id)}/content?variant=original`,
        { signal, headers: { 'X-Monitoring-Access': grant.id } },
      )
      .catch((reason: unknown) => {
        if (
          reason instanceof ApiError &&
          reason.code === 'read_authorization_required'
        )
          this.grants.delete(`screenshots:content:${value.id}`);
        throw reason;
      });
    this.assertSession();
    if (blob.type !== 'image/png')
      throw new ApiError('Image content is unavailable.', 503);
    const expires = Math.min(
      Date.parse(grant.expires_at),
      Date.parse(value.expires_at),
    );
    if (!Number.isFinite(expires) || expires <= Date.now())
      throw new ApiError(
        'Image authorization expired.',
        403,
        'read_authorization_required',
      );
    return { blob, expires };
  }
  deleteImage(id: string) {
    this.assertSession();
    return monitoringTransport.json<void>(
      `/monitoring/screenshots/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
    );
  }
  requestLive(value: {
    request_id: string;
    device_id: string;
    purpose: string;
  }) {
    this.assertSession();
    return monitoringTransport.json<LiveSession>('/live-view/sessions', {
      method: 'POST',
      body: JSON.stringify(value),
    });
  }
  live(id: string, signal?: AbortSignal) {
    this.assertSession();
    return monitoringTransport.json<LiveSession>(
      `/live-view/sessions/${encodeURIComponent(id)}`,
      { signal },
    );
  }
  approveLive(id: string) {
    this.assertSession();
    return monitoringTransport.json<LiveSession>(
      `/live-view/sessions/${encodeURIComponent(id)}/approval`,
      { method: 'POST' },
    );
  }
  denyLive(id: string) {
    this.assertSession();
    return monitoringTransport.json<LiveSession>(
      `/live-view/sessions/${encodeURIComponent(id)}/consent`,
      { method: 'POST', body: JSON.stringify({ consent: 'deny' }) },
    );
  }
  endLive(id: string) {
    this.assertSession();
    return monitoringTransport.json<void>(
      `/live-view/sessions/${encodeURIComponent(id)}`,
      { method: 'DELETE' },
    );
  }
}
