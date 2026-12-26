import DirectorySelect from './DirectorySelect';
import { pollRead } from '../lib/read-polling';
import SearchInput from './SearchInput';
import DeviceDetailsDrawer from './DeviceDetailsDrawer';
import { employeeDetailHash } from '../lib/routes';
import { formatIstTimestamp } from '../lib/date-time';
import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  getManagedDevices,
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
  type ApiDepartment,
  type DeviceDirectory,
} from '../lib/api/client';
import {
  countDeviceViews,
  deviceMatchesView,
  deviceViewDescriptions,
  deviceViews,
  type DeviceView,
} from '../lib/device-dashboard';
import { useToast } from './Toast';
import './operations.css';
import './device-inventory.css';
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
  const [devices, setDevices] = useState<ManagedDevice[]>([]);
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
  const [departments, setDepartments] = useState<
    ReturnType<typeof mapApiDepartment>[]
  >([]);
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
  const chosenEmployee = assignmentEmployees.find(
    (employee) =>
      employee.id === employeeId &&
      employee.department_id === assignmentDepartment,
  );
  const [directory, setDirectory] = useState<DeviceDirectory | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const counts = directory?.counts ?? countDeviceViews(devices);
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
          setDirectory(null);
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
            Inventory snapshot:{' '}
            {formatIstTimestamp(directory.as_of, 'time unavailable')}. Counts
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
            className="ops-tabs device-inventory-views"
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
                title={deviceViewDescriptions[item]}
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
            <div className="ops-filters device-inventory-filters">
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
                    <option key={item} value={item}>
                      {item}
                      {!loading && !loadError ? ` (${counts[item]})` : ''}
                    </option>
                  ))}
                </select>
              </label>
              <DirectorySelect
                presentation="filter"
                kind="department"
                label="Department"
                value={departmentFilter}
                canRead={canReadDepartments}
                onPick={(item) =>
                  updateDeviceRoute('department', item?.id ?? '')
                }
              />
              <DirectorySelect
                presentation="filter"
                kind="employee"
                label="Employee"
                value={employeeFilter}
                canRead={canReadEmployees}
                onPick={(item) => updateDeviceRoute('employee', item?.id ?? '')}
              />
            </div>
          )}
          {loading ? (
            <p role="status">Loading device inventory…</p>
          ) : loadError ? null : listed.length ? (
            <div
              className="ops-table devices-table device-inventory-table"
              role="region"
              tabIndex={0}
              aria-label="Device inventory table"
            >
              <table>
                <thead>
                  <tr>
                    <th>Hostname</th>
                    <th>IP address</th>
                    <th>Assigned employee</th>
                    <th>Department</th>
                    <th>Connectivity</th>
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
                          title={device.hostname}
                          aria-label={`Open endpoint details for ${device.hostname || 'Hostname not reported'}`}
                          aria-current={
                            selectedId === device.id ? 'true' : undefined
                          }
                          href={deviceDetailHash(device.id)}
                        >
                          {device.hostname || 'Hostname not reported'}
                        </a>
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
                      <td
                        data-label="Assigned employee"
                        title={device.assignment?.displayName}
                      >
                        {device.assignment?.displayName ?? 'Unassigned'}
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
                      <td data-label="Connectivity">
                        <span
                          className={`endpoint-badge ${device.connectionStatus === 'Online' ? 'endpoint-badge--online' : device.connectionStatus === 'Offline' ? 'endpoint-badge--offline' : 'endpoint-badge--attention'}`}
                        >
                          {device.connectionStatus}
                        </span>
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
              <DirectorySelect
                kind="department"
                label="Department *"
                value={assignmentDepartment}
                canRead={canReadDepartments}
                disabled={assignmentBusy}
                autoLoad
                required
                activeOnly
                onStatus={(pending, message) => {
                  setDirectoryLoading(pending);
                  setDirectoryError(message);
                }}
                onResolved={(item) =>
                  setDepartments((rows) => [
                    ...rows.filter((row) => row.id !== item.id),
                    mapApiDepartment(item as ApiDepartment),
                  ])
                }
                onPick={(item) => {
                  if (item)
                    setDepartments((rows) => [
                      ...rows.filter((row) => row.id !== item.id),
                      mapApiDepartment(item as ApiDepartment),
                    ]);
                  setAssignmentDepartment(item?.id ?? '');
                  setEmployeeId('');
                  setAssignmentConfirmed(false);
                  setAssignmentEmployees([]);
                }}
              />
              <DirectorySelect
                kind="employee"
                label="Employee *"
                searchLabel="Search Employee ID, EC number or name"
                value={employeeId}
                departmentId={assignmentDepartment}
                canRead={canReadEmployees && !!assignmentDepartment}
                disabled={assignmentBusy}
                autoLoad
                required
                onStatus={(pending, message) => {
                  setEmployeesLoading(pending);
                  setEmployeesError(message);
                }}
                onQueryChange={() => {
                  setEmployeeId('');
                  setAssignmentEmployees([]);
                  setAssignmentConfirmed(false);
                }}
                onResolved={(item) =>
                  setAssignmentEmployees([item as ApiEmployee])
                }
                onPick={(item) => {
                  setEmployeeId(item?.id ?? '');
                  setAssignmentEmployees(item ? [item as ApiEmployee] : []);
                  setAssignmentConfirmed(false);
                }}
              />
              {assignmentDepartment && canReadEmployees && (
                <p>
                  <a
                    href={`#/employees?department=${encodeURIComponent(assignmentDepartment)}`}
                  >
                    Open Employees to review or create a record separately
                  </a>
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
                  <div>
                    <span>Employee category</span>
                    <strong>{chosenEmployee.category || 'Not provided'}</strong>
                  </div>
                  <div>
                    <span>Organizational level</span>
                    <strong>Not provided by the employee directory</strong>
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
