import { pollRead } from '../lib/read-polling';
import SearchInput from './SearchInput';
import DeviceDetailsDrawer from './DeviceDetailsDrawer';
import { employeeDetailHash } from '../lib/routes';
import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
  getOperationalEmployees,
  mapApiDepartment,
  mapApiDevice,
  setManagedDevices,
  type ManagedDevice,
} from '../data/operational';
import {
  api,
  ApiError,
  apiErrorMessage,
  type ApiEmployee,
  type DeviceDirectory,
} from '../lib/api/client';
import {
  countDeviceViews,
  deviceMatchesView,
  deviceViewDescriptions,
  deviceViews,
  dashboardViews,
  type DeviceView,
} from '../lib/device-dashboard';
import { useToast } from './Toast';
import './operations.css';
function inventoryRoute() {
  return window.location.hash.split('?')[0] === '#/dashboard'
    ? '#/dashboard'
    : '#/devices';
}
function hashParams() {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '');
}
function requestedDevice() {
  return hashParams().get('device');
}
function deviceListHash() {
  const params = hashParams();
  params.delete('device');
  return `${inventoryRoute()}${params.size ? `?${params.toString()}` : ''}`;
}
function deviceDetailHash(deviceId: string) {
  const params = hashParams();
  params.set('device', deviceId);
  return `${inventoryRoute()}?${params.toString()}`;
}
function updateDeviceRoute(key: string, value: string) {
  const params = hashParams();
  // Department and employee are independent server-side filters; changing one
  // must not silently discard the other.
  if (key === 'status') params.delete('assignment');
  if (value) params.set(key, value);
  else params.delete(key);
  window.location.hash = `${inventoryRoute()}${params.size ? `?${params.toString()}` : ''}`;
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
  compact = false,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  compact?: boolean;
  can: (permission: string) => boolean;
}) {
  const [devices, setDevices] = useState(getManagedDevices);
  const [view, setView] = useState<DeviceView>(requestedView);
  const [selectedId, setSelectedId] = useState(requestedDevice);
  const [assignOpen, setAssignOpen] = useState(false);
  const [assignedWorkspace, setAssignedWorkspace] = useState<string | null>(
    null,
  );
  const [assignmentDevice, setAssignmentDevice] =
    useState<ManagedDevice | null>(null);
  const [removeTarget, setRemoveTarget] = useState<ManagedDevice | null>(null);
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
  const [departments, setDepartments] = useState(getOperationalDepartments);
  const [directoryError, setDirectoryError] = useState('');
  const [directoryLoading, setDirectoryLoading] = useState(false);
  const [assignmentDepartment, setAssignmentDepartment] = useState('');
  const [assignmentEmployees, setAssignmentEmployees] = useState<ApiEmployee[]>(
    [],
  );
  const [employeesLoading, setEmployeesLoading] = useState(false);
  const [employeesError, setEmployeesError] = useState('');
  const [assignmentBusy, setAssignmentBusy] = useState(false);
  const assignmentInFlight = useRef(false);
  const canReadDepartments = can('departments:view');
  const canReadEmployees = can('employees:view');
  const [employees, setFilterEmployees] = useState(() =>
    getOperationalEmployees().map((item) => ({
      id: item.id,
      name: item.name,
      employeeCode: item.employeeCode,
      departmentId: item.departmentId,
    })),
  );
  useEffect(() => {
    if (!canReadEmployees) return;
    let current = true;
    api
      .employees()
      .then((items) => {
        if (current)
          setFilterEmployees(
            items.map((item) => ({
              id: item.id,
              name: item.display_name ?? item.employee_code,
              employeeCode: item.employee_code,
              departmentId: item.department_id,
            })),
          );
      })
      .catch((reason) => current && setDirectoryError(apiErrorMessage(reason)));
    return () => {
      current = false;
    };
  }, [canReadEmployees]);
  const chosenEmployee = assignmentEmployees.find(
    (employee) =>
      employee.id === employeeId &&
      employee.department_id === assignmentDepartment,
  );
  const matchingEmployees = assignmentEmployees.filter((employee) =>
    [
      employee.employee_code,
      employee.ec_number ?? '',
      employee.display_name ?? '',
    ]
      .join(' ')
      .toLowerCase()
      .includes(employeeSearch.trim().toLowerCase()),
  );
  const [directory, setDirectory] = useState<DeviceDirectory | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const counts = directory?.counts ?? countDeviceViews(devices);
  useEffect(() => {
    if (!canReadDepartments) return;
    let current = true;
    setDirectoryLoading(true);
    api
      .departments()
      .then((items) => {
        if (current) {
          setDepartments(items.map(mapApiDepartment));
          setDirectoryError('');
        }
      })
      .catch((reason) => {
        if (current) setDirectoryError(apiErrorMessage(reason));
      })
      .finally(() => {
        if (current) setDirectoryLoading(false);
      });
    return () => {
      current = false;
    };
  }, [canReadDepartments, assignOpen]);
  useEffect(() => {
    let current = true;
    setAssignmentEmployees([]);
    setEmployeesError('');
    if (!assignOpen || !assignmentDepartment || !canReadEmployees) {
      setEmployeesLoading(false);
      return;
    }
    setEmployeesLoading(true);
    api
      .employees({ departmentId: assignmentDepartment })
      .then((items) => {
        if (current)
          setAssignmentEmployees(
            items.filter((item) => item.department_id === assignmentDepartment),
          );
      })
      .catch((reason) => {
        if (current) setEmployeesError(apiErrorMessage(reason));
      })
      .finally(() => {
        if (current) setEmployeesLoading(false);
      });
    return () => {
      current = false;
    };
  }, [assignOpen, assignmentDepartment, canReadEmployees]);
  const listed = directory
    ? devices
    : devices.filter(
        (device) =>
          (!employeeFilter ||
            device.assignment?.employeeId === employeeFilter) &&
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
    setPageNumber(1);
  }, [departmentFilter, employeeFilter, search, view]);
  useEffect(
    () =>
      pollRead({
        initialDelay: 180,
        enabled: !assignOpen && !removeOpen,
        load: (signal) =>
          api
            .deviceDirectory(
              {
                employeeId: employeeFilter,
                departmentId: departmentFilter,
                q: search,
                view,
                page: pageNumber,
              },
              signal,
            )
            .then((result) => ({ items: result.items, directory: result })),
        onStart: () => setLoading(true),
        onValue: (result) => {
          if (
            result.directory &&
            !result.items.length &&
            result.directory.total &&
            pageNumber > 1
          ) {
            setPageNumber(
              Math.max(
                1,
                Math.ceil(result.directory.total / result.directory.page_size),
              ),
            );
          } else {
            setDevices(result.items.map(mapApiDevice));
            setDirectory(result.directory);
          }
          setLoadError('');
        },
        onError: (requestError) => {
          setDevices([]);
          setLoadError(apiErrorMessage(requestError));
          return !(
            requestError instanceof ApiError &&
            [401, 403, 429].includes(requestError.status)
          );
        },
        onSettled: () => setLoading(false),
      }),
    [
      departmentFilter,
      employeeFilter,
      search,
      view,
      pageNumber,
      refresh,
      assignOpen,
      removeOpen,
    ],
  );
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
    setAssignmentDevice(device ?? null);
    setEmployeeId(device?.assignment?.employeeId ?? '');
    setAssignmentDepartment(device?.assignment?.departmentId ?? '');
    setAssignmentEmployees([]);
    setEmployeeSearch('');
    setAssignmentConfirmed(false);
    setError('');
    setAssignOpen(true);
  }
  async function assign(event: FormEvent) {
    const selected = assignmentDevice;
    event.preventDefault();
    if (!can('devices:edit')) return;
    if (assignmentInFlight.current) return;
    if (!selected) {
      setError('An enrolled device must be selected before assignment.');
      return;
    }
    if (
      !chosenEmployee ||
      chosenEmployee.status !== 'active' ||
      employeesLoading ||
      employeesError ||
      directoryLoading ||
      directoryError ||
      !departments.some(
        (item) => item.id === assignmentDepartment && item.status === 'Active',
      )
    ) {
      setError('Choose an existing employee before assigning this device.');
      return;
    }
    if (!assignmentConfirmed) {
      setError('Confirm the selected employee before assignment.');
      return;
    }
    assignmentInFlight.current = true;
    setAssignmentBusy(true);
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
      setManagedDevices([
        ...getManagedDevices().filter(
          (item) => !next.some((record) => record.id === item.id),
        ),
        ...next,
      ]);
      setRefresh((value) => value + 1);
      setAssignOpen(false);
      if (saved.employee_id && canReadEmployees)
        setAssignedWorkspace(
          employeeDetailHash(
            saved.employee_id,
            'overview',
            saved.department_id,
            saved.id,
          ),
        );
      notify(selected.assignment ? 'Assignment updated' : 'Device assigned');
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      assignmentInFlight.current = false;
      setAssignmentBusy(false);
    }
  }
  async function unassignDevice() {
    const selected = removeTarget;
    if (assignmentInFlight.current) return;
    if (!can('devices:edit')) return;
    if (!selected?.assignment) return;
    assignmentInFlight.current = true;
    setAssignmentBusy(true);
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
      setManagedDevices([
        ...getManagedDevices().filter(
          (item) => !next.some((record) => record.id === item.id),
        ),
        ...next,
      ]);
      setRefresh((value) => value + 1);
      setRemoveOpen(false);
      notify('Device unassigned. Assignment history remains auditable.');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    } finally {
      assignmentInFlight.current = false;
      setAssignmentBusy(false);
    }
  }
  return (
    <div
      className={`ops devices-page${compact ? ' devices-page--compact' : ''}`}
    >
      <div className="ops__heading">
        <div>
          {!compact && <p className="page__eyebrow">ORGANIZATION / DEVICES</p>}
          {compact ? (
            <h2>Device quick access</h2>
          ) : (
            <h1 ref={headingRef} tabIndex={-1}>
              Devices
            </h1>
          )}
          <p className="page__description">
            {compact
              ? 'Preview of up to five devices. Use Device Inventory for search, filters and the full list.'
              : 'Enrolled machines, connection status, and administrative assignments.'}
          </p>
        </div>
        {compact && (
          <a className="nav-action" href="#/devices">
            View all devices →
          </a>
        )}
      </div>
      <div className="ops-actions">
        <button
          type="button"
          disabled={loading}
          onClick={() => setRefresh((value) => value + 1)}
        >
          Refresh devices
        </button>
        {directory && (
          <small>
            Updated {new Date(directory.as_of).toLocaleTimeString()}. Counts
            follow search and department/employee filters; views overlap.
          </small>
        )}
      </div>
      {loadError ? (
        <p className="ops-error" role="alert">
          Device inventory unavailable: {loadError}
        </p>
      ) : null}
      <>
        {!compact && (
          <div
            className="ops-metrics ops-metrics--devices"
            aria-label="Device categories"
          >
            {dashboardViews.map((item) => (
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
                <span>{item === 'Assigned' ? `${item} Devices` : item}</span>
                <strong>{loading || loadError ? '—' : counts[item]}</strong>
                <small>{deviceViewDescriptions[item]}</small>
              </button>
            ))}
          </div>
        )}
        {!compact && (
          <div
            className="ops-tabs"
            role="group"
            aria-label="Device inventory views"
          >
            {(
              [
                'All Devices',
                'Unassigned',
                'Assigned',
                'Needs Attention',
              ] as const
            ).map((item) => (
              <button
                key={item}
                type="button"
                aria-pressed={view === item}
                onClick={() => {
                  setView(item);
                  updateDeviceRoute(
                    'status',
                    item === 'All Devices' ? '' : item.toLowerCase(),
                  );
                }}
              >
                {item}{' '}
                <span className="inventory-tab-count">
                  {loading || loadError ? 'Unavailable' : counts[item]}
                </span>
              </button>
            ))}
          </div>
        )}
        <section className="ops-panel">
          {!compact && (
            <div className="ops-filters">
              <SearchInput
                label="Search devices"
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  updateDeviceRoute('q', event.target.value);
                }}
                placeholder="Hostname, IP, device ID, employee name / ID / EC"
              />
              <label>
                Connectivity
                <select
                  aria-label="Connectivity"
                  value={
                    ['Online', 'Offline', 'Stale', 'Never Connected'].includes(
                      view,
                    )
                      ? view
                      : ''
                  }
                  onChange={(event) =>
                    updateDeviceRoute(
                      'status',
                      event.target.value.toLowerCase(),
                    )
                  }
                >
                  <option value="">All connectivity</option>
                  {(
                    ['Online', 'Offline', 'Stale', 'Never Connected'] as const
                  ).map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
              </label>
              <label>
                Department
                <select
                  aria-label="Department"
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
                  aria-label="Employee"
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
          )}
          {loading ? (
            <p role="status">Loading device inventory…</p>
          ) : loadError ? null : listed.length ? (
            <div
              className="ops-table devices-table"
              role="region"
              tabIndex={0}
              aria-label="Device inventory table"
            >
              <table>
                <thead>
                  <tr>
                    <th>Device / Hostname</th>
                    <th>Assigned employee</th>
                    <th>Department</th>
                    <th>IP Address</th>
                    <th>Operating System</th>
                    <th>Agent Status</th>
                    <th>Last heartbeat</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {(compact ? listed.slice(0, 5) : listed).map((device) => (
                    <tr
                      key={device.id}
                      aria-selected={selectedId === device.id}
                    >
                      <td data-label="Device">
                        <a
                          title={`${device.hostname} · ${device.id}`}
                          aria-label={`Open endpoint details for ${device.hostname || device.deviceUid}`}
                          aria-current={
                            selectedId === device.id ? 'true' : undefined
                          }
                          href={deviceDetailHash(device.id)}
                        >
                          {device.hostname || device.deviceUid}
                        </a>
                        <small title={device.id}>{device.id}</small>
                        <small title={device.deviceUid}>
                          Agent UID: {device.deviceUid}
                        </small>
                        <small>
                          {[device.os, device.osVersion]
                            .filter(Boolean)
                            .join(' ') || 'OS not reported'}
                        </small>
                      </td>
                      <td
                        data-label="Assigned employee"
                        title={device.assignment?.displayName}
                      >
                        {device.assignment?.displayName ?? 'Unassigned'}
                        {device.assignment && (
                          <small>{device.assignment.employeeCode}</small>
                        )}
                      </td>
                      <td data-label="Department">
                        {device.assignment
                          ? (device.assignment.departmentName ??
                            departments.find(
                              (department) =>
                                department.id ===
                                device.assignment?.departmentId,
                            )?.name ??
                            'Unknown department')
                          : '—'}
                      </td>
                      <td data-label="IP address" title={device.ipAddress}>
                        {device.ipAddress ? (
                          <a
                            href={deviceDetailHash(device.id)}
                            aria-label={`Open ${device.hostname} at ${device.ipAddress}`}
                          >
                            {device.ipAddress}
                          </a>
                        ) : (
                          'Not reported'
                        )}
                      </td>
                      <td data-label="Operating system" title={device.os}>
                        {device.os || 'Not reported'}
                      </td>
                      <td
                        data-label="Agent status"
                        title={`Agent ${device.agentVersion || 'not reported'} · ${device.enrollmentStatus}`}
                      >
                        <span
                          className={`endpoint-badge ${device.connectionStatus === 'Online' ? 'endpoint-badge--online' : device.connectionStatus === 'Offline' ? 'endpoint-badge--offline' : 'endpoint-badge--attention'}`}
                        >
                          {device.connectionStatus}
                        </span>
                        <small>
                          Agent {device.agentVersion || 'Not reported'}
                        </small>
                        <small>Enrollment: {device.enrollmentStatus}</small>
                        <small>Reported health: {device.agentHealth}</small>
                      </td>
                      <td data-label="Last heartbeat">
                        {device.lastSeen || 'Never received'}
                      </td>
                      <td data-label="Actions">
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
                              setRemoveTarget(device);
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
                {search || departmentFilter || employeeFilter
                  ? 'No devices match these filters.'
                  : view === 'All Devices'
                    ? 'No enrolled devices.'
                    : `No ${view.toLowerCase()} devices.`}
              </h2>
              {search || departmentFilter || employeeFilter ? (
                <>
                  <p>
                    Try a different search or clear the filters to see devices
                    in your authorized scope.
                  </p>
                  <button
                    type="button"
                    onClick={() => {
                      window.location.hash = inventoryRoute();
                    }}
                  >
                    Clear filters
                  </button>
                </>
              ) : (
                <>
                  <p>
                    Devices will appear after authorized installation and
                    enrollment. Opening this page does not deploy an agent.
                  </p>
                  {can('agents:view') && (
                    <a href="#/agent-management">View Agent Readiness</a>
                  )}
                </>
              )}
            </div>
          )}
        </section>
      </>
      {directory && !compact && (
        <nav className="directory-pagination" aria-label="Device pages">
          <span>
            {directory.total} matching devices - Page {pageNumber} of{' '}
            {Math.max(1, Math.ceil(directory.total / directory.page_size))}
          </span>
          <button
            disabled={loading || pageNumber === 1}
            onClick={() => setPageNumber((value) => value - 1)}
          >
            Previous
          </button>
          <button
            disabled={
              loading || pageNumber * directory.page_size >= directory.total
            }
            onClick={() => setPageNumber((value) => value + 1)}
          >
            Next
          </button>
        </nav>
      )}
      {directory && compact && !loading && !loadError && (
        <p className="ops-hint">
          Showing {Math.min(5, listed.length)} of {directory.total} matching
          devices. The full inventory includes all authorized records.
        </p>
      )}
      {assignedWorkspace && (
        <p role="status" className="ops-panel">
          Assignment saved.{' '}
          <a className="nav-action" href={assignedWorkspace}>
            Open assigned Employee 360
          </a>
        </p>
      )}
      <DeviceDetailsDrawer
        deviceId={selectedId}
        revision={refresh}
        can={can}
        onChanged={() => {
          notify(
            'Agent credential revoked. Replacement enrollment is required to reconnect.',
          );
          setRefresh((value) => value + 1);
        }}
        onClose={() => {
          window.location.hash = deviceListHash();
        }}
        onAssign={openAssign}
        onUnassign={(device) => {
          setRemoveTarget(device);
          setRemoveOpen(true);
        }}
      />
      <dialog
        ref={assignRef}
        className="ops-dialog device-assignment-dialog"
        onCancel={(event) => {
          if (assignmentBusy) event.preventDefault();
        }}
        onClose={() => setAssignOpen(false)}
        aria-label="Assign Managed Device"
      >
        {assignOpen && (
          <form onSubmit={assign} noValidate>
            <h2>Assign Managed Device</h2>
            <div className="device-assignment-body">
              <div className="ops-facts">
                {[
                  [
                    'Device',
                    assignmentDevice?.id || 'No enrolled device selected',
                  ],
                  ['Hostname', assignmentDevice?.hostname || '—'],
                ].map(([label, value]) => (
                  <div key={label}>
                    <span>{label}</span>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
              {!canReadDepartments || !canReadEmployees ? (
                <p role="alert">
                  Department and employee view permissions are required to
                  select an assignment.
                </p>
              ) : null}
              {directoryError && (
                <p role="alert" className="ops-error">
                  {directoryError}
                </p>
              )}
              <div className="device-assignment-field">
                <label htmlFor="device-assignment-department">
                  Department *
                </label>
                <select
                  id="device-assignment-department"
                  required
                  value={assignmentDepartment}
                  disabled={
                    assignmentBusy || directoryLoading || !canReadDepartments
                  }
                  onChange={(event) => {
                    if (event.target.value === assignmentDepartment) return;
                    setAssignmentDepartment(event.target.value);
                    setEmployeeId('');
                    setAssignmentConfirmed(false);
                    setAssignmentEmployees([]);
                    setEmployeeSearch('');
                  }}
                >
                  <option value="">
                    {directoryLoading
                      ? 'Loading departments…'
                      : 'Select department'}
                  </option>
                  {departments
                    .filter((item) => item.status === 'Active')
                    .map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                </select>
              </div>
              {!directoryLoading &&
                !directoryError &&
                canReadDepartments &&
                !departments.length && (
                  <p>
                    No departments found.{' '}
                    {can('departments:create') && (
                      <a href="#/departments">Open Departments</a>
                    )}
                  </p>
                )}
              <label>
                Search Employee ID, EC number or name
                <input
                  value={employeeSearch}
                  onChange={(event) => {
                    setEmployeeSearch(event.target.value);
                    setEmployeeId('');
                    setAssignmentConfirmed(false);
                  }}
                  placeholder="Employee ID, EC number or name"
                  autoComplete="off"
                  disabled={
                    !assignmentDepartment || employeesLoading || assignmentBusy
                  }
                />
              </label>
              <div className="device-assignment-field">
                <label htmlFor="device-assignment-employee">Employee *</label>
                <select
                  id="device-assignment-employee"
                  required
                  disabled={
                    !assignmentDepartment ||
                    employeesLoading ||
                    assignmentBusy ||
                    !canReadEmployees
                  }
                  value={employeeId}
                  onChange={(event) => {
                    setEmployeeId(event.target.value);
                    setAssignmentConfirmed(false);
                  }}
                >
                  <option value="">
                    {employeesLoading
                      ? 'Loading employees…'
                      : 'Select employee'}
                  </option>
                  {matchingEmployees.map((item) => (
                    <option
                      value={item.id}
                      key={item.id}
                      disabled={item.status !== 'active'}
                    >
                      {item.display_name || 'Name not provided'} ·{' '}
                      {item.employee_code}
                      {item.status !== 'active' ? ` · ${item.status}` : ''}
                    </option>
                  ))}
                </select>
              </div>
              {employeesLoading && <p role="status">Loading employees…</p>}
              {employeesError && (
                <p role="alert" className="ops-error">
                  {employeesError}
                </p>
              )}
              {assignmentDepartment &&
                !employeesLoading &&
                !employeesError &&
                !assignmentEmployees.length && (
                  <p>
                    No employees found in this department.{' '}
                    {can('employees:view') && (
                      <a
                        href={`#/employees?department=${encodeURIComponent(assignmentDepartment)}`}
                      >
                        Open Employees
                      </a>
                    )}
                  </p>
                )}
              {!!assignmentEmployees.length && !matchingEmployees.length && (
                <p>
                  No employees match your search.{' '}
                  {can('employees:create') && (
                    <a
                      href={`#/employees?department=${encodeURIComponent(assignmentDepartment)}`}
                    >
                      Open Employees to create a record separately
                    </a>
                  )}
                </p>
              )}
              {chosenEmployee && (
                <div className="ops-facts" aria-live="polite">
                  <div>
                    <span>Employee ID</span>
                    <strong>{chosenEmployee.employee_code}</strong>
                  </div>
                  <div>
                    <span>Department</span>
                    <strong>
                      {departments.find(
                        (item) => item.id === chosenEmployee.department_id,
                      )?.name ?? 'Unknown department'}
                    </strong>
                  </div>
                  <div>
                    <span>Employment status</span>
                    <strong>{chosenEmployee.status}</strong>
                  </div>
                  {chosenEmployee.display_name && (
                    <div>
                      <span>Name</span>
                      <strong>{chosenEmployee.display_name}</strong>
                    </div>
                  )}
                </div>
              )}
              <label className="device-assignment-confirmation">
                <input
                  type="checkbox"
                  checked={assignmentConfirmed}
                  onChange={(event) =>
                    setAssignmentConfirmed(event.target.checked)
                  }
                  disabled={
                    !chosenEmployee ||
                    chosenEmployee.status !== 'active' ||
                    assignmentBusy
                  }
                />{' '}
                Confirm assignment of {assignmentDevice?.hostname || 'device'}{' '}
                to {chosenEmployee?.display_name || 'selected employee'} (
                {chosenEmployee?.employee_code}) in{' '}
                {departments.find((item) => item.id === assignmentDepartment)
                  ?.name || 'selected department'}
              </label>
              {error && (
                <p role="alert" className="ops-error">
                  {error}
                </p>
              )}
            </div>
            <div className="ops-actions">
              <button
                type="button"
                disabled={assignmentBusy}
                onClick={() => setAssignOpen(false)}
              >
                Cancel
              </button>
              <button
                className="ops-primary"
                disabled={
                  !assignmentDevice ||
                  !can('devices:edit') ||
                  !chosenEmployee ||
                  !assignmentConfirmed ||
                  assignmentBusy ||
                  employeesLoading ||
                  !!employeesError ||
                  directoryLoading ||
                  !!directoryError ||
                  !canReadEmployees ||
                  !canReadDepartments ||
                  chosenEmployee?.status !== 'active' ||
                  !departments.some(
                    (item) =>
                      item.id === assignmentDepartment &&
                      item.status === 'Active',
                  )
                }
              >
                {assignmentBusy
                  ? 'Assigning…'
                  : assignmentDevice?.assignment
                    ? 'Update Assignment'
                    : 'Assign Device'}
              </button>
            </div>
            {!assignmentDevice && (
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
        onCancel={(event) => {
          if (assignmentBusy) event.preventDefault();
        }}
      >
        <h2>Unassign this device?</h2>
        <p>
          The device remains enrolled and its assignment history remains
          available for authorized auditing.
        </p>
        <div className="ops-actions">
          <button
            type="button"
            disabled={assignmentBusy}
            onClick={() => setRemoveOpen(false)}
          >
            Cancel
          </button>
          <button
            type="button"
            className="ops-danger"
            disabled={!can('devices:edit') || assignmentBusy}
            onClick={unassignDevice}
          >
            Unassign Device
          </button>
        </div>
      </dialog>
    </div>
  );
}
