import { useEffect, useState, type Ref } from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
} from '../data/operational';
import { api, apiErrorMessage } from '../lib/api/client';
import type { PageId } from '../navigation';
import GlobalSearch from './GlobalSearch';
import Skeleton from './Skeleton';
type Summary = Awaited<ReturnType<typeof api.monitoringSummary>>;
type SummaryState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; summary: Summary };
import './operations.css';
export default function Dashboard({
  headingRef,
  canSearch,
  canNavigate,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  canSearch: boolean;
  canNavigate: (page: PageId) => boolean;
}) {
  const devices = getManagedDevices();
  const departments = getOperationalDepartments();
  const [state, setState] = useState<SummaryState>({ status: 'loading' });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    api
      .monitoringSummary()
      .then((summary) => current && setState({ status: 'ready', summary }))
      .catch(
        (error) =>
          current &&
          setState({ status: 'error', message: apiErrorMessage(error) }),
      );
    return () => {
      current = false;
    };
  }, [attempt]);
  const summary = state.status === 'ready' ? state.summary : null;
  const counters = [
    [
      'Managed Devices',
      summary?.managed_devices,
      '#/devices',
      'devices',
      'View devices',
    ],
    [
      'Online',
      summary?.online_devices,
      '#/devices?status=online',
      'devices',
      'View online devices',
    ],
    [
      'Offline',
      summary?.offline_devices,
      '#/devices?status=offline',
      'devices',
      'View offline devices',
    ],
    [
      'Stale',
      summary?.stale_devices,
      '#/devices?status=stale',
      'devices',
      'View stale devices',
    ],
    [
      'Never connected',
      summary?.never_connected_devices,
      '#/devices?status=never%20connected',
      'devices',
      'View devices without a heartbeat',
    ],
    [
      'Unassigned',
      canNavigate('devices')
        ? devices.filter((d) => d.enrollmentStatus === 'Unassigned').length
        : null,
      '#/devices?status=unassigned',
      'devices',
      'View unassigned devices',
    ],
    [
      'Open Alerts',
      summary?.open_alerts,
      '#/alerts?status=open',
      'alerts',
      'View open alerts',
    ],
  ] as const;
  return (
    <div className="ops dashboard-command">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">OVERVIEW / COMMAND CENTER</p>
          <h1 ref={headingRef} tabIndex={-1}>
            Dashboard
          </h1>
          <p className="page__description">
            Managed-device records and monitoring readiness. Connectivity is
            derived from server-received heartbeats.
          </p>
        </div>
      </div>
      {canSearch && <GlobalSearch />}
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
          {counters.map(([label, value, href, destination, action]) => {
            const content = (
              <>
                <span>{label}</span>
                <strong>{value ?? 'Restricted'}</strong>
                {canNavigate(destination) && <small>{action} →</small>}
              </>
            );
            return canNavigate(destination) ? (
              <a key={label} href={href}>
                {content}
              </a>
            ) : (
              <div key={label}>{content}</div>
            );
          })}
        </div>
      )}
      <div className="ops-grid">
        <section className="ops-panel">
          <h2>Active &amp; Idle Activity</h2>
          <p>
            Unavailable. Active and idle activity is not yet collected by the
            agent.
          </p>
        </section>
        {summary && (
          <section className="ops-panel dashboard-status-visual">
            <h2>Device Status</h2>
            <p>
              {summary?.managed_devices
                ? `${summary.online_devices} online, ${summary.stale_devices} stale, ${summary.offline_devices} offline, and ${summary.never_connected_devices} never connected.`
                : 'No enrolled devices.'}
            </p>
            {canNavigate('devices') && <a href="#/devices">Open devices →</a>}
          </section>
        )}
        {summary && (
          <section className="ops-panel">
            <h2>Alert Records</h2>
            <p>
              {summary?.open_alerts
                ? String(summary?.open_alerts) + ' open alert records.'
                : 'No open alert records in the summary.'}
            </p>
            <p>Alert collection and review are not yet available.</p>
            {canNavigate('alerts') && (
              <a href="#/alerts">Review alert readiness →</a>
            )}
          </section>
        )}
        <section className="ops-panel">
          <h2>Department Overview</h2>
          <p>
            {!canNavigate('departments')
              ? 'Department details are restricted for this role.'
              : departments.length
                ? `${departments.length} departments in the current session snapshot.`
                : 'No departments created.'}
          </p>
          {canNavigate('departments') && (
            <a href="#/departments">Manage departments →</a>
          )}
        </section>
        <section className="ops-panel">
          <h2>Agent Health</h2>
          <p>
            Detailed agent health is not yet available. Enrollment and heartbeat
            connectivity do not establish device health.
          </p>
          {canNavigate('agent-management') && (
            <a href="#/agent-management">Open agent management →</a>
          )}
        </section>
        <section className="ops-panel">
          <h2>Recent Activity</h2>
          <p>
            Monitoring collection is not yet implemented.{' '}
            {summary?.telemetry_available
              ? `${summary.usage_observations} stored usage observations are reported by the API; these do not establish live collection.`
              : 'No live activity feed is available.'}
          </p>
          {canNavigate('activity') && (
            <a href="#/activity">Review activity readiness →</a>
          )}
        </section>
      </div>
    </div>
  );
}
