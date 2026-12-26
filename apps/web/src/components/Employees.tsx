import SearchInput from './SearchInput';
import DirectoryRetryButton from './DirectoryRetryButton';
import { useTabs } from '../lib/tabs';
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
  addOperationalEmployee,
  updateOperationalEmployee,
  mapApiDevice,
  mapApiDepartment,
  setOperationalDepartments,
  setManagedDevices,
  type DeviceAssignment,
} from '../data/operational';
import {
  api,
  apiErrorMessage,
  type ApiEmployee,
  type DirectoryPage,
} from '../lib/api/client';
import { useToast } from './Toast';
import './operations.css';
import './directory-cards.css';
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
  isSuperAdmin,
  can,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  isSuperAdmin: boolean;
  can: (permission: string) => boolean;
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
    ecNumber: null,
    category: 'Employee',
  });
  const [error, setError] = useState('');
  const manageRef = useRef<HTMLDialogElement>(null);
  const confirmRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const [createOpen, setCreateOpen] = useState(false);
  const [createPending, setCreatePending] = useState(false);
  const [createError, setCreateError] = useState('');
  const [createDraft, setCreateDraft] = useState({
    employee_code: '',
    display_name: '',
    category: '',
    department_id: '',
  });
  const createRef = useRef<HTMLDialogElement>(null);
  const [updateOpen, setUpdateOpen] = useState(false);
  const [updatePending, setUpdatePending] = useState(false);
  const [updateError, setUpdateError] = useState('');
  const [updateDraft, setUpdateDraft] = useState({
    employee_code: '',
    display_name: '',
    category: '',
    department_id: '',
  });
  const updateRef = useRef<HTMLDialogElement>(null);
  const categoryRef = useRef<HTMLDialogElement>(null);
  const [categories, setCategories] = useState<string[]>([]);
  const [categoryError, setCategoryError] = useState('');
  const [categoryEditor, setCategoryEditor] = useState(false);
  const [categorySaving, setCategorySaving] = useState(false);
  const [categoryDraft, setCategoryDraft] = useState('');
  const [directory, setDirectory] = useState<DirectoryPage<ApiEmployee> | null>(
    null,
  );
  const [pageNumber, setPageNumber] = useState(1);
  const [statusFilter, setStatusFilter] = useState('all');
  const [categoryFilter, setCategoryFilter] = useState('all');
  const [directoryLoading, setDirectoryLoading] = useState(false);
  const [directoryError, setDirectoryError] = useState('');
  const [directoryAttempt, setDirectoryAttempt] = useState(0);
  const directoryReady = directory && !directoryLoading && !directoryError;
  const unavailableTotal = directoryError ? 'Unavailable' : 'Loading...';
  useEffect(() => {
    let current = true;
    setDirectoryLoading(true);
    setDirectoryError('');
    const timer = window.setTimeout(() => {
      api
        .employeeDirectory({
          q: query,
          departmentId: department,
          status: statusFilter,
          category: categoryFilter,
          page: pageNumber,
        })
        .then((result) => {
          if (current) {
            if (!result.items.length && result.total && pageNumber > 1)
              setPageNumber(
                Math.max(1, Math.ceil(result.total / result.page_size)),
              );
            else setDirectory(result);
          }
        })
        .catch(
          (reason) => current && setDirectoryError(apiErrorMessage(reason)),
        )
        .finally(() => current && setDirectoryLoading(false));
    }, 150);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [
    query,
    department,
    statusFilter,
    categoryFilter,
    pageNumber,
    directoryAttempt,
  ]);
  const [departments, setDepartments] = useState(getOperationalDepartments);
  useEffect(() => {
    let current = true;
    api
      .departments()
      .then((items) => {
        if (current) {
          const mapped = items.map(mapApiDepartment);
          setOperationalDepartments(mapped);
          setDepartments(mapped);
        }
      })
      .catch((reason) => current && setCategoryError(apiErrorMessage(reason)));
    return () => {
      current = false;
    };
  }, []);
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
  const shownEmployees = directory
    ? directory.items.map((item) => ({
        id: item.id,
        employeeCode: item.employee_code,
        name: item.display_name ?? item.employee_code,
        displayName: item.display_name,
        ecNumber: item.ec_number,
        category: item.category,
        departmentId: item.department_id,
        status: item.status,
        devices: devices.filter(
          (device) => device.assignment?.employeeId === item.id,
        ),
      }))
    : filtered;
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
    let current = true;
    api
      .employeeCategories()
      .then((items) => {
        if (current) {
          setCategories(items);
          setCategoryError('');
        }
      })
      .catch(() => {
        if (current) setCategories([]);
      });
    return () => {
      current = false;
    };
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
  useEffect(() => {
    if (createOpen && !createRef.current?.open) createRef.current?.showModal();
    if (!createOpen && createRef.current?.open) createRef.current?.close();
  }, [createOpen]);
  useEffect(() => {
    if (updateOpen && !updateRef.current?.open) updateRef.current?.showModal();
    if (!updateOpen && updateRef.current?.open) updateRef.current?.close();
  }, [updateOpen]);
  useEffect(() => {
    if (categoryEditor && !categoryRef.current?.open)
      categoryRef.current?.showModal();
    if (!categoryEditor && categoryRef.current?.open)
      categoryRef.current?.close();
  }, [categoryEditor]);
  function openManage() {
    if (!can('devices:edit') || !primary?.assignment) return;
    setAssignment({ ...primary.assignment });
    setError('');
    setManage(true);
  }
  async function saveAssignment(event: FormEvent) {
    event.preventDefault();
    if (!can('devices:edit') || !primary) return;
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
          employee_id: selected.id,
          employee_code: assignment.employeeCode.trim(),
          display_name: assignment.displayName.trim(),
          department_id: assignment.departmentId,
        } as { employee_id: string },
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
    if (!can('devices:edit') || !primary) return;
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
  async function createEmployee(event: FormEvent) {
    event.preventDefault();
    if (!can('employees:create') || createPending) return;
    const payload = {
      employee_code: createDraft.employee_code.trim(),
      display_name: createDraft.display_name.trim() || null,
      category: createDraft.category,
      department_id: createDraft.department_id,
    };
    if (
      !/^[A-Za-z0-9._-]{2,40}$/.test(payload.employee_code) ||
      (payload.display_name !== null && payload.display_name.length < 2) ||
      !categories.includes(payload.category) ||
      !departments.some(
        (item) => item.id === payload.department_id && item.status === 'Active',
      )
    ) {
      setCreateError(
        'Enter an Employee ID, choose an available category and active department. Name is optional.',
      );
      return;
    }
    setCreateError('');
    setCreatePending(true);
    try {
      const created = await api.createEmployee(payload);
      addOperationalEmployee(created);
      setCreateOpen(false);
      setCreateDraft({
        employee_code: '',
        display_name: '',
        category: 'Employee',
        department_id: '',
      });
      notify('Employee created');
      window.location.hash = `#/employees/${encodeURIComponent(created.id)}`;
    } catch (requestError) {
      setCreateError(apiErrorMessage(requestError));
    } finally {
      setCreatePending(false);
    }
  }
  async function updateEmployee(event: FormEvent) {
    event.preventDefault();
    if (!can('employees:edit') || updatePending) return;
    if (!selected) return;
    const payload = {
      employee_code: updateDraft.employee_code.trim(),
      display_name: updateDraft.display_name.trim() || null,
      category: updateDraft.category,
      department_id: updateDraft.department_id,
    };
    if (
      !/^[A-Za-z0-9._-]{2,40}$/.test(payload.employee_code) ||
      (payload.display_name !== null && payload.display_name.length < 2) ||
      !categories.includes(payload.category) ||
      !departments.some(
        (item) => item.id === payload.department_id && item.status === 'Active',
      )
    ) {
      setUpdateError(
        'Enter an Employee ID, choose an available category and active department. Name is optional.',
      );
      return;
    }
    setUpdateError('');
    setUpdatePending(true);
    try {
      await updateOperationalEmployee(selected.id, payload);
      setDirectoryAttempt((value) => value + 1);
      setUpdateOpen(false);
      setUpdateDraft({
        employee_code: '',
        display_name: '',
        category: 'Employee',
        department_id: '',
      });
      notify('Employee updated');
    } catch (requestError) {
      setUpdateError(apiErrorMessage(requestError));
    } finally {
      setUpdatePending(false);
    }
  }
  async function saveCategories(event: FormEvent) {
    event.preventDefault();
    if (!isSuperAdmin || categorySaving) return;
    const values = categoryDraft
      .split(',')
      .map((value) => value.trim())
      .filter(Boolean);
    if (
      !values.includes('Employee') ||
      values.some((value) => value.length < 2 || value.length > 80) ||
      new Set(values.map((value) => value.toLowerCase())).size !== values.length
    ) {
      setCategoryError(
        'Use unique labels of 2–80 characters and keep Employee in the list.',
      );
      return;
    }
    setCategorySaving(true);
    try {
      const saved = await api.updateEmployeeCategories(values);
      setCategories(saved);
      setCategoryError('');
      setCategoryEditor(false);
      notify('Employee categories updated');
    } catch (requestError) {
      setCategoryError(apiErrorMessage(requestError));
    } finally {
      setCategorySaving(false);
    }
  }
  const profileTabs = useTabs(
    tab,
    tabs.map((value) => ({ value })),
    setTab,
  );
  return (
    <div className="ops people-workspace">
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
        <div className="ops-actions">
          {selected && can('devices:edit') && (
            <button className="ops-primary" type="button" onClick={openManage}>
              Manage Assignment
            </button>
          )}
          {selected && can('employees:edit') && (
            <button
              className="ops-secondary"
              type="button"
              onClick={() => {
                setUpdateDraft({
                  employee_code: selected.employeeCode,
                  display_name: selected.displayName ?? selected.name ?? '',
                  category: selected.category,
                  department_id: selected.departmentId,
                });
                setUpdateOpen(true);
              }}
            >
              Edit Employee
            </button>
          )}
          {can('employees:create') && (
            <button
              className="ops-secondary"
              type="button"
              onClick={() => {
                setCreateDraft({
                  employee_code: '',
                  display_name: '',
                  category: categories.length > 0 ? categories[0] : 'Employee',
                  department_id:
                    departments.find((item) => item.status === 'Active')?.id ??
                    '',
                });
                setCreateOpen(true);
              }}
            >
              Add Employee
            </button>
          )}
        </div>{' '}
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
            {...profileTabs.listProps}
            aria-label="Monitoring profile sections"
          >
            {tabs.map((item) => (
              <button key={item} {...profileTabs.getTabProps(item)}>
                {item}
              </button>
            ))}
          </div>
          <section className="ops-panel" {...profileTabs.panelProps}>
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
              <span>Employees</span>
              <strong>
                {directoryReady ? directory.counts.total : unavailableTotal}
              </strong>
            </div>
            <div>
              <span>Assigned Devices</span>
              <strong>
                {directoryReady
                  ? directory.counts.assigned_devices
                  : unavailableTotal}
              </strong>
            </div>
          </div>
          {employees.length ||
          directory ||
          directoryLoading ||
          directoryError ? (
            <section className="ops-panel">
              <div className="ops-filters">
                <SearchInput
                  label="Search"
                  value={query}
                  onChange={(event) => {
                    setQuery(event.target.value);
                    setPageNumber(1);
                  }}
                  placeholder="Employee ID, name, username, hostname, IP or device ID"
                />
                <label>
                  Department
                  <select
                    value={department}
                    onChange={(event) => {
                      setDepartment(event.target.value);
                      setPageNumber(1);
                    }}
                  >
                    <option value="all">All departments</option>
                    {departments.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Status
                  <select
                    aria-label="Employee status filter"
                    value={statusFilter}
                    onChange={(event) => {
                      setStatusFilter(event.target.value);
                      setPageNumber(1);
                    }}
                  >
                    <option value="all">All statuses</option>
                    <option value="active">Active</option>
                    <option value="inactive">Inactive</option>
                  </select>
                </label>
                <label>
                  Category
                  <select
                    aria-label="Employee category filter"
                    value={categoryFilter}
                    onChange={(event) => {
                      setCategoryFilter(event.target.value);
                      setPageNumber(1);
                    }}
                  >
                    <option value="all">All categories</option>
                    {categories.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              {directoryLoading && <p role="status">Loading employees...</p>}
              {directoryError && (
                <p role="alert">
                  {directoryError}{' '}
                  <DirectoryRetryButton
                    onRetry={() => setDirectoryAttempt((value) => value + 1)}
                  >
                    Retry employees
                  </DirectoryRetryButton>
                </p>
              )}
              <div
                className="ops-table people-directory-table"
                aria-busy={directoryLoading}
                data-directory-scroll
                role="region"
                aria-label="Employee directory"
                tabIndex={0}
              >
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
                    {(!directoryLoading && !directoryError
                      ? shownEmployees
                      : []
                    ).map((employee) => (
                      <tr key={employee.id}>
                        <th scope="row">
                          <a
                            href={`#/employees/${encodeURIComponent(employee.id)}`}
                          >
                            {employee.name}
                          </a>
                        </th>
                        <td data-label="ID">{employee.employeeCode}</td>
                        <td data-label="Department">
                          {departments.find(
                            (item) => item.id === employee.departmentId,
                          )?.name ??
                            directory?.items.find(
                              (item) => item.id === employee.id,
                            )?.department_name ??
                            'Unassigned'}
                        </td>
                        <td data-label="Devices">
                          {directory?.items.find(
                            (item) => item.id === employee.id,
                          )?.device_ids.length ?? employee.devices.length}
                        </td>
                        <td data-label="Status">
                          {employee.status === 'inactive'
                            ? 'Inactive'
                            : 'Active'}
                        </td>
                        <td data-label="Actions">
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
                {!directoryLoading &&
                  !directoryError &&
                  shownEmployees.length === 0 && (
                    <p>No matching employee or device found.</p>
                  )}
              </div>
              {directoryReady && (
                <nav
                  className="directory-pagination"
                  aria-label="Employee pages"
                >
                  <span>
                    {directory.total} matching employees - Page {pageNumber} of{' '}
                    {Math.max(
                      1,
                      Math.ceil(directory.total / directory.page_size),
                    )}
                  </span>
                  <button
                    disabled={directoryLoading || pageNumber === 1}
                    onClick={() => setPageNumber((value) => value - 1)}
                  >
                    Previous
                  </button>
                  <button
                    disabled={
                      directoryLoading ||
                      pageNumber * directory.page_size >= directory.total
                    }
                    onClick={() => setPageNumber((value) => value + 1)}
                  >
                    Next
                  </button>
                </nav>
              )}
            </section>
          ) : (
            <section className="ops-empty">
              <span className="ops-empty__icon">◎</span>
              <h2>No employees yet.</h2>
              <p>
                Create a department, then add an employee. Device assignment is
                optional.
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
        className="ops-dialog people-dialog"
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
        className="ops-dialog people-dialog"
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
      <dialog
        ref={createRef}
        className="ops-dialog people-dialog"
        onClose={() => setCreateOpen(false)}
        aria-label="Create Employee"
      >
        <form onSubmit={createEmployee} noValidate>
          <h2>Create Employee</h2>
          <p>
            Create a new employee record. Changes are saved to the local
            development workspace.
          </p>
          <label>
            Employee ID
            <input
              required
              value={createDraft.employee_code}
              onChange={(event) =>
                setCreateDraft({
                  ...createDraft,
                  employee_code: event.target.value,
                })
              }
            />
          </label>
          <label>
            Display Name
            <input
              value={createDraft.display_name || ''}
              onChange={(event) =>
                setCreateDraft({
                  ...createDraft,
                  display_name: event.target.value,
                })
              }
            />
          </label>
          <label>
            Category
            <select
              value={createDraft.category}
              onChange={(event) =>
                setCreateDraft({
                  ...createDraft,
                  category: event.target.value,
                })
              }
            >
              {categories.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
          <label>
            Department
            <select
              value={createDraft.department_id}
              onChange={(event) =>
                setCreateDraft({
                  ...createDraft,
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
          {createError && (
            <p className="ops-error" role="alert">
              {createError}
            </p>
          )}
          <div className="ops-actions">
            <button
              type="button"
              disabled={createPending}
              onClick={() => setCreateOpen(false)}
            >
              Cancel
            </button>
            <button className="ops-primary" disabled={createPending}>
              {createPending ? 'Creating...' : 'Create Employee'}
            </button>
          </div>
        </form>
      </dialog>
      <dialog
        ref={updateRef}
        className="ops-dialog people-dialog"
        onClose={() => setUpdateOpen(false)}
        aria-label="Edit Employee"
      >
        <form onSubmit={updateEmployee} noValidate>
          <h2>Edit Employee</h2>
          <p>
            Update employee details. Changes are saved to the local development
            workspace.
          </p>
          <label>
            Employee ID
            <input
              required
              value={updateDraft.employee_code}
              onChange={(event) =>
                setUpdateDraft({
                  ...updateDraft,
                  employee_code: event.target.value,
                })
              }
            />
          </label>
          <label>
            Display Name
            <input
              value={updateDraft.display_name || ''}
              onChange={(event) =>
                setUpdateDraft({
                  ...updateDraft,
                  display_name: event.target.value,
                })
              }
            />
          </label>
          <label>
            Category
            <select
              value={updateDraft.category}
              onChange={(event) =>
                setUpdateDraft({
                  ...updateDraft,
                  category: event.target.value,
                })
              }
            >
              {categories.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </select>
          </label>
          <label>
            Department
            <select
              value={updateDraft.department_id}
              onChange={(event) =>
                setUpdateDraft({
                  ...updateDraft,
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
          {updateError && (
            <p className="ops-error" role="alert">
              {updateError}
            </p>
          )}
          <div className="ops-actions">
            <button
              type="button"
              disabled={updatePending}
              onClick={() => setUpdateOpen(false)}
            >
              Cancel
            </button>
            <button className="ops-primary" disabled={updatePending}>
              {updatePending ? 'Updating...' : 'Save Employee'}
            </button>
          </div>
        </form>
      </dialog>
      <dialog
        ref={categoryRef}
        className="ops-dialog people-dialog"
        onClose={() => setCategoryEditor(false)}
        aria-label="Manage Employee Categories"
      >
        <form onSubmit={saveCategories} noValidate>
          <h2>Manage Employee Categories</h2>
          <p>
            Enter comma-separated category labels. The "Employee" category must
            remain in the list.
          </p>
          <label>
            Categories
            <textarea
              rows={4}
              value={categoryDraft}
              onChange={(event) => setCategoryDraft(event.target.value)}
            />
          </label>
          {categoryError && (
            <p className="ops-error" role="alert">
              {categoryError}
            </p>
          )}
          <div className="ops-actions">
            <button
              type="button"
              disabled={categorySaving}
              onClick={() => setCategoryEditor(false)}
            >
              Cancel
            </button>
            <button className="ops-primary" disabled={categorySaving}>
              {categorySaving ? 'Saving...' : 'Save Categories'}
            </button>
          </div>
        </form>
      </dialog>
    </div>
  );
}
