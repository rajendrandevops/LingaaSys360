import { useEffect, useState, type Ref } from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
} from '../data/operational';
import { api } from '../lib/api/client';
import type { PageId } from '../navigation';
import GlobalSearch from './GlobalSearch';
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
  const [summary, setSummary] = useState({
    managed_devices: devices.length,
    online_devices: devices.filter((item) => item.connectionStatus === 'Online')
      .length,
    offline_devices: devices.filter(
      (item) => item.connectionStatus === 'Offline',
    ).length,
    open_alerts: 0,
    usage_observations: 0,
    telemetry_available: false,
    agent_collection: 'not_implemented' as const,
  });
  useEffect(() => {
    let current = true;
    api
      .monitoringSummary()
      .then((value) => current && setSummary(value))
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, []);
  const counters = [
    [
      'Managed Devices',
      summary.managed_devices,
      '#/devices',
      'devices',
      'View devices',
    ],
    [
      'Online',
      summary.online_devices,
      '#/devices?status=online',
      'devices',
      'View online devices',
    ],
    [
      'Offline',
      summary.offline_devices,
      '#/devices?status=offline',
      'devices',
      'View offline devices',
    ],
    [
      'Active',
      0,
      '#/activity?state=active',
      'activity',
      'View active activity',
    ],
    [
      'Idle',
      devices.filter((d) => d.connectionStatus === 'Idle').length,
      '#/devices?status=idle',
      'devices',
      'View idle devices',
    ],
    [
      'Unassigned',
      devices.filter((d) => d.enrollmentStatus === 'Unassigned').length,
      '#/devices?status=unassigned',
      'devices',
      'View unassigned devices',
    ],
    [
      'Open Alerts',
      summary.open_alerts,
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
            A clear view of managed devices, agents, and events as they become
            available.
          </p>
        </div>
      </div>
      {canSearch && <GlobalSearch />}
      <div className="ops-metrics ops-metrics--dashboard">
        {counters.map(([label, value, href, destination, action]) => {
          const content = (
            <>
              <span>{label}</span>
              <strong>{value}</strong>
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
      <div className="ops-grid">
        <section className="ops-panel dashboard-status-visual">
          <h2>Device Status</h2>
          <p>
            {summary.managed_devices
              ? String(summary.online_devices) +
                ' online and ' +
                String(summary.offline_devices) +
                ' offline.'
              : 'No enrolled devices.'}
          </p>
          {canNavigate('devices') && <a href="#/devices">Open devices →</a>}
        </section>
        <section className="ops-panel">
          <h2>Recent Alerts</h2>
          <p>
            {summary.open_alerts
              ? String(summary.open_alerts) + ' open alerts.'
              : 'No alerts.'}
          </p>
          {canNavigate('alerts') && <a href="#/alerts">Open alerts →</a>}
        </section>
        <section className="ops-panel">
          <h2>Department Overview</h2>
          <p>
            {!canNavigate('departments')
              ? 'Department details are restricted for this role.'
              : departments.length
                ? `${departments.length} departments created.`
                : 'No departments created.'}
          </p>
          {canNavigate('departments') && (
            <a href="#/departments">Manage departments →</a>
          )}
        </section>
        <section className="ops-panel">
          <h2>Agent Health</h2>
          <p>No agents connected.</p>
          {canNavigate('agent-management') && (
            <a href="#/agent-management">Open agent management →</a>
          )}
        </section>
        <section className="ops-panel">
          <h2>Recent Activity</h2>
          <p>
            {summary.telemetry_available
              ? String(summary.usage_observations) +
                ' usage observations available.'
              : 'No activity has been received from managed devices.'}
          </p>
          {canNavigate('activity') && <a href="#/activity">Open activity →</a>}
        </section>
      </div>
    </div>
  );
}
