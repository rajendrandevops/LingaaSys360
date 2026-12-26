import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  type AdminUser,
  type ApiEmployee,
  type EmployeeDetail,
  type EmployeeDetailDevice,
} from '../lib/api/client';
import {
  employeeDetailHash,
  employeeRoute,
  employeeModuleHash,
} from '../lib/routes';
import DeviceDetailsDrawer from './DeviceDetailsDrawer';
import EmployeeEndpointSecurity from './EmployeeEndpointSecurity';
import { formatIstTimestamp } from '../lib/date-time';
import EmployeeActivityTimeline from './EmployeeActivityTimeline';
import { useToast } from './Toast';
import { cacheOperationalEmployee } from '../data/operational';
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
  | 'productivity'
  | 'history'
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
    label: 'Security / Agent',
    icon: 'settings',
    permission: 'agents:view',
    emptyTitle: 'No endpoint agent status is available for this employee yet.',
    emptyBody:
      'Agent health appears after a managed device is enrolled and assigned to this employee.',
  },
  {
    id: 'productivity',
    label: 'Productivity',
    icon: 'productivity',
    permission: 'productivity:view',
    emptyTitle: 'Review validated observation coverage',
    emptyBody:
      'Productivity requires verified observations. No employee score is inferred from connectivity.',
  },
  {
    id: 'history',
    label: 'History',
    icon: 'reports',
    permission: 'devices:view',
    emptyTitle: 'No assigned endpoint history available',
    emptyBody:
      'Open an assigned endpoint to review the assignment history returned in your authorized scope.',
  },
];

