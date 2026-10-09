import { useEffect, useRef, useState, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  type AdminUser,
  type EmployeeDetail,
  type EmployeeDetailDevice,
} from '../lib/api/client';
import { Icon } from './ui';
import Skeleton from './Skeleton';
import './employee-detail.css';

export type EmployeeDetailTab =
  | 'overview'
  | 'live-view'
  | 'screenshots'
  | 'activity'
  | 'apps-urls'
  | 'usb-events'
  | 'attendance'
  | 'alerts'
  | 'agent';

type TabDefinition = {
  id: EmployeeDetailTab;
  label: string;
  icon: Parameters<typeof Icon>[0]['name'];
  permission: string;
  /** Honest placeholder until the endpoint agent reports telemetry. */
  emptyTitle: string;
  emptyBody: string;
};

const TABS: readonly TabDefinition[] = [
  {
    id: 'overview',
    label: 'Overview',
    icon: 'dashboard',
    permission: 'employees:view',
    emptyTitle: 'No monitoring data collected yet',
    emptyBody: 'Waiting for an assigned endpoint agent to report data.',
  },
  {
    id: 'live-view',
    label: 'Live View',
    icon: 'devices',
    permission: 'devices:view',
    emptyTitle: 'No live session is available for this employee.',
    emptyBody:
      'Live View remains scoped to this employee and requires an assigned device, a connected agent, and an approved streaming service.',
  },
  {
    id: 'screenshots',
    label: 'Screenshots',
    icon: 'layers',
    permission: 'screenshots:view',
    emptyTitle: 'No screenshots captured for this employee.',
    emptyBody:
      'Authorized captures will appear here only after screenshot collection is implemented and enabled by policy.',
  },
  {
    id: 'activity',
    label: 'Activity',
    icon: 'activity',
    permission: 'activity:view',
    emptyTitle: 'No activity observations recorded for this employee.',
    emptyBody:
      'Activity events will stay scoped to this employee and their assigned managed devices. No productivity conclusions are inferred here.',
  },
  {
    id: 'apps-urls',
    label: 'Apps & URLs',
    icon: 'globe',
    permission: 'apps_urls:view',
    emptyTitle: 'No application or domain activity recorded for this employee.',
    emptyBody:
      'Domain-level and application usage will appear here only after authorized agent collection exists. Full page content is not shown.',
  },
  {
    id: 'usb-events',
    label: 'USB Events',
    icon: 'devices',
    permission: 'super-admin',
    emptyTitle: 'No USB events recorded for this employee.',
    emptyBody:
      'USB visibility is restricted to the root Super Admin surface and requires future authorized endpoint telemetry.',
  },
  {
    id: 'attendance',
    label: 'Attendance',
    icon: 'attendance',
    permission: 'attendance:view',
    emptyTitle: 'No attendance records collected for this employee.',
    emptyBody:
      'Attendance records will appear here when a supported, authorized source publishes them.',
  },
  {
    id: 'alerts',
    label: 'Alerts',
    icon: 'alerts',
    permission: 'alerts:view',
    emptyTitle: 'No alerts are linked to this employee.',
    emptyBody:
      'Future alerts in this view will be limited to this employee and assigned device context.',
  },
  {
    id: 'agent',
    label: 'Agent',
    icon: 'settings',
    permission: 'agents:view',
    emptyTitle: 'No endpoint agent status is available for this employee yet.',
    emptyBody:
      'Agent health appears after a managed device is enrolled and assigned to this employee.',
  },
];

function formatTimestamp(value: string | null | undefined) {
  if (!value) return '—';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? '—' : parsed.toLocaleString();
}

function initials(name: string) {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('');
}

function statusLabel(status: string | null | undefined) {
  if (!status) return 'Unknown';
  return status.charAt(0).toUpperCase() + status.slice(1);
}

function employeeContextDepartment() {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '').get(
    'department',
  );
}

function scopedEmployeeHash(
  employeeId: string,
  tab: EmployeeDetailTab,
  departmentId: string | null,
) {
  const query = departmentId
    ? `?department=${encodeURIComponent(departmentId)}`
    : '';
  return `#/employees/${encodeURIComponent(employeeId)}/${tab}${query}`;
}

