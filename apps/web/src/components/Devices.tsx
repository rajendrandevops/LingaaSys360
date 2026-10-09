import SearchInput from './SearchInput';
import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
  mapApiDevice,
  setManagedDevices,
  type ManagedDevice,
} from '../data/operational';
import { api, apiErrorMessage } from '../lib/api/client';
import { useToast } from './Toast';
import './operations.css';
type View =
  | 'All Devices'
  | 'Unassigned'
  | 'Online'
  | 'Offline'
  | 'Idle'
  | 'Needs Attention';
const views: View[] = [
  'All Devices',
  'Unassigned',
  'Online',
  'Offline',
  'Idle',
  'Needs Attention',
];
function hashParams() {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '');
}
function requestedDevice() {
  return hashParams().get('device');
}
function requestedView(): View {
  const params = hashParams();
  const status = params.get('status')?.toLowerCase();
  if (status === 'online') return 'Online';
  if (status === 'offline') return 'Offline';
  if (status === 'idle') return 'Idle';
  if (status === 'unassigned' || params.get('assignment') === 'unassigned')
    return 'Unassigned';
  return 'All Devices';
}
export default function Devices({
  headingRef,
}: {
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const [devices, setDevices] = useState(getManagedDevices);
  const [view, setView] = useState<View>(requestedView);
  const [selectedId, setSelectedId] = useState(requestedDevice);
  const [assignOpen, setAssignOpen] = useState(false);
  const [removeOpen, setRemoveOpen] = useState(false);
  const [draft, setDraft] = useState({
    employeeCode: '',
    displayName: '',
    departmentId: '',
  });
  const [error, setError] = useState('');
  const [search, setSearch] = useState('');
  const assignRef = useRef<HTMLDialogElement>(null);
  const removeRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const departments = getOperationalDepartments();
  const selected = devices.find((device) => device.id === selectedId);
  const listed = devices.filter(
    (device) =>
      (view === 'All Devices' ||
        (view === 'Unassigned' && device.enrollmentStatus === 'Unassigned') ||
        (view === 'Needs Attention' &&
          device.enrollmentStatus === 'Needs Attention') ||
        device.connectionStatus === view) &&
      [
        device.id,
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
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (assignOpen && !assignRef.current?.open) assignRef.current?.showModal();
    if (!assignOpen && assignRef.current?.open) assignRef.current.close();
  }, [assignOpen]);
  useEffect(() => {
    if (removeOpen && !removeRef.current?.open) removeRef.current?.showModal();
    if (!removeOpen && removeRef.current?.open) removeRef.current.close();
  }, [removeOpen]);
  function openAssign(device?: ManagedDevice) {
    setSelectedId(device?.id ?? null);
    setDraft({
      employeeCode: device?.assignment?.employeeCode ?? '',
      displayName: device?.assignment?.displayName ?? '',
      departmentId: device?.assignment?.departmentId ?? '',
    });
    setError('');
    setAssignOpen(true);
  }
  async function assign(event: FormEvent) {
    event.preventDefault();
    if (!selected) {
      setError('An enrolled device must be selected before assignment.');
      return;
    }
    if (
      !/^[A-Za-z0-9._-]{2,40}$/.test(draft.employeeCode.trim()) ||
      draft.displayName.trim().length < 2 ||
      !departments.some(
        (item) => item.id === draft.departmentId && item.status === 'Active',
      )
    ) {
      setError('Enter an employee ID, display name, and active department.');
      return;
    }
    try {
      const saved = await api.assignDevice(
        selected.id,
        {
          employee_code: draft.employeeCode.trim(),
          display_name: draft.displayName.trim(),
          department_id: draft.departmentId,
        },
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
        {selected?.enrollmentStatus === 'Unassigned' && (
          <button className="ops-primary" onClick={() => openAssign(selected)}>
            Assign Device
          </button>
        )}
      </div>
      {selected ? (
        <>
          <a className="ops__back" href="#/devices">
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
                onClick={() => openAssign(selected)}
              >
                Manage Assignment
              </button>
              {selected.assignment && (
                <button
                  className="ops-danger"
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
                ['Hostname', selected.hostname || '—'],
                ['IP Address', selected.ipAddress || '—'],
                ['Operating System', selected.os || '—'],
                ['Agent Version', selected.agentVersion || '—'],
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
                  {selected.assignment.displayName} ·{' '}
                  {selected.assignment.employeeCode}
                </a>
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
            <a href="#/live-view">Open Live View →</a>
          </section>
        </>
      ) : (
        <>
          <div className="ops-metrics">
            {[
              ['All Devices', devices.length],
              [
                'Unassigned',
                devices.filter((d) => d.enrollmentStatus === 'Unassigned')
                  .length,
              ],
              [
                'Online',
                devices.filter((d) => d.connectionStatus === 'Online').length,
              ],
              [
                'Offline',
                devices.filter((d) => d.connectionStatus === 'Offline').length,
              ],
              [
                'Needs Attention',
                devices.filter((d) => d.enrollmentStatus === 'Needs Attention')
                  .length,
              ],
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
            aria-label="Device inventory views"
          >
            {views.map((item) => (
              <button
                key={item}
                role="tab"
                type="button"
                aria-selected={view === item}
                onClick={() => setView(item)}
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
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Hostname, IP, OS, device ID or employee ID"
              />
            </div>
            {listed.length ? (
              <div className="ops-table">
                <table>
                  <thead>
                    <tr>
                      <th>Device</th>
                      <th>Hostname</th>
                      <th>IP</th>
                      <th>OS</th>
                      <th>Agent</th>
                      <th>First Seen</th>
                      <th>Last Seen</th>
                      <th>Enrollment</th>
                      <th>Connection</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {listed.map((device) => (
                      <tr key={device.id}>
                        <td>
                          <a
                            href={`#/devices?device=${encodeURIComponent(device.id)}`}
                          >
                            {device.id}
                          </a>
                        </td>
                        <td>{device.hostname}</td>
                        <td>{device.ipAddress}</td>
                        <td>{device.os}</td>
                        <td>{device.agentVersion}</td>
                        <td>{device.firstSeen}</td>
                        <td>{device.lastSeen}</td>
                        <td>{device.enrollmentStatus}</td>
                        <td>{device.connectionStatus}</td>
                        <td>
                          <button onClick={() => openAssign(device)}>
                            {device.assignment ? 'Manage' : 'Assign'}
                          </button>{' '}
                          <a
                            href={`#/devices?device=${encodeURIComponent(device.id)}`}
                          >
                            View Device
                          </a>{' '}
                          {device.assignment && (
                            <button
                              onClick={() => {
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
              Review an enrolled device, then assign its employee identity and
              department.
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
              Employee ID
              <input
                value={draft.employeeCode}
                onChange={(event) =>
                  setDraft({ ...draft, employeeCode: event.target.value })
                }
              />
            </label>
            <label>
              Employee Display Name
              <input
                value={draft.displayName}
                onChange={(event) =>
                  setDraft({ ...draft, displayName: event.target.value })
                }
              />
            </label>
            <label>
              Department
              <select
                value={draft.departmentId}
                onChange={(event) =>
                  setDraft({ ...draft, departmentId: event.target.value })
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
              <p role="alert" className="ops-error">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button type="button" onClick={() => setAssignOpen(false)}>
                Cancel
              </button>
              <button className="ops-primary" disabled={!selected}>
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
          <button type="button" className="ops-danger" onClick={unassignDevice}>
            Unassign Device
          </button>
        </div>
      </dialog>
    </div>
  );
}