const formatTimestamp = formatIstTimestamp;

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
  return employeeRoute(window.location.hash).department;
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
  const [deviceState, setDeviceState] = useState<'loading' | 'ready' | 'error'>(
    'loading',
  );
  const [errorMessage, setErrorMessage] = useState('');
  const [tab, setTab] = useState<EmployeeDetailTab>(
    (TABS.some((item) => item.id === initialTab)
      ? initialTab
      : 'overview') as EmployeeDetailTab,
  );
  const panelRef = useRef<HTMLDivElement>(null);
  const notify = useToast();
  const [editOpen, setEditOpen] = useState(false);
  const [editPending, setEditPending] = useState(false);
  const [editError, setEditError] = useState('');
  const [editDraft, setEditDraft] = useState<Partial<ApiEmployee>>({});
  const [categories, setCategories] = useState<string[]>([]);
  const [revision, setRevision] = useState(0);
  const [drawer, setDrawer] = useState<{
    id: string;
    section: 'Overview' | 'Security' | 'History';
  } | null>(null);
  const requestedDevice = new URLSearchParams(
    window.location.hash.split('?')[1],
  ).get('device');
  const selectedDevice =
    devices.find((item) => item.id === requestedDevice) ??
    (!requestedDevice ? devices[0] : undefined);
  const [departments, setDepartments] = useState<
    { id: string; name: string; status: string }[]
  >([]);
  const editRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    let current = true;
    void Promise.all([api.employeeCategories(), api.departments()])
      .then(([categoryItems, departmentItems]) => {
        if (!current) return;
        setCategories(categoryItems);
        setDepartments(departmentItems);
      })
      .catch(() => {
        if (current) setCategories([]);
      });
    return () => {
      current = false;
    };
  }, []);

  useEffect(() => {
    if (editOpen && !editRef.current?.open) editRef.current?.showModal();
    if (!editOpen && editRef.current?.open) editRef.current?.close();
  }, [editOpen]);

  // Focus after this lazy route mounts so the heading is available to announce.
  useEffect(() => {
    if (headingRef && typeof headingRef !== 'function') {
      headingRef.current?.focus();
    }
  }, [employeeId, headingRef]);

  const can = (permission: string) =>
    permission === 'super-admin'
      ? currentUser?.is_super_admin === true
      : Boolean(
          currentUser?.is_super_admin ||
          currentUser?.permissions.includes(permission),
        );

  const group = (id: EmployeeDetailTab) =>
    id === 'overview' ? 0 : id === 'agent' ? 2 : id === 'history' ? 3 : 1;
  const visibleTabs = TABS.filter((item) => can(item.permission)).sort(
    (a, b) => group(a.id) - group(b.id),
  );

  useEffect(() => {
    let current = true;
    setState('loading');
    setDrawer(null);
    setErrorMessage('');
    setEmployee(null);
    setDevices([]);
    setDeviceState('loading');
    void api
      .getEmployeeById(employeeId)
      .then((record) => {
        if (!current) return;
        setEmployee(record);
        setState('ready');
      })
      .catch((requestError) => {
        if (!current) return;
        setEmployee(null);
        setState('error');
        setErrorMessage(apiErrorMessage(requestError));
      });
    void api
      .employeeDevicesById(employeeId)
      .then((deviceRecords) => {
        if (!current) return;
        setDevices(deviceRecords);
        setDeviceState('ready');
      })
      .catch(() => {
        if (!current) return;
        setDevices([]);
        setDeviceState('error');
      });
    return () => {
      current = false;
    };
  }, [employeeId, revision]);

  useEffect(() => {
    setTab(
      TABS.some((item) => item.id === initialTab)
        ? (initialTab as EmployeeDetailTab)
        : 'overview',
    );
  }, [initialTab]);

  async function saveEmployee(event: FormEvent) {
    event.preventDefault();
    if (!can('employees:edit') || !employee || editPending) return;
    setEditError('');
    setEditPending(true);
    try {
      const saved = await api.updateEmployee(employeeId, {
        employee_code: editDraft.employee_code ?? undefined,
        display_name: editDraft.display_name ?? undefined,
        category: editDraft.category ?? undefined,
        department_id: editDraft.department_id ?? undefined,
        status: editDraft.status ?? undefined,
      });
      cacheOperationalEmployee(saved);
      // Refetch to get full EmployeeDetail (including assignment, devices, timestamps)
      const refreshed = await api.getEmployeeById(employeeId);
      setEmployee(refreshed);
      setEditOpen(false);
      notify('Employee updated');
    } catch (requestError) {
      setEditError(apiErrorMessage(requestError));
    } finally {
      setEditPending(false);
    }
  }

  function openEdit() {
    if (!can('employees:edit') || !employee) return;
    setEditDraft({
      employee_code: employee.employee_code,
      display_name: employee.display_name ?? '',
      category: employee.category,
      department_id: employee.department_id ?? '',
      status: employee.status,
    });
    setEditOpen(true);
  }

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
    const assigned = selectedDevice;
    return (
      <div className="emp360__overview">
        <section className="emp360__overview-section">
          <div className="emp360__section-heading">
            <h3>Employee information</h3>
            <span>Account record</span>
          </div>
          <dl className="emp360__overview-facts">
            <div>
              <dt>Employment status</dt>
              <dd>{statusLabel(employee.status)}</dd>
            </div>
            <div>
              <dt>Department</dt>
              <dd>{employee.department_name ?? 'Unassigned'}</dd>
            </div>
            <div>
              <dt>Record created</dt>
              <dd>{formatTimestamp(employee.created_at)}</dd>
            </div>
          </dl>
        </section>
        <section className="emp360__overview-section">
          <div className="emp360__section-heading">
            <h3>Assigned devices</h3>
            {deviceState === 'ready' && (
              <span>
                {devices.length} device{devices.length === 1 ? '' : 's'}
              </span>
            )}
          </div>
          {deviceState === 'loading' ? (
            <p className="emp360__device-notice" role="status">
              Loading device details…
            </p>
          ) : deviceState === 'error' ? (
            <p className="emp360__error" role="alert">
              Device details could not be loaded. Try again shortly.
            </p>
          ) : devices.length ? (
            <ul className="emp360__device-list">
              {devices.map((device) => (
                <li key={device.id}>
                  <span className="emp360__device-icon" aria-hidden="true">
                    <Icon name="devices" size={19} />
                  </span>
                  <span>
                    {can('devices:view') ? (
                      <button
                        type="button"
                        className="nav-action"
                        onClick={() =>
                          setDrawer({ id: device.id, section: 'Overview' })
                        }
                      >
                        {device.hostname || device.device_uid}
                      </button>
                    ) : (
                      <strong>{device.hostname || device.device_uid}</strong>
                    )}
                    <small>{device.device_uid}</small>
                  </span>
                  <span className="emp360__device-status">
                    {statusLabel(device.connection_status)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <div className="emp360__no-device">
              <span className="emp360__device-icon" aria-hidden="true">
                <Icon name="devices" size={20} />
              </span>
              <div>
                <strong>No device assigned</strong>
                <p>Monitoring requires an assigned endpoint.</p>
              </div>
            </div>
          )}
        </section>
        {deviceState === 'ready' && assigned && (
          <section className="emp360__overview-section">
            <div className="emp360__section-heading">
              <h3>Connectivity and agent status</h3>
            </div>
            <dl className="emp360__overview-facts">
              <div>
                <dt>Connection</dt>
                <dd>{statusLabel(assigned.connection_status)}</dd>
              </div>
              <div>
                <dt>Last seen</dt>
                <dd>{formatTimestamp(assigned.last_seen_at)}</dd>
              </div>
              <div>
                <dt>Operating system</dt>
                <dd>{assigned.operating_system || 'Not reported'}</dd>
              </div>
              <div>
                <dt>Agent version</dt>
                <dd>{assigned.agent_version ?? 'Not available'}</dd>
              </div>
            </dl>
          </section>
        )}
        {deviceState === 'ready' && (
          <section className="emp360__overview-section emp360__readiness">
            <span className="emp360__device-icon" aria-hidden="true">
              <Icon name="activity" size={19} />
            </span>
            <div>
              <h3>Monitoring readiness</h3>
              <p>
                {devices.length
                  ? 'Open a monitoring section to check authorized stored data and availability. Connectivity is not evidence of employee activity or attendance.'
                  : 'Assign an endpoint before monitoring can begin. No activity or connectivity is inferred for this employee.'}
              </p>
            </div>
          </section>
        )}
      </div>
    );
  }

  function renderDevices() {
    if (deviceState === 'loading') return <Skeleton lines={6} />;
    if (deviceState === 'error')
      return (
        <div className="emp360__error" role="alert">
          Device details could not be loaded. Try again shortly.
        </div>
      );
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
                <th>
                  {can('devices:view') ? (
                    <button
                      type="button"
                      className="nav-action"
                      onClick={() =>
                        setDrawer({
                          id: device.id,
                          section: tab === 'history' ? 'History' : 'Security',
                        })
                      }
                    >
                      {device.hostname || device.device_uid}
                    </button>
                  ) : (
                    device.hostname || '—'
                  )}
                </th>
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
    if (!authorized) {
      return (
        <div className="emp360__error" role="alert">
          Your role does not include permission for this section (
          <code>{activeTab.permission}</code>).
        </div>
      );
    }
    if (state === 'loading') return <Skeleton lines={6} />;
    if (state === 'error' || !employee) {
      const notFound = /404|not found/i.test(errorMessage);
      return (
        <div className="emp360__empty" role="alert">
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
    switch (tab) {
      case 'overview':
        return renderOverview();
      case 'agent':
        if (deviceState !== 'ready') return renderDevices();
        return (
          <EmployeeEndpointSecurity
            key={`${employeeId}:${selectedDevice?.id ?? 'none'}:${revision}`}
            employee={employee}
            deviceId={selectedDevice?.id ?? null}
            canRead={can('devices:view')}
            canViewAgentManagement={can('agents:view')}
            canConfigure={can('agents:configure')}
            isRoot={currentUser?.is_super_admin === true}
            onInspect={(section) =>
              selectedDevice && setDrawer({ id: selectedDevice.id, section })
            }
          />
        );
      case 'history':
        return (
          <>
            <p>
              Review assignment history for a currently assigned endpoint.
              Employee-wide historical assignments and audit events are not
              available through this workspace API.
            </p>
            {renderDevices()}
          </>
        );
      case 'activity':
        return <EmployeeActivityTimeline employeeId={employeeId} />;
      default:
        return (
          <div className="emp360__empty">
            <Icon name={activeTab.icon} size={26} />
            <h3>{activeTab.label} workspace</h3>
            <p>
              Check authorized records and capability availability in the
              existing workspace. Opening it does not activate monitoring.
            </p>
            {tab === 'alerts' ? (
              <p>
                Employee-filtered alert lookup is unavailable; no unrelated
                alerts are shown here.
              </p>
            ) : (
              <a
                className="nav-action"
                href={employeeModuleHash(tab, employeeId, selectedDevice?.id)}
              >
                Open {activeTab.label} for this employee
              </a>
            )}
          </div>
        );
    }
  }

  const departmentName = employee?.department_name;
  const departmentContext =
    employee?.department_id ?? employeeContextDepartment();
  const backHref = departmentContext
    ? `#/departments?department=${encodeURIComponent(departmentContext)}&section=employees`
    : '#/employees';
  const backLabel = departmentContext
    ? 'Back to Department Employees'
    : 'Back to Employees';
  const rail = (
    <aside className="emp360__rail" aria-label="Employee workspace navigation">
      <div className="emp360__rail-heading">
        <span>WORKSPACE</span>
        <strong>Employee operations</strong>
      </div>
      {employee?.assignment ? (
        <div className="emp360__device-chip">
          <strong>Endpoint assignment</strong>
          <span>
            {selectedDevice?.hostname ||
              (requestedDevice
                ? 'Endpoint selection unavailable'
                : employee.assignment.device_hostname)}
          </span>
          <span>
            Assigned{' '}
            {formatTimestamp(
              selectedDevice?.assigned_at || employee.assignment.assigned_at,
            )}
          </span>
        </div>
      ) : (
        <div className="emp360__device-chip">
          <strong>Endpoint assignment</strong>
          <span>
            {state === 'loading' || deviceState === 'loading'
              ? 'Loading assignment…'
              : state === 'error'
                ? 'Assignment unavailable.'
                : deviceState === 'error'
                  ? 'Device details unavailable.'
                  : 'No device assigned.'}
          </span>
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
          window.location.hash = employeeDetailHash(
            employeeId,
            next,
            departmentContext,
            selectedDevice?.id,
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
          {visibleTabs.map((item, index) => (
            <li key={item.id}>
              {(index === 0 ||
                group(visibleTabs[index - 1].id) !== group(item.id)) && (
                <span className="employee-nav-group">
                  {
                    ['Overview', 'Monitoring', 'Security / Agent', 'History'][
                      group(item.id)
                    ]
                  }
                </span>
              )}
              <a
                href={employeeDetailHash(
                  employeeId,
                  item.id,
                  departmentContext,
                  selectedDevice?.id,
                )}
                aria-current={tab === item.id ? 'page' : undefined}
              >
                <Icon name={item.icon} size={18} />
                <span>{item.label}</span>
              </a>
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );

  return (
    <div className="emp360">
      <div className="emp360__top">
        <div className="emp360__top-content">
          <nav
            className="workspace-breadcrumbs"
            aria-label="Employee hierarchy"
          >
            <a href="#/departments">Organization</a>
            <span>/</span>
            {employee?.department_id && can('departments:view') ? (
              <a
                href={`#/departments?department=${encodeURIComponent(employee.department_id)}&section=employees`}
              >
                {departmentName}
              </a>
            ) : (
              <span>{departmentName || 'Department'}</span>
            )}
            <span>/</span>
            <a href={backHref}>Employees</a>
          </nav>
          <div className="emp360__header-identity">
            <span className="emp360__avatar" aria-hidden="true">
              {employee
                ? initials(employee.display_name ?? employee.employee_code)
                : '…'}
            </span>
            <div>
              <h1 ref={headingRef} tabIndex={-1}>
                {employee
                  ? (employee.display_name ?? employee.employee_code)
                  : state === 'error'
                    ? 'Employee unavailable'
                    : 'Employee Detail'}
              </h1>
              <p className="emp360__subtitle">Employee 360 profile</p>
            </div>
          </div>
          <dl className="emp360__header-facts">
            <div>
              <dt>Employee ID</dt>
              <dd>{employee?.employee_code ?? '—'}</dd>
            </div>
            <div>
              <dt>Category</dt>
              <dd>{employee?.category ?? '—'}</dd>
            </div>
            <div>
              <dt>Department</dt>
              <dd>{employee ? (departmentName ?? 'Unassigned') : '—'}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>
                <span
                  className={`emp360__badge${
                    employee?.status === 'inactive'
                      ? ' emp360__badge--inactive'
                      : ''
                  }`}
                >
                  {employee ? statusLabel(employee.status) : '—'}
                </span>
              </dd>
            </div>
          </dl>
        </div>
        <div className="emp360__top-actions">
          {tab === 'overview' && can('employees:view') && (
            <button
              className="emp360__back"
              type="button"
              disabled={state === 'loading' || deviceState === 'loading'}
              onClick={() => setRevision((value) => value + 1)}
            >
              Refresh device status
            </button>
          )}
          <a className="emp360__back" href={backHref}>
            <Icon name="chevron" size={16} /> {backLabel}
          </a>
          {can('employees:edit') && (
            <button
              className="emp360__edit-button"
              type="button"
              disabled={!employee}
              onClick={openEdit}
            >
              Edit Employee
            </button>
          )}
        </div>
      </div>
      {rail}
      <section
        className="emp360__main"
        ref={panelRef}
        tabIndex={-1}
        aria-busy={state === 'loading'}
      >
        <div className="emp360__panel-head">
          <div>
            <p className="emp360__panel-eyebrow">EMPLOYEE WORKSPACE</p>
            <h2>{activeTab.label}</h2>
          </div>
          <span className="emp360__scope-note">This employee only</span>
        </div>
        <p className="ops-hint" role="note">
          Device status reflects the latest server-received heartbeat, not a
          live connectivity test.
        </p>
        {state === 'ready' && devices.length > 0 && (
          <label className="employee-endpoint-select">
            Selected endpoint
            <select
              value={selectedDevice?.id ?? ''}
              onChange={(event) => {
                setDrawer(null);
                window.location.hash = employeeDetailHash(
                  employeeId,
                  tab,
                  departmentContext,
                  event.target.value,
                );
              }}
            >
              <option value="" disabled>
                Select endpoint
              </option>
              {devices.map((device) => (
                <option key={device.id} value={device.id}>
                  {device.hostname} · {device.device_uid}
                </option>
              ))}
            </select>
          </label>
        )}
        {state === 'ready' &&
        deviceState === 'ready' &&
        requestedDevice &&
        !selectedDevice ? (
          <p role="alert">
            The requested endpoint is not assigned to this employee. Select an
            assigned endpoint or return to the employee overview.
          </p>
        ) : (
          renderContent()
        )}
      </section>
      <DeviceDetailsDrawer
        deviceId={
          can('devices:view') &&
          drawer &&
          devices.some((item) => item.id === drawer.id)
            ? drawer.id
            : null
        }
        expectedEmployeeId={employeeId}
        assignmentHref={
          drawer
            ? `#/devices?device=${encodeURIComponent(drawer.id)}`
            : undefined
        }
        initialSection={drawer?.section}
        revision={revision}
        can={can}
        onClose={() => setDrawer(null)}
        onChanged={() => {
          notify('Agent credential revoked. Refreshing endpoint details.');
          setRevision((value) => value + 1);
        }}
        onAssign={(device) => {
          window.location.hash = `#/devices?device=${encodeURIComponent(device.id)}`;
        }}
        onUnassign={(device) => {
          window.location.hash = `#/devices?device=${encodeURIComponent(device.id)}`;
        }}
      />
      <dialog
        ref={editRef}
        className="ops-dialog"
        onClose={() => setEditOpen(false)}
        aria-label="Edit Employee"
      >
        {editOpen && (
          <form onSubmit={saveEmployee} noValidate>
            <h2>Edit Employee</h2>
            <p>Choose an existing department. A device is optional.</p>
            <label>
              Employee ID
              <input
                autoFocus
                maxLength={40}
                value={editDraft.employee_code ?? ''}
                onChange={(event) =>
                  setEditDraft({
                    ...editDraft,
                    employee_code: event.target.value,
                  })
                }
              />
            </label>
            <label>
              Employee name (optional)
              <input
                maxLength={160}
                value={editDraft.display_name ?? ''}
                onChange={(event) =>
                  setEditDraft({
                    ...editDraft,
                    display_name: event.target.value,
                  })
                }
              />
            </label>
            <label>
              Employee category
              <select
                value={editDraft.category ?? ''}
                onChange={(event) =>
                  setEditDraft({
                    ...editDraft,
                    category: event.target.value,
                  })
                }
              >
                {categories.map((category) => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Department
              <select
                value={editDraft.department_id ?? ''}
                onChange={(event) =>
                  setEditDraft({
                    ...editDraft,
                    department_id: event.target.value,
                  })
                }
              >
                <option value="">Select department</option>
                {departments
                  .filter((item) => item.status === 'Active')
                  .map((item) => (
                    <option value={item.id} key={item.id}>
                      {item.name}
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Status
              <select
                value={editDraft.status ?? ''}
                onChange={(event) =>
                  setEditDraft({
                    ...editDraft,
                    status: event.target.value,
                  })
                }
              >
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </label>
            {editError && (
              <p className="ops-error" role="alert">
                {editError}
              </p>
            )}
            <div className="ops-actions">
              <button
                type="button"
                disabled={editPending}
                onClick={() => setEditOpen(false)}
              >
                Cancel
              </button>
              <button
                className="ops-primary"
                type="submit"
                disabled={editPending}
              >
                {editPending ? 'Updating…' : 'Update Employee'}
              </button>
            </div>
          </form>
        )}
      </dialog>
    </div>
  );
}