export default function EmployeeDetail({
  employeeId,
  currentUser,
  headingRef,
  initialTab,
}: {
  employeeId: string;
  currentUser: AdminUser | null;
  headingRef: Ref<HTMLHeadingElement>;
  initialTab?: string;
}) {
  const [employee, setEmployee] = useState<EmployeeDetail | null>(null);
  const [devices, setDevices] = useState<EmployeeDetailDevice[]>([]);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [errorMessage, setErrorMessage] = useState('');
  const [tab, setTab] = useState<EmployeeDetailTab>(
    (TABS.some((item) => item.id === initialTab)
      ? initialTab
      : 'overview') as EmployeeDetailTab,
  );
  const panelRef = useRef<HTMLDivElement>(null);

  const can = (permission: string) =>
    permission === 'super-admin'
      ? currentUser?.is_super_admin === true
      : Boolean(
          currentUser?.is_super_admin ||
          currentUser?.permissions.includes(permission),
        );

  const visibleTabs = TABS.filter((item) => can(item.permission));

  useEffect(() => {
    let current = true;
    setState('loading');
    setErrorMessage('');
    void Promise.all([
      api.getEmployeeById(employeeId),
      api.employeeDevicesById(employeeId),
    ])
      .then(([record, deviceRecords]) => {
        if (!current) return;
        setEmployee(record);
        setDevices(deviceRecords);
        setState('ready');
      })
      .catch((requestError) => {
        if (!current) return;
        setEmployee(null);
        setDevices([]);
        setState('error');
        setErrorMessage(apiErrorMessage(requestError));
      });
    return () => {
      current = false;
    };
  }, [employeeId]);

  useEffect(() => {
    if (TABS.some((item) => item.id === initialTab)) {
      setTab(initialTab as EmployeeDetailTab);
    }
  }, [initialTab]);

  const activeTab = TABS.find((item) => item.id === tab) ?? TABS[0];
  const authorized = can(activeTab.permission);

  function renderEmpty(definition: TabDefinition) {
    return (
      <div className="emp360__empty">
        <span className="emp360__empty-icon" aria-hidden="true">
          <Icon name={definition.icon} size={26} />
        </span>
        <h3>{definition.emptyTitle}</h3>
        <p>{definition.emptyBody}</p>
      </div>
    );
  }

  function renderOverview() {
    if (!employee) return null;
    const assigned = devices[0];
    return (
      <>
        <div className="emp360__cards">
          <div>
            <span>Employee code</span>
            <strong>{employee.employee_code}</strong>
          </div>
          <div>
            <span>Department</span>
            <strong>{employee.department_name ?? 'Unassigned'}</strong>
          </div>
          <div>
            <span>Employment status</span>
            <strong>{statusLabel(employee.status)}</strong>
          </div>
          <div>
            <span>Assigned devices</span>
            <strong>{String(devices.length)}</strong>
          </div>
          <div>
            <span>Primary device</span>
            <strong>{assigned?.hostname ?? 'None assigned'}</strong>
          </div>
          <div>
            <span>Record created</span>
            <strong>{formatTimestamp(employee.created_at)}</strong>
          </div>
        </div>
        <h3 className="emp360__nav-label">Monitoring readiness</h3>
        {devices.length ? (
          <p className="emp360__hint">
            {devices.length} assigned device{devices.length > 1 ? 's' : ''}{' '}
            found. No monitoring data collected yet — activity, screenshots,
            attendance, and application observations appear once an authorized
            endpoint agent reports them.
          </p>
        ) : (
          renderEmpty(TABS[0])
        )}
      </>
    );
  }

  function renderDevices() {
    if (!devices.length)
      return renderEmpty(TABS.find((item) => item.id === 'agent')!);
    return (
      <div className="emp360__table">
        <table>
          <caption className="sr-only">
            Devices assigned to this employee
          </caption>
          <thead>
            <tr>
              <th>Hostname</th>
              <th>Device identity</th>
              <th>Platform</th>
              <th>Assignment</th>
              <th>Enrollment</th>
              <th>Connection</th>
              <th>Agent</th>
              <th>Last seen</th>
            </tr>
          </thead>
          <tbody>
            {devices.map((device) => (
              <tr key={device.id}>
                <th>{device.hostname || '—'}</th>
                <td>{device.device_uid}</td>
                <td>{device.operating_system ?? '—'}</td>
                <td>{statusLabel(device.assignment_status)}</td>
                <td>{statusLabel(device.enrollment_status)}</td>
                <td>{statusLabel(device.connection_status)}</td>
                <td>{device.agent_version ?? 'Not enrolled'}</td>
                <td>{formatTimestamp(device.last_seen_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  function renderContent() {
    if (state === 'loading') return <Skeleton lines={6} />;
    if (state === 'error' || !employee) {
      const notFound = /404|not found/i.test(errorMessage);
      return (
        <div className="emp360__empty">
          <span className="emp360__empty-icon" aria-hidden="true">
            <Icon name={notFound ? 'reports' : 'alerts'} size={26} />
          </span>
          <h3>
            {notFound ? 'Employee not found' : 'Employee detail unavailable'}
          </h3>
          <p>
            {notFound
              ? 'No employee matches this identifier. Open the employee from the Employees directory.'
              : errorMessage ||
                'Employee detail could not be loaded. Try again shortly.'}
          </p>
        </div>
      );
    }
    if (!authorized) {
      return (
        <div className="emp360__error" role="alert">
          Your role does not include permission for this section (
          <code>{activeTab.permission}</code>).
        </div>
      );
    }
    switch (tab) {
      case 'overview':
        return renderOverview();
      case 'agent':
        return renderDevices();
      default:
        return renderEmpty(activeTab);
    }
  }

  const departmentName = employee?.department_name;
  const departmentContext = employeeContextDepartment();
  const backHref = departmentContext
    ? `#/departments?department=${encodeURIComponent(departmentContext)}&section=employees`
    : '#/employees';
  const backLabel = departmentContext
    ? 'Back to Department Employees'
    : 'Back to Employees';
  const rail = (
    <aside className="emp360__rail" aria-label="Employee identity">
      <div className="emp360__identity">
        <span className="emp360__avatar" aria-hidden="true">
          {employee ? initials(employee.display_name) : '…'}
        </span>
        <div>
          <h2 className="emp360__name">
            {employee ? employee.display_name : 'Loading employee'}
          </h2>
          <p className="emp360__code">
            {employee ? employee.employee_code : '—'}
          </p>
          <span
            className={`emp360__badge${
              employee?.status === 'inactive' ? ' emp360__badge--inactive' : ''
            }`}
          >
            {employee ? statusLabel(employee.status) : '—'}
          </span>
        </div>
      </div>
      <ul className="emp360__facts">
        <li>
          <span>Official email</span>
          <strong>Not stored in employee profile</strong>
        </li>
        <li>
          <span>Employee code</span>
          <strong>{employee?.employee_code ?? '—'}</strong>
        </li>
        <li>
          <span>Department</span>
          <strong>{departmentName ?? 'Unassigned'}</strong>
        </li>
        <li>
          <span>Employment status</span>
          <strong>{employee ? statusLabel(employee.status) : '—'}</strong>
        </li>
      </ul>
      {employee?.assignment ? (
        <div className="emp360__device-chip">
          <strong>Assigned device</strong>
          <span>{employee.assignment.device_hostname}</span>
          <span>
            Assigned {formatTimestamp(employee.assignment.assigned_at)}
          </span>
        </div>
      ) : (
        <div className="emp360__device-chip">
          <strong>Assigned device</strong>
          <span>No device assigned.</span>
        </div>
      )}
      <label className="emp360__select-label" htmlFor="emp360-section-select">
        Sections
      </label>
      <select
        id="emp360-section-select"
        className="emp360__select"
        value={tab}
        onChange={(event) => {
          const next = event.target.value as EmployeeDetailTab;
          window.location.hash = scopedEmployeeHash(
            employeeId,
            next,
            departmentContext,
          );
          setTab(next);
        }}
      >
        {visibleTabs.map((item) => (
          <option value={item.id} key={item.id}>
            {item.label}
          </option>
        ))}
      </select>
      <nav aria-label="Employee sections">
        <ul className="emp360__nav">
          {visibleTabs.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                aria-selected={tab === item.id}
                onClick={() => {
                  window.location.hash = scopedEmployeeHash(
                    employeeId,
                    item.id,
                    departmentContext,
                  );
                  setTab(item.id);
                }}
              >
                <Icon name={item.icon} size={18} />
                <span>{item.label}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );

  return (
    <div className="emp360">
      <div className="emp360__top">
        <div>
          <p className="page__eyebrow">ORGANIZATION / EMPLOYEE DETAIL</p>
          <h1 ref={headingRef} tabIndex={-1}>
            {employee ? employee.display_name : 'Employee Detail'}
          </h1>
          <p className="page__description">
            Employee 360 workspace · identity and assignments persisted by the
            LingaaSys360 API.
          </p>
        </div>
        <a className="emp360__back" href={backHref}>
          <Icon name="chevron" size={16} /> {backLabel}
        </a>
      </div>
      {state === 'error' ? (
        <p className="emp360__error emp360__state" role="alert">
          {errorMessage}
        </p>
      ) : null}
      {rail}
      <section
        className="emp360__main"
        ref={panelRef}
        tabIndex={-1}
        aria-busy={state === 'loading'}
      >
        <div className="emp360__panel-head">
          <h2>{activeTab.label}</h2>
          <span className="ops-status">
            Employee scoped · {activeTab.permission}
          </span>
        </div>
        {renderContent()}
      </section>
    </div>
  );
}
