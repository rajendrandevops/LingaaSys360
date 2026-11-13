import { pollRead } from '../lib/read-polling';
import { useEffect, useState, type Ref } from 'react';
import { api, ApiError, apiErrorMessage } from '../lib/api/client';
import {
  dashboardDeviceShare,
  dashboardRangeError,
  validateDashboardSummary,
} from '../lib/dashboard-summary';
import type { PageId } from '../navigation';
import Skeleton from './Skeleton';
import { Icon } from './ui';
type Summary = Awaited<ReturnType<typeof api.monitoringSummary>>;
type SummaryState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; summary: Summary };
import './operations.css';
import './dashboard.css';
export default function Dashboard({
  headingRef,
  canNavigate,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  canNavigate: (page: PageId) => boolean;
}) {
  const [state, setState] = useState<SummaryState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [appliedRange, setAppliedRange] = useState({ from: '', through: '' });
  const [refreshing, setRefreshing] = useState(false);
  const rangeError = dashboardRangeError(dateFrom, dateTo);
  useEffect(
    () =>
      pollRead({
        load: (signal) =>
          api.monitoringSummary(
            appliedRange.from,
            appliedRange.through,
            signal,
          ),
        onStart: () => setRefreshing(true),
        onValue: (value) =>
          setState({
            status: 'ready',
            summary: validateDashboardSummary(value),
          }),
        onError: (error) => {
          setState({ status: 'error', message: apiErrorMessage(error) });
          return !(
            error instanceof ApiError && [401, 403, 429].includes(error.status)
          );
        },
        onSettled: () => setRefreshing(false),
      }),
    [attempt, appliedRange.from, appliedRange.through],
  );
  const summary = state.status === 'ready' ? state.summary : null;
  const counters = [
    [
      'Managed Devices',
      summary?.managed_devices,
      '#/devices',
      'devices',
      'Open devices',
      'devices',
      'orange',
    ],
    [
      'Online',
      summary?.online_devices,
      '#/devices?status=online',
      'devices',
      'Online devices',
      'online',
      'teal',
    ],
    [
      'Offline',
      summary?.offline_devices,
      '#/devices?status=offline',
      'devices',
      'Offline devices',
      'offline',
      'rose',
    ],
    [
      'Employees',
      canNavigate('employees') ? summary?.employees : null,
      '#/employees',
      'employees',
      'Employees',
      'people',
      'blue',
    ],
    [
      'Departments',
      canNavigate('departments') ? summary?.departments : null,
      '#/departments',
      'departments',
      'Departments',
      'departments',
      'violet',
    ],
    [
      'Open Alerts',
      summary?.open_alerts,
      '#/alerts?status=open',
      'alerts',
      'Open alerts',
      'alerts',
      'orange',
    ],
  ] as const;
  return (
    <div className="ops dashboard-command">
      <div className="ops__heading dashboard-heading">
        <div>
          <h1 ref={headingRef} tabIndex={-1}>
            Dashboard
          </h1>
          <p className="page__description">
            Authorized devices, people and recorded alerts.
          </p>
        </div>
        <form
          className="dashboard-toolbar"
          onSubmit={(event) => {
            event.preventDefault();
            if (rangeError || refreshing) return;
            setState({ status: 'loading' });
            setAppliedRange({ from: dateFrom, through: dateTo });
            setAttempt((value) => value + 1);
          }}
        >
          <div className="ops-filters dashboard-dates">
            <label>
              From
              <input
                type="date"
                aria-describedby="dashboard-date-scope dashboard-date-error"
                aria-invalid={Boolean(rangeError)}
                max={dateTo || undefined}
                value={dateFrom}
                onChange={(event) => setDateFrom(event.target.value)}
              />
            </label>
            <label>
              To
              <input
                type="date"
                aria-describedby="dashboard-date-scope dashboard-date-error"
                aria-invalid={Boolean(rangeError)}
                min={dateFrom || undefined}
                value={dateTo}
                onChange={(event) => setDateTo(event.target.value)}
              />
            </label>
            <button
              className="ops-primary"
              type="submit"
              disabled={refreshing || Boolean(rangeError)}
            >
              Apply
            </button>
          </div>
          <p
            id="dashboard-date-error"
            className="dashboard-date-error"
            aria-live="polite"
          >
            {rangeError}
          </p>
        </form>
      </div>
      <div className="dashboard-context">
        <p className="ops-hint" id="dashboard-date-scope">
          {appliedRange.from || appliedRange.through
            ? `${appliedRange.from || 'Beginning'} – ${appliedRange.through || 'Today'}`
            : 'All recorded dates'}{' '}
          · UTC · Alerts &amp; usage only. Device counts are current.
        </p>
        {summary && (
          <p className="dashboard-updated">
            <span aria-hidden="true" className="dashboard-update-dot" />
            Summary updated{' '}
            <time
              dateTime={summary.as_of}
              title={new Date(summary.as_of).toLocaleString()}
            >
              {new Date(summary.as_of).toLocaleString([], {
                month: 'short',
                day: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
                timeZoneName: 'short',
              })}
            </time>
            {refreshing && <span role="status"> · Refreshing…</span>}
            <span className="sr-only">
              Auto-refresh every 30 seconds while visible.
            </span>
          </p>
        )}
      </div>
      {state.status === 'loading' && (
        <section className="ops-panel" role="status" aria-busy="true">
          <p>Loading dashboard summary…</p>
          <Skeleton lines={3} />
        </section>
      )}
      {state.status === 'error' && (
        <section className="ops-panel">
          <p role="alert">
            Dashboard summary could not be loaded. {state.message}
          </p>
          <button
            className="ops-primary"
            type="button"
            onClick={() => {
              setState({ status: 'loading' });
              setAttempt((value) => value + 1);
            }}
          >
            Retry summary
          </button>
        </section>
      )}
      {summary && (
        <div className="ops-metrics ops-metrics--dashboard">
          {counters.map(
            ([label, value, href, destination, action, icon, tone]) => {
              const content = (
                <>
                  <span className="dashboard-kpi__icon">
                    <Icon name={icon} size={26} />
                  </span>
                  <span className="dashboard-kpi__copy">
                    <span className="dashboard-kpi__label">{label}</span>
                    <strong
                      className={
                        value === null ? 'dashboard-kpi__restricted' : undefined
                      }
                    >
                      {value === null ? 'Restricted' : value?.toLocaleString()}
                    </strong>
                    <small>
                      {label === 'Online' || label === 'Offline'
                        ? dashboardDeviceShare(
                            value as number,
                            summary.managed_devices,
                          )
                        : label === 'Open Alerts'
                          ? 'Stored open alerts in the selected UTC range'
                          : 'In your authorized scope'}
                    </small>
                  </span>
                </>
              );
              return canNavigate(destination) ? (
                <a
                  key={label}
                  className={`dashboard-kpi dashboard-kpi--${tone}`}
                  href={href}
                  aria-label={`${action}: ${value ?? 'Restricted'}`}
                >
                  {content}
                  <span className="dashboard-card-arrow" aria-hidden="true">
                    <Icon name="chevron" size={18} />
                  </span>
                </a>
              ) : (
                <div
                  key={label}
                  className={`ops-metric-card dashboard-kpi dashboard-kpi--${tone}`}
                >
                  {content}
                </div>
              );
            },
          )}
        </div>
      )}
      <div className="ops-grid dashboard-signals">
        {summary && (
          <section className="ops-panel dashboard-connectivity">
            <div className="dashboard-panel-heading">
              <h2>Device connectivity</h2>
              <Icon name="devices" />
            </div>
            {summary.managed_devices > 0 ? (
              <>
                <div className="dashboard-connectivity-total">
                  <strong>{summary.online_devices}</strong>
                  <span>of {summary.managed_devices} online</span>
                </div>
                <div
                  className="dashboard-connectivity-bar"
                  role="img"
                  aria-label={`${summary.online_devices} online and ${summary.offline_devices} offline, including ${summary.stale_devices} stale and ${summary.never_connected_devices} never connected`}
                >
                  <span
                    style={{
                      width: `${Math.min(100, Math.max(0, (summary.online_devices / summary.managed_devices) * 100))}%`,
                    }}
                  />
                </div>
                <div className="dashboard-legend">
                  <span>
                    Online <strong>{summary.online_devices}</strong>
                  </span>
                  <span>
                    Offline <strong>{summary.offline_devices}</strong>
                  </span>
                </div>
                <p className="ops-hint">
                  Based on the latest received heartbeat. Offline includes stale
                  and never-connected devices.
                </p>
                <div className="dashboard-subcounts dashboard-device-details">
                  <span>
                    Assigned{' '}
                    <strong>
                      {canNavigate('devices')
                        ? summary.assigned_devices
                        : 'Restricted'}
                    </strong>
                  </span>
                  <span>
                    Stale <strong>{summary.stale_devices}</strong>
                  </span>
                  <span>
                    Never connected{' '}
                    <strong>{summary.never_connected_devices}</strong>
                  </span>
                  <span>
                    Unassigned{' '}
                    <strong>
                      {canNavigate('devices')
                        ? summary.unassigned_devices
                        : 'Restricted'}
                    </strong>
                  </span>
                </div>
              </>
            ) : (
              <p className="dashboard-unavailable">
                No managed devices in your authorized scope.
              </p>
            )}
            <p className="ops-hint">
              Unknown connectivity is not reported separately. The update time
              above is not a device heartbeat.
            </p>
            <details className="dashboard-summary-help">
              <summary>Summary data limits</summary>
              <p className="ops-hint">
                Agent health and individual heartbeat times are not included in
                this summary.
              </p>
            </details>
          </section>
        )}
        <section className="ops-panel dashboard-activity">
          <div className="dashboard-panel-heading">
            <h2>Activity overview</h2>
            <span className="dashboard-availability">
              Collection unavailable
            </span>
          </div>
          <div className="dashboard-unavailable">
            <Icon name="activity" size={36} />
            <h3>No live activity feed</h3>
            <p>Active and idle activity collection is not available yet.</p>
          </div>
          {summary?.telemetry_available && (
            <p className="ops-hint">
              {summary.usage_observations} stored usage observations. These do
              not establish live collection.
            </p>
          )}
          {canNavigate('activity') && (
            <a className="nav-action" href="#/activity">
              Browse stored activity →
            </a>
          )}
        </section>
      </div>
    </div>
  );
}
