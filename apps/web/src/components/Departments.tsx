import SearchInput from './SearchInput';
import DirectoryRetryButton from './DirectoryRetryButton';
import { useTabs } from '../lib/tabs';
import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  type ApiDepartment,
  type ApiEmployee,
  type DeviceDirectory,
  type DirectoryPage,
} from '../lib/api/client';
import { useToast } from './Toast';
import {
  mapApiDepartment,
  mapApiDevice,
  type OperationalDepartment,
} from '../data/operational';
import type { DeviceFilter } from './department-employee-directory';
import { Icon } from './ui';
import { employeeDetailHash } from '../lib/routes';
import './departments.css';
import './directory-cards.css';

type Department = OperationalDepartment;
type Draft = Omit<Department, 'id'> & { id?: string };
type DetailTab = 'overview' | 'employees' | 'devices';
const emptyDraft: Draft = {
  name: '',
  code: '',
  description: '',
  manager: '',
  status: 'Active',
};
function hashParams() {
  return new URLSearchParams(window.location.hash.split('?')[1] ?? '');
}
function requestedDepartment() {
  return hashParams().get('department');
}
function requestedTab(): DetailTab {
  const section = hashParams().get('section');
  return section === 'employees' || section === 'devices'
    ? section
    : 'overview';
}
function employeeInitials(name: string) {
  return name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join('');
}
export default function Departments({
  headingRef,
  can,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  can: (permission: string) => boolean;
}) {
  const notify = useToast();
  const [records, setRecords] = useState<Department[]>([]);
  const [selectedRecord, setSelectedRecord] = useState<Department | null>(null);
  const [employeeResult, setEmployeeResult] =
    useState<DirectoryPage<ApiEmployee> | null>(null);
  const [deviceResult, setDeviceResult] = useState<DeviceDirectory | null>(
    null,
  );
  const [employeeCategories, setEmployeeCategories] = useState<string[]>([]);
  const [devicePage, setDevicePage] = useState(1);
  const [relatedLoading, setRelatedLoading] = useState(false);
  const [relatedError, setRelatedError] = useState('');
  const [selectedId, setSelectedId] = useState(requestedDepartment);
  const [query, setQuery] = useState('');
  const [employeeQuery, setEmployeeQuery] = useState('');
  const [employeeCategory, setEmployeeCategory] = useState('all');
  const [deviceFilter, setDeviceFilter] = useState<DeviceFilter>('all');
  const [employeePageNumber, setEmployeePageNumber] = useState(1);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [errors, setErrors] = useState<{ name?: string; code?: string }>({});
  const [deleteTarget, setDeleteTarget] = useState<Department | null>(null);
  const [tab, setTab] = useState<DetailTab>(requestedTab);
  const formRef = useRef<HTMLDialogElement>(null);
  const deleteRef = useRef<HTMLDialogElement>(null);
  const [directory, setDirectory] =
    useState<DirectoryPage<ApiDepartment> | null>(null);
  const [directoryPage, setDirectoryPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('all');
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState('');
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const mutationInFlight = useRef(false);
  const [dependencies, setDependencies] = useState<Awaited<
    ReturnType<typeof api.departmentDependencies>
  > | null>(null);
  const [dependencyError, setDependencyError] = useState('');
  const canViewEmployees = can('employees:view');
  const canViewDevices = can('devices:view');
  useEffect(() => {
    const owner = new AbortController();
    setLoading(true);
    setLoadError('');
    setSelectedRecord(null);
    setDirectory(null);
    setRecords([]);
    const timer = window.setTimeout(() => {
      const read = selectedId
        ? api.departmentById(selectedId, owner.signal).then((item) => {
            if (!owner.signal.aborted)
              setSelectedRecord(mapApiDepartment(item));
          })
        : api
            .departmentDirectory(
              { q: query, status: statusFilter, page: directoryPage },
              owner.signal,
            )
            .then((result) => {
              if (owner.signal.aborted) return;
              if (!result.items.length && result.total && directoryPage > 1)
                setDirectoryPage(Math.ceil(result.total / result.page_size));
              else {
                setDirectory(result);
                setRecords(result.items.map(mapApiDepartment));
              }
            });
      void read
        .catch((reason) => {
          if (!owner.signal.aborted) setLoadError(apiErrorMessage(reason));
        })
        .finally(() => {
          if (!owner.signal.aborted) setLoading(false);
        });
    }, 150);
    return () => {
      owner.abort();
      window.clearTimeout(timer);
    };
  }, [selectedId, query, statusFilter, directoryPage, revision]);
  useEffect(() => {
    const owner = new AbortController();
    setEmployeeResult(null);
    setDeviceResult(null);
    setRelatedError('');
    setRelatedLoading(false);
    if (
      !selectedId ||
      (tab !== 'employees' && tab !== 'devices') ||
      (tab === 'employees' ? !canViewEmployees : !canViewDevices)
    )
      return;
    setRelatedLoading(true);
    const timer = window.setTimeout(() => {
      const read =
        tab === 'employees'
          ? api
              .employeeDirectory(
                {
                  departmentId: selectedId,
                  q: employeeQuery,
                  category: employeeCategory,
                  assignment: canViewDevices ? deviceFilter : 'all',
                  includeDevices: canViewDevices,
                  page: employeePageNumber,
                  pageSize: 12,
                },
                owner.signal,
              )
              .then((result) => {
                if (owner.signal.aborted) return;
                if (
                  !result.items.length &&
                  result.total &&
                  employeePageNumber > 1
                )
                  setEmployeePageNumber(
                    Math.ceil(result.total / result.page_size),
                  );
                else setEmployeeResult(result);
              })
          : api
              .deviceDirectory(
                {
                  departmentId: selectedId,
                  view: 'Assigned',
                  page: devicePage,
                },
                owner.signal,
              )
              .then((result) => {
                if (owner.signal.aborted) return;
                if (!result.items.length && result.total && devicePage > 1)
                  setDevicePage(Math.ceil(result.total / result.page_size));
                else setDeviceResult(result);
              });
      void read
        .catch((reason) => {
          if (!owner.signal.aborted) setRelatedError(apiErrorMessage(reason));
        })
        .finally(() => {
          if (!owner.signal.aborted) setRelatedLoading(false);
        });
    }, 180);
    return () => {
      owner.abort();
      window.clearTimeout(timer);
    };
  }, [
    selectedId,
    tab,
    employeeQuery,
    employeeCategory,
    deviceFilter,
    employeePageNumber,
    devicePage,
    revision,
    canViewEmployees,
    canViewDevices,
  ]);
  useEffect(() => {
    let current = true;
    setEmployeeCategories([]);
    if (selectedId && tab === 'employees' && canViewEmployees) {
      void api
        .employeeCategories()
        .then((items) => {
          if (current) setEmployeeCategories(items);
        })
        .catch((reason) => {
          if (current) setRelatedError(apiErrorMessage(reason));
        });
    }
    return () => {
      current = false;
    };
  }, [selectedId, tab, canViewEmployees, revision]);
  useEffect(() => {
    let current = true;
    setDependencies(null);
    setDependencyError('');
    if (deleteTarget)
      api
        .departmentDependencies(deleteTarget.id)
        .then((result) => current && setDependencies(result))
        .catch(
          (reason) => current && setDependencyError(apiErrorMessage(reason)),
        );
    return () => {
      current = false;
    };
  }, [deleteTarget]);
  useEffect(() => {
    const onHash = () => {
      const requested = requestedDepartment();
      if (requested !== selectedId) {
        setEmployeeQuery('');
        setEmployeeCategory('all');
        setDeviceFilter('all');
        setEmployeePageNumber(1);
        setDevicePage(1);
      }
      setSelectedId(requested);
      setTab(requestedTab());
    };
    onHash();
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, [selectedId]);
  useEffect(() => {
    const dialog = formRef.current;
    if (draft && !dialog?.open) dialog?.showModal();
    if (!draft && dialog?.open) dialog.close();
  }, [draft]);
  useEffect(() => {
    const dialog = deleteRef.current;
    if (deleteTarget && !dialog?.open) dialog?.showModal();
    if (!deleteTarget && dialog?.open) dialog.close();
  }, [deleteTarget]);
  const selected = selectedRecord;
  const departmentEmployees = (employeeResult?.items ?? []).map((item) => ({
    id: item.id,
    name: item.display_name || item.employee_code,
    employeeCode: item.employee_code,
    category: item.category,
    deviceCount: item.device_ids?.length ?? 0,
    deviceHostname: item.device_summary?.hostname ?? item.device_hostnames?.[0],
    deviceId: item.device_ids?.[0],
    connectionStatus: item.device_summary?.connection_status
      ? item.device_summary.connection_status
          .replaceAll('_', ' ')
          .replace(/^./, (value) => value.toUpperCase())
      : 'Unknown',
  }));
  const matchingEmployees = { length: employeeResult?.total ?? 0 };
  const employeeListing = {
    page: employeeResult?.page ?? employeePageNumber,
    pageCount: Math.max(
      1,
      Math.ceil(
        (employeeResult?.total ?? 0) / (employeeResult?.page_size ?? 12),
      ),
    ),
    first: (employeePageNumber - 1) * (employeeResult?.page_size ?? 12),
    items: departmentEmployees,
  };
  const devices = (deviceResult?.items ?? []).map(mapApiDevice);
  const shownDepartments = directory?.items.map(mapApiDepartment) ?? [];
  const detailTabs = useTabs(
    tab,
    (['overview', 'employees', 'devices'] as const).map((value) => ({ value })),
    (item) => {
      setTab(item);
      if (selected)
        window.location.hash = `#/departments?department=${encodeURIComponent(selected.id)}&section=${item}`;
    },
  );
  function openForm(record?: Department) {
    if (!can(record ? 'departments:edit' : 'departments:create')) return;
    setErrors({});
    setDraft(record ? { ...record } : { ...emptyDraft });
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    if (
      mutationInFlight.current ||
      !draft ||
      !can(draft.id ? 'departments:edit' : 'departments:create')
    )
      return;
    const name = draft.name.trim(),
      code = draft.code.trim().toUpperCase();
    const nextErrors = {
      name:
        name.length < 2
          ? 'Enter at least two characters.'
          : records.some(
                (item) =>
                  item.id !== draft.id &&
                  item.name.toLowerCase() === name.toLowerCase(),
              )
            ? 'Department name already exists.'
            : undefined,
      code:
        code && !/^[A-Z0-9_-]{2,20}$/.test(code)
          ? 'Use 2–20 letters, numbers, underscores or hyphens.'
          : records.some(
                (item) =>
                  item.id !== draft.id && item.code && item.code === code,
              )
            ? 'Department code already exists.'
            : undefined,
    };
    setErrors(nextErrors);
    if (nextErrors.name || nextErrors.code) {
      notify(
        'Unable to save department. Check the highlighted fields.',
        'error',
      );
      return;
    }
    mutationInFlight.current = true;
    setBusy(true);
    try {
      const payload = {
        name,
        code: code || null,
        description: draft.description.trim(),
        manager_name: draft.manager.trim(),
        status: draft.status.toLowerCase() as 'active' | 'inactive',
      };
      const saved = draft.id
        ? await api.updateDepartment(draft.id, payload)
        : await api.createDepartment(payload);
      const mapped = mapApiDepartment(saved);
      setRecords((items) =>
        draft.id
          ? items.map((item) => (item.id === draft.id ? mapped : item))
          : [...items, mapped],
      );
      formRef.current?.close();
      setDraft(null);
      setRevision((value) => value + 1);
      notify(draft.id ? 'Department updated' : 'Department created');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    } finally {
      mutationInFlight.current = false;
      setBusy(false);
    }
  }
  async function toggleStatus(record: Department) {
    if (mutationInFlight.current || !can('departments:edit')) return;
    mutationInFlight.current = true;
    setBusy(true);
    try {
      const updated = await api.updateDepartment(record.id, {
        status: record.status === 'Active' ? 'inactive' : 'active',
      });
      setRecords((items) =>
        items.map((item) =>
          item.id === record.id ? mapApiDepartment(updated) : item,
        ),
      );
      setRevision((value) => value + 1);
      notify(
        record.status === 'Active'
          ? 'Department disabled'
          : 'Department enabled',
      );
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    } finally {
      mutationInFlight.current = false;
      setBusy(false);
    }
  }
  async function remove() {
    if (
      mutationInFlight.current ||
      !deleteTarget ||
      !dependencies?.can_delete ||
      !can('departments:delete')
    )
      return;
    const id = deleteTarget.id;
    mutationInFlight.current = true;
    setBusy(true);
    try {
      await api.deleteDepartment(id);
      setRecords((items) => items.filter((item) => item.id !== id));
      deleteRef.current?.close();
      setDeleteTarget(null);
      if (selectedId === id) window.location.hash = '#/departments';
      setRevision((value) => value + 1);
      notify('Department deleted');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    } finally {
      mutationInFlight.current = false;
      setBusy(false);
    }
  }
  return (
    <div className="org-dept people-workspace">
      <div className="org-dept__intro">
        <div>
          <p className="page__eyebrow">PEOPLE / DEPARTMENTS</p>
          <h1 ref={headingRef} tabIndex={-1}>
            {selected?.name ?? 'Departments'}
          </h1>
          <p className="page__description">
            {selected
              ? 'Department details, employee membership and assigned devices.'
              : 'Create the departments that reflect your organization.'}
          </p>
        </div>
        {!selected && (
          <button
            type="button"
            className="org-dept__primary"
            disabled={!can('departments:create')}
            onClick={() => openForm()}
          >
            <span aria-hidden="true">＋</span> Add Department
          </button>
        )}
      </div>
      {selected ? (
        <>
          <a className="org-dept__back" href="#/departments">
            ← All departments
          </a>
          <div className="org-dept__hero">
            <div>
              <span className="org-dept__badge">{selected.status}</span>
              <p>
                {selected.code || 'No code'} ·{' '}
                {selected.manager || 'Manager not assigned'}
              </p>
              <p>{selected.description || 'No description added.'}</p>
            </div>
            <div className="org-dept__hero-actions">
              <button
                type="button"
                disabled={busy || !can('departments:edit')}
                onClick={() => openForm(selected)}
              >
                Edit
              </button>
              <button
                type="button"
                disabled={busy || !can('departments:edit')}
                onClick={() => toggleStatus(selected)}
              >
                {selected.status === 'Active' ? 'Disable' : 'Enable'}
              </button>
              <button
                type="button"
                className="org-dept__danger"
                disabled={!can('departments:delete')}
                onClick={() => setDeleteTarget(selected)}
              >
                Delete
              </button>
            </div>
          </div>
          <div className="org-dept__metrics">
            <div>
              <Icon name="people" />
              <span>Employees</span>
              <strong>{selected.employeeCount ?? 0}</strong>
            </div>
            <div>
              <Icon name="devices" />
              <span>Assigned devices</span>
              <strong>
                {canViewDevices ? (selected.deviceCount ?? 0) : 'Restricted'}
              </strong>
            </div>
            <div>
              <Icon name="departments" />
              <span>Department status</span>
              <strong>{selected.status}</strong>
            </div>
          </div>
          <div
            className="org-dept__tabs"
            {...detailTabs.listProps}
            aria-label="Department details"
          >
            {(['overview', 'employees', 'devices'] as const).map((item) => (
              <button {...detailTabs.getTabProps(item)} key={item}>
                {item[0].toUpperCase() + item.slice(1)}
              </button>
            ))}
          </div>
          <section className="org-dept__detail" {...detailTabs.panelProps}>
            {tab === 'overview' ? (
              <>
                <h2>Overview</h2>
                <dl className="department-overview-facts">
                  <div>
                    <dt>Code</dt>
                    <dd>{selected.code || 'Not assigned'}</dd>
                  </div>
                  <div>
                    <dt>Manager</dt>
                    <dd>{selected.manager || 'Not assigned'}</dd>
                  </div>
                </dl>
              </>
            ) : tab === 'employees' ? (
              <>
                <div className="org-dept__employee-heading">
                  <div>
                    <h2>Employees</h2>
                    <p>People assigned to {selected.name}.</p>
                  </div>
                  <span className="org-dept__count">
                    {selected.employeeCount ?? 0} employee
                    {selected.employeeCount === 1 ? '' : 's'}
                  </span>
                </div>
                {(selected.employeeCount ?? 0) > 0 ? (
                  <>
                    <div className="org-dept__employee-filters">
                      <SearchInput
                        label="Search department employees"
                        value={employeeQuery}
                        onChange={(event) => {
                          setEmployeeQuery(event.target.value);
                          setEmployeePageNumber(1);
                        }}
                        placeholder="Name, Employee ID, EC number or category"
                      />
                      <label>
                        Category
                        <select
                          value={employeeCategory}
                          onChange={(event) => {
                            setEmployeeCategory(event.target.value);
                            setEmployeePageNumber(1);
                          }}
                        >
                          <option value="all">All categories</option>
                          {employeeCategories.map((category) => (
                            <option key={category} value={category}>
                              {category}
                            </option>
                          ))}
                        </select>
                      </label>
                      {canViewDevices && (
                        <label>
                          Device assignment
                          <select
                            value={deviceFilter}
                            onChange={(event) => {
                              setDeviceFilter(
                                event.target.value as DeviceFilter,
                              );
                              setEmployeePageNumber(1);
                            }}
                          >
                            <option value="all">All employees</option>
                            <option value="assigned">With a device</option>
                            <option value="unassigned">Without a device</option>
                          </select>
                        </label>
                      )}
                    </div>
                    {relatedLoading && (
                      <p role="status">Loading department employees...</p>
                    )}
                    {relatedError && (
                      <p role="alert">
                        {relatedError}{' '}
                        <button
                          type="button"
                          onClick={() => setRevision((n) => n + 1)}
                        >
                          Retry employees
                        </button>
                      </p>
                    )}
                    <p className="org-dept__results" role="status">
                      {matchingEmployees.length
                        ? `Showing ${employeeListing.first + 1}–${employeeListing.first + employeeListing.items.length} of ${matchingEmployees.length} employees`
                        : 'No employees match these filters'}
                    </p>
                    {relatedLoading ||
                    relatedError ? null : matchingEmployees.length ? (
                      <>
                        <div
                          className="org-dept__employee-grid"
                          aria-label="Department employees"
                        >
                          {employeeListing.items.map((employee) => (
                            <a
                              className="org-dept__employee-card"
                              href={`#/employees/${encodeURIComponent(employee.id)}?department=${encodeURIComponent(selected.id)}`}
                              key={employee.id}
                            >
                              <span className="org-dept__employee-identity">
                                <span
                                  className="org-dept__employee-avatar"
                                  aria-hidden="true"
                                >
                                  {employeeInitials(employee.name)}
                                </span>
                                <span className="org-dept__employee-name">
                                  <strong>{employee.name}</strong>
                                  <small>{employee.employeeCode}</small>
                                </span>
                                <Icon name="chevron" size={16} />
                              </span>
                              <span className="org-dept__employee-meta">
                                <span>{employee.category}</span>
                              </span>
                              <span className="org-dept__employee-device">
                                <span>
                                  {!canViewDevices
                                    ? 'Device details restricted'
                                    : employee.deviceCount
                                      ? `${employee.deviceCount} assigned device${employee.deviceCount === 1 ? '' : 's'} · ${employee.deviceHostname || employee.deviceId}`
                                      : 'No device assigned'}
                                </span>
                                {canViewDevices && employee.deviceCount > 0 && (
                                  <strong>{employee.connectionStatus}</strong>
                                )}
                              </span>
                              <span className="org-dept__profile-link">
                                View Profile
                              </span>
                            </a>
                          ))}
                        </div>
                        {employeeListing.pageCount > 1 && (
                          <nav
                            className="org-dept__pagination"
                            aria-label="Employee directory pages"
                          >
                            <button
                              type="button"
                              disabled={employeeListing.page === 1}
                              onClick={() =>
                                setEmployeePageNumber(employeeListing.page - 1)
                              }
                            >
                              Previous
                            </button>
                            <span>
                              Page {employeeListing.page} of{' '}
                              {employeeListing.pageCount}
                            </span>
                            <button
                              type="button"
                              disabled={
                                employeeListing.page ===
                                employeeListing.pageCount
                              }
                              onClick={() =>
                                setEmployeePageNumber(employeeListing.page + 1)
                              }
                            >
                              Next
                            </button>
                          </nav>
                        )}
                      </>
                    ) : (
                      <p className="org-dept__filter-empty">
                        No employees match these filters. Try a different
                        search, category, or device assignment.
                      </p>
                    )}
                  </>
                ) : (
                  <div className="org-dept__filter-empty">
                    <p>No employees are assigned to this department.</p>
                    <a
                      href={`#/employees?department=${encodeURIComponent(selected.id)}`}
                    >
                      Open employee directory →
                    </a>
                  </div>
                )}
              </>
            ) : tab === 'devices' ? (
              <>
                <h2>Devices</h2>
                {relatedLoading && (
                  <p role="status">Loading department devices...</p>
                )}
                {relatedError && (
                  <p role="alert">
                    {relatedError}{' '}
                    <button
                      type="button"
                      onClick={() => setRevision((n) => n + 1)}
                    >
                      Retry devices
                    </button>
                  </p>
                )}
                {!canViewDevices ? (
                  <p>Device details are not available for your role.</p>
                ) : relatedLoading || relatedError ? null : devices.some(
                    (device) => device.assignment?.departmentId === selected.id,
                  ) ? (
                  <>
                    <div className="org-dept__employee-grid">
                      {devices
                        .filter(
                          (device) =>
                            device.assignment?.departmentId === selected.id,
                        )
                        .map((device) => (
                          <a
                            className="org-dept__employee-card"
                            key={device.id}
                            href={
                              canViewEmployees && device.assignment
                                ? employeeDetailHash(
                                    device.assignment.employeeId,
                                    'overview',
                                    selected.id,
                                    device.id,
                                  )
                                : `#/devices?device=${encodeURIComponent(device.id)}`
                            }
                          >
                            <strong>{device.hostname || device.id}</strong>
                            <span>
                              {device.id} · {device.ipAddress || '—'}
                            </span>
                            <span>
                              {device.connectionStatus} · Agent{' '}
                              {device.agentVersion || 'not connected'}
                            </span>
                          </a>
                        ))}
                    </div>
                    <nav
                      className="directory-pagination"
                      aria-label="Department device pages"
                    >
                      <span>
                        {deviceResult?.total ?? 0} devices - Page {devicePage}{' '}
                        of{' '}
                        {Math.max(
                          1,
                          Math.ceil(
                            (deviceResult?.total ?? 0) /
                              (deviceResult?.page_size ?? 20),
                          ),
                        )}
                      </span>
                      <button
                        type="button"
                        disabled={devicePage === 1}
                        onClick={() => setDevicePage((n) => n - 1)}
                      >
                        Previous
                      </button>
                      <button
                        type="button"
                        disabled={
                          devicePage * (deviceResult?.page_size ?? 20) >=
                          (deviceResult?.total ?? 0)
                        }
                        onClick={() => setDevicePage((n) => n + 1)}
                      >
                        Next
                      </button>
                    </nav>
                  </>
                ) : (
                  <p>No devices are assigned to this department.</p>
                )}
              </>
            ) : null}
          </section>
        </>
      ) : (
        <>
          <div className="org-dept__summary">
            <div>
              <span>Departments</span>
              <strong>{directory?.counts.total ?? records.length}</strong>
            </div>
            <div>
              <span>Active</span>
              <strong>
                {directory?.counts.active ??
                  records.filter((item) => item.status === 'Active').length}
              </strong>
            </div>
            <div>
              <span>Inactive</span>
              <strong>
                {directory?.counts.inactive ??
                  records.filter((item) => item.status === 'Inactive').length}
              </strong>
            </div>
          </div>
          {selectedId && !selected && (
            <div className="org-dept__legacy">
              This department is not available.
            </div>
          )}
          {loading && <p role="status">Loading departments...</p>}
          {loadError && (
            <p role="alert">
              {loadError}{' '}
              <DirectoryRetryButton
                onRetry={() => setRevision((value) => value + 1)}
              >
                Retry departments
              </DirectoryRetryButton>
            </p>
          )}
          {records.length === 0 && !directory && !loading && !loadError ? (
            <div className="org-dept__empty">
              <span className="org-dept__empty-icon">
                <Icon name="departments" size={30} />
              </span>
              <h2>No departments created.</h2>
              <p>
                Add a department to organize future managed-device assignments.
              </p>
            </div>
          ) : (
            <section className="org-dept__directory">
              <div className="org-dept__directory-head">
                <h2>Department directory</h2>
                <SearchInput
                  label="Search departments"
                  value={query}
                  onChange={(event) => {
                    setQuery(event.target.value);
                    setDirectoryPage(1);
                  }}
                  placeholder="Name, code, or manager"
                />
              </div>
              <label>
                Status
                <select
                  aria-label="Department status filter"
                  value={statusFilter}
                  onChange={(event) => {
                    setStatusFilter(event.target.value);
                    setDirectoryPage(1);
                  }}
                >
                  <option value="all">All statuses</option>
                  <option value="active">Active</option>
                  <option value="inactive">Inactive</option>
                </select>
              </label>
              <div
                className="org-dept__table-wrap people-directory-table"
                aria-busy={loading}
                data-directory-scroll
                role="region"
                aria-label="Department directory"
                tabIndex={0}
              >
                <table>
                  <thead>
                    <tr>
                      <th>Department</th>
                      <th>Code</th>
                      <th>Manager</th>
                      <th>Employees</th>
                      <th>Devices</th>
                      <th>Status</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(!loading && !loadError ? shownDepartments : []).map(
                      (record) => (
                        <tr key={record.id}>
                          <th scope="row">
                            <a
                              href={`#/departments?department=${encodeURIComponent(record.id)}`}
                            >
                              {record.name}
                            </a>
                          </th>
                          <td data-label="Code">{record.code || '—'}</td>
                          <td data-label="Manager">
                            {record.manager || 'Unassigned'}
                          </td>
                          <td data-label="Employees">
                            {record.employeeCount ?? 0}
                          </td>
                          <td data-label="Devices">
                            {canViewDevices
                              ? (record.deviceCount ??
                                devices.filter(
                                  (device) =>
                                    device.assignment?.departmentId ===
                                    record.id,
                                ).length)
                              : 'Restricted'}
                          </td>
                          <td data-label="Status">{record.status}</td>
                          <td data-label="Actions">
                            <div className="people-row-actions">
                              <button
                                type="button"
                                disabled={busy || !can('departments:edit')}
                                onClick={() => openForm(record)}
                              >
                                Edit
                              </button>{' '}
                              <button
                                type="button"
                                disabled={busy || !can('departments:edit')}
                                onClick={() => toggleStatus(record)}
                              >
                                {record.status === 'Active'
                                  ? 'Disable'
                                  : 'Enable'}
                              </button>{' '}
                              <button
                                type="button"
                                disabled={!can('departments:delete')}
                                onClick={() => setDeleteTarget(record)}
                              >
                                Delete
                              </button>
                            </div>{' '}
                          </td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
                {!loading && !loadError && shownDepartments.length === 0 && (
                  <div className="org-dept__no-results">
                    No departments match this search.
                  </div>
                )}
              </div>
              {directory && (
                <nav
                  className="directory-pagination"
                  aria-label="Department pages"
                >
                  <span>
                    {directory.total} matching departments - Page{' '}
                    {directoryPage} of{' '}
                    {Math.max(
                      1,
                      Math.ceil(directory.total / directory.page_size),
                    )}
                  </span>
                  <button
                    disabled={loading || directoryPage === 1}
                    onClick={() => setDirectoryPage((value) => value - 1)}
                  >
                    Previous
                  </button>
                  <button
                    disabled={
                      loading ||
                      directoryPage * directory.page_size >= directory.total
                    }
                    onClick={() => setDirectoryPage((value) => value + 1)}
                  >
                    Next
                  </button>
                </nav>
              )}
            </section>
          )}
        </>
      )}
      <dialog
        ref={formRef}
        className="org-dept__dialog people-dialog"
        onClose={() => setDraft(null)}
        aria-label={draft?.id ? 'Edit department' : 'Add department'}
      >
        {draft && (
          <form noValidate onSubmit={save}>
            <h2>{draft.id ? 'Edit Department' : 'Add Department'}</h2>
            <p>Changes are saved to the local administration API.</p>
            <label>
              Department name <span aria-hidden="true">*</span>
              <input
                autoFocus
                value={draft.name}
                onChange={(event) => {
                  setDraft({ ...draft, name: event.target.value });
                  setErrors((items) => ({ ...items, name: undefined }));
                }}
                aria-invalid={Boolean(errors.name)}
                maxLength={120}
              />
              {errors.name && <small role="alert">{errors.name}</small>}
            </label>
            <label>
              Department code (optional)
              <input
                value={draft.code}
                onChange={(event) => {
                  setDraft({ ...draft, code: event.target.value });
                  setErrors((items) => ({ ...items, code: undefined }));
                }}
                aria-invalid={Boolean(errors.code)}
                maxLength={20}
              />
              {errors.code && <small role="alert">{errors.code}</small>}
            </label>
            <label>
              Description (optional)
              <textarea
                value={draft.description}
                onChange={(event) =>
                  setDraft({ ...draft, description: event.target.value })
                }
                maxLength={500}
                rows={3}
              />
            </label>
            <label>
              Department manager (optional)
              <input
                value={draft.manager}
                onChange={(event) =>
                  setDraft({ ...draft, manager: event.target.value })
                }
                maxLength={120}
              />
            </label>
            <label>
              Status
              <select
                value={draft.status}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    status: event.target.value as Draft['status'],
                  })
                }
              >
                <option>Active</option>
                <option>Inactive</option>
              </select>
            </label>
            <div className="org-dept__dialog-actions">
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  formRef.current?.close();
                  setDraft(null);
                }}
              >
                Cancel
              </button>
              <button
                type="submit"
                className="org-dept__primary"
                disabled={
                  busy ||
                  !can(draft.id ? 'departments:edit' : 'departments:create')
                }
              >
                {busy
                  ? 'Saving...'
                  : draft.id
                    ? 'Save Changes'
                    : 'Add Department'}
              </button>
            </div>
          </form>
        )}
      </dialog>
      <dialog
        ref={deleteRef}
        className="org-dept__dialog org-dept__dialog--confirm people-dialog"
        onClose={() => setDeleteTarget(null)}
        aria-label="Confirm department deletion"
      >
        {deleteTarget && (
          <div>
            <h2>Delete “{deleteTarget.name}”?</h2>
            <p>
              {devices.some(
                (device) => device.assignment?.departmentId === deleteTarget.id,
              )
                ? 'This department contains assigned devices. Move assignments to another department or unassign affected devices before deletion.'
                : 'This permanently removes the empty department and records an audit event.'}
            </p>
            {!dependencies && !dependencyError && (
              <p role="status">Checking protected dependencies...</p>
            )}
            {dependencyError && (
              <p role="alert">{dependencyError} Close and reopen to retry.</p>
            )}
            {dependencies && !dependencies.can_delete && (
              <div role="alert">
                <p>
                  This department cannot be deleted. Deactivate it to preserve
                  related records.
                </p>
                <ul>
                  {dependencies.dependencies.map((item) => (
                    <li key={item.name}>
                      {item.name.replaceAll('_', ' ')}: {item.count}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="org-dept__dialog-actions">
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  deleteRef.current?.close();
                  setDeleteTarget(null);
                }}
              >
                Cancel
              </button>
              <button
                type="button"
                className="org-dept__danger"
                disabled={
                  busy ||
                  !dependencies?.can_delete ||
                  !can('departments:delete')
                }
                onClick={remove}
              >
                Delete Department
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
