import SearchInput from './SearchInput';
import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
  getOperationalEmployees,
  mapApiDevice,
  setManagedDevices,
  type ManagedDevice,
} from '../data/operational';
import { api, apiErrorMessage } from '../lib/api/client';
import {
  countDeviceViews,
  deviceMatchesView,
  deviceViewDescriptions,
  deviceViews,
  type DeviceView,
} from '../lib/device-dashboard';
import { useToast } from './Toast';
import './operations.css';
function hashParams() {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '');
}
function requestedDevice() {
  return hashParams().get('device');
}
function deviceListHash() {
  const params = hashParams();
  params.delete('device');
  return `#/devices${params.size ? `?${params.toString()}` : ''}`;
}
function deviceDetailHash(deviceId: string) {
  const params = hashParams();
  params.set('device', deviceId);
  return `#/devices?${params.toString()}`;
}
function updateDeviceRoute(key: string, value: string) {
  const params = hashParams();
  if (value) params.set(key, value);
  else params.delete(key);
  window.location.hash = `#/devices${params.size ? `?${params.toString()}` : ''}`;
}
function requestedView(): DeviceView {
  const params = hashParams();
  const status = params.get('status')?.toLowerCase();
  if (status === 'assigned' || params.get('assignment') === 'assigned')
    return 'Assigned';
  if (status === 'unassigned' || params.get('assignment') === 'unassigned')
    return 'Unassigned';
  const matched = deviceViews.find((view) => view.toLowerCase() === status);
  if (matched) return matched;
  return 'All Devices';
}
export default function Devices({
  headingRef,
  can,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  can: (permission: string) => boolean;
}) {
  const [devices, setDevices] = useState(getManagedDevices);
  const [view, setView] = useState<DeviceView>(requestedView);
  const [selectedId, setSelectedId] = useState(requestedDevice);
  const [assignOpen, setAssignOpen] = useState(false);
  const [removeOpen, setRemoveOpen] = useState(false);
  const [employeeId, setEmployeeId] = useState('');
  const [employeeSearch, setEmployeeSearch] = useState('');
  const [assignmentConfirmed, setAssignmentConfirmed] = useState(false);
  const [error, setError] = useState('');
  const [search, setSearch] = useState(() => hashParams().get('q') ?? '');
  const [departmentFilter, setDepartmentFilter] = useState(
    () => hashParams().get('department') ?? '',
  );
  const [employeeFilter, setEmployeeFilter] = useState(
    () => hashParams().get('employee') ?? '',
  );
  const [loadError, setLoadError] = useState('');
  const [loading, setLoading] = useState(true);
  const assignRef = useRef<HTMLDialogElement>(null);
  const removeRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const departments = getOperationalDepartments();
  const employees = getOperationalEmployees();
  const chosenEmployee = employees.find(
    (employee) => employee.id === employeeId,
  );
  const matchingEmployees = employees.filter((employee) =>
    [employee.employeeCode, employee.name]
      .join(' ')
      .toLowerCase()
      .includes(employeeSearch.trim().toLowerCase()),
  );
  const selected = devices.find(
    (device) =>
      device.id === selectedId &&
      (!employeeFilter || device.assignment?.employeeId === employeeFilter) &&
      (!departmentFilter ||
        device.assignment?.departmentId === departmentFilter),
  );
  const counts = countDeviceViews(devices);
  const listed = devices.filter(
    (device) =>
      (!employeeFilter || device.assignment?.employeeId === employeeFilter) &&
      (!departmentFilter ||
        device.assignment?.departmentId === departmentFilter) &&
      deviceMatchesView(device, view) &&
      [
        device.id,
        device.deviceUid,
        device.hostname,
        device.ipAddress,
        device.os,
        device.assignment?.employeeCode ?? '',
      ]
        .join(' ')
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  useEffect(() => {
    const onHash = () => {
      setSelectedId(requestedDevice());
      setView(requestedView());
      setDepartmentFilter(hashParams().get('department') ?? '');
      setEmployeeFilter(hashParams().get('employee') ?? '');
      setSearch(hashParams().get('q') ?? '');
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    let current = true;
    setLoading(true);
    const timer = window.setTimeout(() => {
      void api
        .devices({
          employeeId: employeeFilter,
          departmentId: departmentFilter,
          q: search,
        })
        .then((records) => {
          if (!current) return;
          setDevices(records.map(mapApiDevice));
          setLoadError('');
          setLoading(false);
        })
        .catch((requestError) => {
          if (!current) return;
          setDevices([]);
          setLoadError(apiErrorMessage(requestError));
          setLoading(false);
        });
    }, 180);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [departmentFilter, employeeFilter, search]);
  useEffect(() => {
    if (assignOpen && !assignRef.current?.open) assignRef.current?.showModal();
    if (!assignOpen && assignRef.current?.open) assignRef.current.close();
  }, [assignOpen]);
  useEffect(() => {
    if (removeOpen && !removeRef.current?.open) removeRef.current?.showModal();
    if (!removeOpen && removeRef.current?.open) removeRef.current.close();
  }, [removeOpen]);
  function openAssign(device?: ManagedDevice) {
    if (!can('devices:edit')) return;
    setSelectedId(device?.id ?? null);
    setEmployeeId(device?.assignment?.employeeId ?? '');
    setEmployeeSearch('');
    setAssignmentConfirmed(false);
    setError('');
    setAssignOpen(true);
  }
  async function assign(event: FormEvent) {
    event.preventDefault();
    if (!can('devices:edit')) return;
    if (!selected) {
      setError('An enrolled device must be selected before assignment.');
      return;
    }
    if (!employees.some((item) => item.id === employeeId)) {
      setError('Choose an existing employee before assigning this device.');
      return;
    }
    if (!assignmentConfirmed) {
      setError('Confirm the selected employee before assignment.');
      return;
    }
    try {
      const saved = await api.assignDevice(
        selected.id,
        { employee_id: employeeId },
        Boolean(selected.assignment),
      );
      const mapped = mapApiDevice(saved);
      const next = devices.map((device) =>
        device.id === selected.id ? mapped : device,
      );
      setDevices(next);
      setManagedDevices(next);
      setAssignOpen(false);
      notify(selected.assignment ? 'Assignment updated' : 'Device assigned');
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }
  async function unassignDevice() {
    if (!can('devices:edit')) return;
    if (!selected?.assignment) return;
    try {
      await api.unassignDevice(selected.id);
      const next = devices.map((device) =>
        device.id === selected.id
          ? {
              ...device,
              assignment: null,
              enrollmentStatus: 'Unassigned' as const,
            }
          : device,
      );
      setDevices(next);
      setManagedDevices(next);
      setRemoveOpen(false);
      notify('Device unassigned. Assignment history remains auditable.');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }
  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">ORGANIZATION / DEVICES</p>
          <h1 ref={headingRef} tabIndex={-1}>
            {selected?.hostname || 'Devices'}
          </h1>
          <p className="page__description">
            Enrolled machines, connection status, and administrative
            assignments.
          </p>
        </div>
      </div>
      {loadError ? (
        <p className="ops-error" role="alert">
          Device inventory unavailable: {loadError}
        </p>
      ) : null}
      {selected ? (
        <>
          <a className="ops__back" href={deviceListHash()}>
            ← All devices
          </a>
          <section className="ops-hero">
            <div>
              <span className="ops-kicker">MANAGED DEVICE</span>
              <h2>{selected.hostname || selected.id}</h2>
              <p>
                {selected.id} · {selected.connectionStatus} ·{' '}
                {selected.enrollmentStatus}
              </p>
            </div>
            <div className="ops-actions">
              <button
                className="ops-primary"
                disabled={!can('devices:edit')}
                onClick={() => openAssign(selected)}
              >
                Manage Assignment
              </button>
              {selected.assignment && (
                <button
                  className="ops-danger"
                  disabled={!can('devices:edit')}
                  onClick={() => setRemoveOpen(true)}
                >
                  Unassign Device
                </button>
              )}
            </div>
          </section>
          <section className="ops-panel">
            <h2>Device information</h2>
            <div className="ops-facts">
              {[
                ['Stable device ID', selected.id],
                ['Agent identity', selected.deviceUid],
                ['Hostname', selected.hostname || '—'],
                [
                  'Local IP addresses',
                  selected.localIpAddresses.join(', ') || 'Not reported',
                ],
                [
                  'Server-observed IP',
                  selected.observedSourceIp || 'Not available',
                ],
                [
                  'Inventory updated',
                  selected.inventoryUpdatedAt || 'Not reported',
                ],
                ['Inventory status', selected.inventoryStatus],
                ['Operating System', selected.os || '—'],
                ['OS Version', selected.osVersion || 'Not reported'],
                ['Architecture', selected.architecture || 'Not reported'],
                ['Hardware', 'Not reported by current agent contract'],
                ['Agent Version', selected.agentVersion || '—'],
                ['Agent health', selected.agentHealth],
                ['Service status', selected.serviceStatus],
                ['Policy sync', selected.policySyncStatus],
                [
                  'Queue depth',
                  selected.queueDepth?.toString() ?? 'Not reported',
                ],
                [
                  'Diagnostic codes',
                  selected.diagnosticCodes.join(', ') || 'None reported',
                ],
                ['First Seen', selected.firstSeen || '—'],
                ['Last Seen', selected.lastSeen || '—'],
                ['Enrollment', selected.enrollmentStatus],
              ].map(([label, value]) => (
                <div key={label}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
            <h3>Assignment</h3>
            {selected.assignment ? (
              <p>
                <a
                  href={`#/employees/${encodeURIComponent(selected.assignment.employeeId)}`}
                >
                  {selected.assignment.employeeCode}
                </a>
                {' · '}
                {departments.find(
                  (item) => item.id === selected.assignment?.departmentId,
                )?.name ?? 'Unknown department'}
                {' · '}
                {selected.assignment.category}
                {selected.assignment.displayName !==
                selected.assignment.employeeCode
                  ? ` · ${selected.assignment.displayName}`
                  : ''}
              </p>
            ) : (
              <p>No employee assigned.</p>
            )}
            <h3>User Sessions</h3>
            {selected.observedSessions.length ? (
              <div className="ops-table">
                <table>
                  <thead>
                    <tr>
                      <th>Username</th>
                      <th>Session</th>
                      <th>First Seen</th>
                      <th>Last Active</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selected.observedSessions.map((session) => (
                      <tr key={session.sessionId}>
                        <td>{session.username}</td>
                        <td>{session.sessionId}</td>
                        <td>{session.firstSeen}</td>
                        <td>{session.lastActive}</td>
                        <td>{session.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p>No user sessions observed.</p>
            )}
            <p className="ops-hint">
              A machine-level agent can observe multiple authorized OS user
              sessions. Administrative assignment is separate from those
              sessions.
            </p>
          </section>
          <section className="ops-panel">
            <h2>Monitoring</h2>
            <p>
              No activity, screenshots, USB events, or live session available.
            </p>
            <a
              href={`#/live-view?device=${encodeURIComponent(selected.id)}${selected.assignment ? `&employee=${encodeURIComponent(selected.assignment.employeeId)}` : ''}`}
            >
              Open Live View →
            </a>
          </section>
        </>
      ) : (
        <>
          <div
            className="ops-metrics ops-metrics--devices"
            aria-label="Device categories"
          >
            {deviceViews.map((item) => (
              <button
                key={item}
                type="button"
                className="ops-metric-button"
                aria-pressed={view === item}
                aria-label={`${item}: ${loading || loadError ? 'count unavailable' : counts[item]}. ${deviceViewDescriptions[item]}`}
                onClick={() => {
                  setView(item);
                  updateDeviceRoute(
                    'status',
                    item === 'All Devices' ? '' : item.toLowerCase(),
                  );
                }}
              >
                <span>
                  {item === 'Assigned' || item === 'Unassigned'
                    ? `${item} Devices`
                    : item}
                </span>
                <strong>{loading || loadError ? '—' : counts[item]}</strong>
                <small>{deviceViewDescriptions[item]}</small>
              </button>
            ))}
          </div>
          <div
            className="ops-tabs"
            role="tablist"
            aria-label="Device inventory views"
          >
            {deviceViews.map((item) => (
              <button
                key={item}
                role="tab"
                type="button"
                aria-selected={view === item}
                onClick={() => {
                  setView(item);
                  updateDeviceRoute(
                    'status',
                    item === 'All Devices' ? '' : item.toLowerCase(),
                  );
                }}
              >
                {item}
              </button>
            ))}
          </div>
          <section className="ops-panel" role="tabpanel">
            <div className="ops-filters">
              <SearchInput
                label="Search devices"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  updateDeviceRoute('q', event.target.value);
                }}
                placeholder="Hostname, IP, device ID or Employee ID"
              />
              <label>
                Department
                <select
                  value={departmentFilter}
                  onChange={(event) =>
                    updateDeviceRoute('department', event.target.value)
                  }
                >
                  <option value="">All departments</option>
                  {departments.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Employee
                <select
                  value={employeeFilter}
                  onChange={(event) =>
                    updateDeviceRoute('employee', event.target.value)
                  }
                >
                  <option value="">All employees</option>
                  {employees.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name} · {item.employeeCode}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {loading ? (
              <p role="status">Loading device inventory…</p>
            ) : loadError ? null : listed.length ? (
              <div className="ops-table">
                <table>
                  <thead>
                    <tr>
                      <th>Device</th>
                      <th>Hostname</th>
                      <th>Assigned employee</th>
                      <th>Department</th>
                      <th>Observed IP</th>
                      <th>OS</th>
                      <th>Agent</th>
                      <th>First Seen</th>
                      <th>Last heartbeat</th>
                      <th>Enrollment</th>
                      <th>Connection</th>
                      <th>Agent health</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {listed.map((device) => (
                      <tr key={device.id}>
                        <td>
                          <a href={deviceDetailHash(device.id)}>{device.id}</a>
                        </td>
                        <td>{device.hostname}</td>
                        <td>
                          {device.assignment?.employeeCode ?? 'Unassigned'}
                        </td>
                        <td>
                          {device.assignment
                            ? (departments.find(
                                (department) =>
                                  department.id ===
                                  device.assignment?.departmentId,
                              )?.name ?? 'Unknown department')
                            : '—'}
                        </td>
                        <td>{device.ipAddress}</td>
                        <td>{device.os}</td>
                        <td>{device.agentVersion}</td>
                        <td>{device.firstSeen}</td>
                        <td>{device.lastSeen || 'Never received'}</td>
                        <td>{device.enrollmentStatus}</td>
                        <td>{device.connectionStatus}</td>
                        <td>
                          {deviceMatchesView(device, 'Needs Attention')
                            ? `${device.agentHealth} · Needs attention`
                            : device.agentHealth}
                        </td>
                        <td>
                          <button
                            disabled={!can('devices:edit')}
                            onClick={() => openAssign(device)}
                          >
                            {device.assignment ? 'Manage' : 'Assign'}
                          </button>{' '}
                          {device.assignment && (
                            <button
                              disabled={!can('devices:edit')}
                              onClick={() => {
                                if (!can('devices:edit')) return;
                                setSelectedId(device.id);
                                setRemoveOpen(true);
                              }}
                            >
                              Unassign
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="ops-empty ops-empty--flat">
                <span className="ops-empty__icon">▣</span>
                <h2>
                  {view === 'All Devices'
                    ? 'No enrolled devices.'
                    : `No ${view.toLowerCase()} devices.`}
                </h2>
                <p>
                  Devices will appear after the authorized LingaaSys360 Agent is
                  deployed and enrolled during the approved agent phase.
                </p>
                <a href="#/agent-management">View Agent Readiness</a>
              </div>
            )}
          </section>
        </>
      )}
      <dialog
        ref={assignRef}
        className="ops-dialog"
        onClose={() => setAssignOpen(false)}
        aria-label="Assign Managed Device"
      >
        {assignOpen && (
          <form onSubmit={assign} noValidate>
            <h2>Assign Managed Device</h2>
            <p>
              Choose an existing employee. Their current department is used for
              the assignment.
            </p>
            <div className="ops-facts">
              {[
                ['Device', selected?.id || 'No enrolled device selected'],
                ['Hostname', selected?.hostname || '—'],
                ['IP', selected?.ipAddress || '—'],
                ['OS', selected?.os || '—'],
              ].map(([label, value]) => (
                <div key={label}>
                  <span>{label}</span>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
            <label>
              Search Employee ID or name
              <input
                value={employeeSearch}
                onChange={(event) => {
                  setEmployeeSearch(event.target.value);
                  setEmployeeId('');
                  setAssignmentConfirmed(false);
                }}
                placeholder="Employee ID or name"
                autoComplete="off"
              />
            </label>
            <label>
              Existing employee
              <select
                value={employeeId}
                onChange={(event) => {
                  setEmployeeId(event.target.value);
                  setAssignmentConfirmed(false);
                }}
              >
                <option value="">Select employee</option>
                {matchingEmployees.map((item) => (
                  <option value={item.id} key={item.id}>
                    {item.employeeCode} ·{' '}
                    {departments.find(
                      (department) => department.id === item.departmentId,
                    )?.name ?? 'Unknown department'}{' '}
                    · {item.category}
                  </option>
                ))}
              </select>
            </label>
            {chosenEmployee && (
              <div className="ops-facts" aria-live="polite">
                <div>
                  <span>Employee ID</span>
                  <strong>{chosenEmployee.employeeCode}</strong>
                </div>
                <div>
                  <span>Department</span>
                  <strong>
                    {departments.find(
                      (item) => item.id === chosenEmployee.departmentId,
                    )?.name ?? 'Unknown department'}
                  </strong>
                </div>
                <div>
                  <span>Category</span>
                  <strong>{chosenEmployee.category}</strong>
                </div>
                {chosenEmployee.displayName && (
                  <div>
                    <span>Name</span>
                    <strong>{chosenEmployee.displayName}</strong>
                  </div>
                )}
              </div>
            )}
            <label>
              <input
                type="checkbox"
                checked={assignmentConfirmed}
                onChange={(event) =>
                  setAssignmentConfirmed(event.target.checked)
                }
                disabled={!chosenEmployee}
              />{' '}
              Confirm this employee for the device assignment
            </label>
            {error && (
              <p role="alert" className="ops-error">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button type="button" onClick={() => setAssignOpen(false)}>
                Cancel
              </button>
              <button
                className="ops-primary"
                disabled={
                  !selected ||
                  !can('devices:edit') ||
                  !chosenEmployee ||
                  !assignmentConfirmed
                }
              >
                {selected?.assignment ? 'Update Assignment' : 'Assign Device'}
              </button>
            </div>
            {!selected && (
              <p className="ops-hint">
                Assignment becomes available when an enrolled device is
                selected. No device is created by this form.
              </p>
            )}
          </form>
        )}
      </dialog>
      <dialog
        ref={removeRef}
        className="ops-dialog"
        onClose={() => setRemoveOpen(false)}
        aria-label="Confirm device unassignment"
      >
        <h2>Unassign this device?</h2>
        <p>
          The device remains enrolled and its assignment history remains
          available for authorized auditing.
        </p>
        <div className="ops-actions">
          <button type="button" onClick={() => setRemoveOpen(false)}>
            Cancel
          </button>
          <button
            type="button"
            className="ops-danger"
            disabled={!can('devices:edit')}
            onClick={unassignDevice}
          >
            Unassign Device
          </button>
        </div>
      </dialog>
    </div>
  );
}
