import SearchInput from './SearchInput';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type Ref,
} from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
  getOperationalEmployees,
  mapApiDevice,
  setManagedDevices,
  type DeviceAssignment,
} from '../data/operational';
import { api, apiErrorMessage } from '../lib/api/client';
import { useToast } from './Toast';
import './operations.css';
const tabs = [
  'Overview',
  'Live View',
  'Screenshots',
  'Activity',
  'Apps & URLs',
  'USB Events',
  'Attendance',
  'Alerts',
  'Agent',
] as const;
type Tab = (typeof tabs)[number];
function queryParam(key: string) {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '').get(key);
}
export default function Employees({
  headingRef,
}: {
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const [devices, setDevices] = useState(getManagedDevices);
  const [selectedId, setSelectedId] = useState(queryParam('employee'));
  const [department, setDepartment] = useState(
    queryParam('department') ?? 'all',
  );
  const [query, setQuery] = useState('');
  const [tab, setTab] = useState<Tab>('Overview');
  const [manage, setManage] = useState(false);
  const [confirmUnassign, setConfirmUnassign] = useState(false);
  const [assignment, setAssignment] = useState<DeviceAssignment>({
    employeeId: '',
    employeeCode: '',
    displayName: '',
    departmentId: '',
  });
  const [error, setError] = useState('');
  const manageRef = useRef<HTMLDialogElement>(null);
  const confirmRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const departments = getOperationalDepartments();
  const employees = getOperationalEmployees();
  const selected = employees.find((employee) => employee.id === selectedId);
  const primary = selected?.devices[0];
  const filtered = useMemo(
    () =>
      employees.filter((employee) => {
        const haystack = [
          employee.name,
          employee.id,
          employee.employeeCode,
          ...employee.devices.flatMap((device) => [
            device.id,
            device.hostname,
            device.ipAddress,
            ...device.observedSessions.map((session) => session.username),
          ]),
        ]
          .join(' ')
          .toLowerCase();
        return (
          haystack.includes(query.trim().toLowerCase()) &&
          (department === 'all' || employee.departmentId === department)
        );
      }),
    [employees, query, department],
  );
  useEffect(() => {
    const onHash = () => {
      setSelectedId(queryParam('employee'));
      setDepartment(queryParam('department') ?? 'all');
      setTab('Overview');
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (manage && !manageRef.current?.open) manageRef.current?.showModal();
    if (!manage && manageRef.current?.open) manageRef.current.close();
  }, [manage]);
  useEffect(() => {
    if (confirmUnassign && !confirmRef.current?.open)
      confirmRef.current?.showModal();
    if (!confirmUnassign && confirmRef.current?.open)
      confirmRef.current.close();
  }, [confirmUnassign]);
  function openManage() {
    if (!primary?.assignment) return;
    setAssignment({ ...primary.assignment });
    setError('');
    setManage(true);
  }
  async function saveAssignment(event: FormEvent) {
    event.preventDefault();
    if (!primary) return;
    if (
      !/^[A-Za-z0-9._-]{2,40}$/.test(assignment.employeeCode.trim()) ||
      assignment.displayName.trim().length < 2 ||
      !departments.some(
        (item) =>
          item.id === assignment.departmentId && item.status === 'Active',
      )
    ) {
      setError(
        'Enter a valid employee ID and display name, then choose an active department.',
      );
      return;
    }
    try {
      const saved = await api.assignDevice(
        primary.id,
        {
          employee_code: assignment.employeeCode.trim(),
          display_name: assignment.displayName.trim(),
          department_id: assignment.departmentId,
        },
        true,
      );
      const mapped = mapApiDevice(saved);
      const next = devices.map((device) =>
        device.id === primary.id ? mapped : device,
      );
      setDevices(next);
      setManagedDevices(next);
      setManage(false);
      notify('Assignment updated');
      window.location.hash = mapped.assignment
        ? `#/employees/${encodeURIComponent(mapped.assignment.employeeId)}`
        : '#/employees';
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }
  async function unassign() {
    if (!primary) return;
    try {
      await api.unassignDevice(primary.id);
      const next = devices.map((device) =>
        device.id === primary.id
          ? {
              ...device,
              assignment: null,
              enrollmentStatus: 'Unassigned' as const,
            }
          : device,
      );
      setDevices(next);
      setManagedDevices(next);
      setConfirmUnassign(false);
      setManage(false);
      notify('Device unassigned. Assignment history remains auditable.');
      window.location.hash = '#/employees';
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }
  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">ORGANIZATION / EMPLOYEES</p>
          <h1 ref={headingRef} tabIndex={-1}>
            {selected?.name ?? 'Employees'}
          </h1>
          <p className="page__description">
            Employees are linked through reviewed managed-device assignments.
          </p>
        </div>
        {selected && (
          <button className="ops-primary" type="button" onClick={openManage}>
            Manage Assignment
          </button>
        )}
      </div>
      {selected && primary ? (
        <>
          <a className="ops__back" href="#/employees">
            ← All employees
          </a>
          <section className="ops-hero">
            <div>
              <span className="ops-kicker">MONITORING PROFILE</span>
              <h2>{selected.name}</h2>
              <p>
                {selected.id} ·{' '}
                {departments.find((item) => item.id === selected.departmentId)
                  ?.name ?? 'Unassigned'}{' '}
                · <span className="ops-status">{primary.connectionStatus}</span>
              </p>
            </div>
            <button
              className="ops-primary"
              type="button"
              onClick={() => setTab('Live View')}
            >
              Live View
            </button>
          </section>
          <div className="ops-metrics">
            {[
              ['Screenshots Today', '0'],
              ['Active Time', '—'],
              ['Idle Time', '—'],
              ['Last Seen', primary.lastSeen || '—'],
              ['Agent Version', primary.agentVersion || '—'],
            ].map(([label, value]) => (
              <div key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
          <div
            className="ops-tabs"
            role="tablist"
            aria-label="Monitoring profile sections"
          >
            {tabs.map((item) => (
              <button
                key={item}
                type="button"
                role="tab"
                aria-selected={tab === item}
                onClick={() => setTab(item)}
              >
                {item}
              </button>
            ))}
          </div>
          <section className="ops-panel" role="tabpanel">
            {tab === 'Overview' ? (
              <>
                <h2>Managed devices</h2>
                {selected.devices.map((device) => (
                  <div className="ops-facts" key={device.id}>
                    {[
                      ['Device ID', device.id],
                      ['Hostname', device.hostname || '—'],
                      ['IP Address', device.ipAddress || '—'],
                      ['Operating System', device.os || '—'],
                      ['Agent Version', device.agentVersion || '—'],
                      ['Last Seen', device.lastSeen || '—'],
                      ['Connection', device.connectionStatus],
                    ].map(([label, value]) => (
                      <div key={label}>
                        <span>{label}</span>
                        <strong>{value}</strong>
                      </div>
                    ))}
                  </div>
                ))}
                <h3>Observed user sessions</h3>
                <p>
                  {primary.observedSessions.length
                    ? `${primary.observedSessions.length} sessions recorded.`
                    : 'No user sessions observed.'}
                </p>
                <h3>Screenshots</h3>
                <p>No screenshots captured.</p>
                <h3>USB Events</h3>
                <p>No USB events recorded.</p>
              </>
            ) : tab === 'Live View' ? (
              <>
                <h2>Live View</h2>
                <p>
                  No live session is available. A connected LingaaSys360 Agent
                  and secure streaming service are required.
                </p>
              </>
            ) : tab === 'Screenshots' ? (
              <>
                <h2>Screenshots</h2>
                <p>No screenshots captured.</p>
                <p className="ops-hint">
                  Future records will show capture time, hostname, and observed
                  user session. Access must be auditable.
                </p>
              </>
            ) : tab === 'USB Events' ? (
              <>
                <h2>USB Events</h2>
                <p>No USB events recorded.</p>
                <p className="ops-hint">
                  Future records will include event type, device name, serial
                  number, timestamp, hostname, and session.
                </p>
              </>
            ) : (
              <>
                <h2>{tab}</h2>
                <p>No {tab.toLowerCase()} records available.</p>
              </>
            )}
          </section>
        </>
      ) : (
        <>
          <div className="ops-metrics">
            <div>
              <span>Assigned Employees</span>
              <strong>{employees.length}</strong>
            </div>
            <div>
              <span>Assigned Devices</span>
              <strong>
                {devices.filter((device) => device.assignment).length}
              </strong>
            </div>
          </div>
          {employees.length ? (
            <section className="ops-panel">
              <div className="ops-filters">
                <SearchInput
                  label="Search"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Employee ID, name, username, hostname, IP or device ID"
                />
                <label>
                  Department
                  <select
                    value={department}
                    onChange={(event) => setDepartment(event.target.value)}
                  >
                    <option value="all">All departments</option>
                    {departments.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="ops-table">
                <table>
                  <thead>
                    <tr>
                      <th>Employee</th>
                      <th>ID</th>
                      <th>Department</th>
                      <th>Devices</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((employee) => (
                      <tr key={employee.id}>
                        <th>
                          <a
                            href={`#/employees/${encodeURIComponent(employee.id)}`}
                          >
                            {employee.name}
                          </a>
                        </th>
                        <td>{employee.employeeCode}</td>
                        <td>
                          {departments.find(
                            (item) => item.id === employee.departmentId,
                          )?.name ?? 'Unassigned'}
                        </td>
                        <td>{employee.devices.length}</td>
                        <td>
                          {employee.devices[0]?.connectionStatus ?? 'Offline'}
                        </td>
                        <td>
                          <a
                            className="emp-list__details"
                            href={`#/employees/${encodeURIComponent(employee.id)}`}
                          >
                            View Details
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {filtered.length === 0 && (
                  <p>No matching employee or device found.</p>
                )}
              </div>
            </section>
          ) : (
            <section className="ops-empty">
              <span className="ops-empty__icon">◎</span>
              <h2>No assigned employees.</h2>
              <p>
                Install and enroll the LingaaSys360 Agent, then review a device
                in Unassigned Devices and assign an employee ID, display name,
                and department.
              </p>
              <a className="ops-primary" href="#/devices">
                Open Devices
              </a>
            </section>
          )}
        </>
      )}
      <dialog
        ref={manageRef}
        className="ops-dialog"
        onClose={() => setManage(false)}
        aria-label="Manage Assignment"
      >
        {manage && primary && (
          <form onSubmit={saveAssignment} noValidate>
            <h2>Manage Assignment</h2>
            <p>
              Device: {primary.hostname || primary.id}. Changes are saved to the
              local development workspace.
            </p>
            <label>
              Employee ID
              <input
                value={assignment.employeeCode}
                onChange={(event) =>
                  setAssignment({
                    ...assignment,
                    employeeCode: event.target.value,
                  })
                }
              />
            </label>
            <label>
              Employee Display Name
              <input
                value={assignment.displayName}
                onChange={(event) =>
                  setAssignment({
                    ...assignment,
                    displayName: event.target.value,
                  })
                }
              />
            </label>
            <label>
              Department
              <select
                value={assignment.departmentId}
                onChange={(event) =>
                  setAssignment({
                    ...assignment,
                    departmentId: event.target.value,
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
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button type="button" onClick={() => setManage(false)}>
                Cancel
              </button>
              <button
                type="button"
                className="ops-danger"
                onClick={() => {
                  setManage(false);
                  setConfirmUnassign(true);
                }}
              >
                Unassign Device
              </button>
              <button className="ops-primary">Save Assignment</button>
            </div>
          </form>
        )}
      </dialog>
      <dialog
        ref={confirmRef}
        className="ops-dialog"
        onClose={() => setConfirmUnassign(false)}
        aria-label="Confirm unassignment"
      >
        <h2>Unassign this device?</h2>
        <p>
          The device will return to Unassigned. Monitoring history must remain
          subject to configured retention and audit policy when the backend is
          implemented.
        </p>
        <div className="ops-actions">
          <button type="button" onClick={() => setConfirmUnassign(false)}>
            Cancel
          </button>
          <button type="button" className="ops-danger" onClick={unassign}>
            Unassign Device
          </button>
        </div>
      </dialog>
    </div>
  );
}
