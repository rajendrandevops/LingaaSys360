import SearchInput from './SearchInput';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type Ref,
} from 'react';
import { api, apiErrorMessage } from '../lib/api/client';
import { useToast } from './Toast';
import {
  getOperationalDepartments,
  getOperationalEmployees,
  getManagedDevices,
  mapApiDepartment,
  setOperationalDepartments,
  type OperationalDepartment,
} from '../data/operational';
import { Icon } from './ui';
import './departments.css';

type Department = OperationalDepartment;
type Draft = Omit<Department, 'id'> & { id?: string };
type DetailTab = 'overview' | 'employees' | 'devices' | 'settings';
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
  return section === 'employees' ||
    section === 'devices' ||
    section === 'settings'
    ? section
    : 'overview';
}

export default function Departments({
  headingRef,
}: {
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const notify = useToast();
  const [records, setRecords] = useState<Department[]>(
    getOperationalDepartments,
  );
  const [selectedId, setSelectedId] = useState(requestedDepartment);
  const [query, setQuery] = useState('');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [errors, setErrors] = useState<{ name?: string; code?: string }>({});
  const [deleteTarget, setDeleteTarget] = useState<Department | null>(null);
  const [tab, setTab] = useState<DetailTab>(requestedTab);
  const formRef = useRef<HTMLDialogElement>(null);
  const deleteRef = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    setOperationalDepartments(records);
  }, [records]);
  useEffect(() => {
    const onHash = () => {
      setSelectedId(requestedDepartment());
      setTab(requestedTab());
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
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
  const selected = records.find((record) => record.id === selectedId);
  const employees = getOperationalEmployees();
  const devices = getManagedDevices();
  const matching = useMemo(
    () =>
      records.filter((record) =>
        [record.name, record.code, record.manager, record.description].some(
          (value) => value.toLowerCase().includes(query.trim().toLowerCase()),
        ),
      ),
    [records, query],
  );
  function openForm(record?: Department) {
    setErrors({});
    setDraft(record ? { ...record } : { ...emptyDraft });
  }
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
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
        code && !/^[A-Z0-9-]{2,12}$/.test(code)
          ? 'Use 2–12 letters, numbers, or hyphens.'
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
      notify(draft.id ? 'Department updated' : 'Department created');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }
  async function toggleStatus(record: Department) {
    try {
      const updated = await api.updateDepartment(record.id, {
        status: record.status === 'Active' ? 'inactive' : 'active',
      });
      setRecords((items) =>
        items.map((item) =>
          item.id === record.id ? mapApiDepartment(updated) : item,
        ),
      );
      notify(
        record.status === 'Active'
          ? 'Department disabled'
          : 'Department enabled',
      );
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }
  async function remove() {
    if (!deleteTarget) return;
    const id = deleteTarget.id;
    if (
      getManagedDevices().some(
        (device) => device.assignment?.departmentId === id,
      )
    ) {
      notify(
        'This department contains assigned devices. Move assignments to another department or unassign affected devices before deletion.',
        'error',
      );
      return;
    }
    try {
      await api.deleteDepartment(id);
      setRecords((items) => items.filter((item) => item.id !== id));
      deleteRef.current?.close();
      setDeleteTarget(null);
      if (selectedId === id) window.location.hash = '#/departments';
      notify('Department deleted');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }
  return (
    <div className="org-dept">
      <div className="org-dept__intro">
        <div>
          <p className="page__eyebrow">PEOPLE / DEPARTMENTS</p>
          <h1 ref={headingRef} tabIndex={-1}>
            {selected?.name ?? 'Departments'}
          </h1>
          <p className="page__description">
            {selected
              ? 'Department structure and future employee and device assignments.'
              : 'Create the departments that reflect your organization.'}
          </p>
        </div>
        <button
          type="button"
          className="org-dept__primary"
          onClick={() => openForm()}
        >
          <span aria-hidden="true">＋</span> Add Department
        </button>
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
              <button type="button" onClick={() => openForm(selected)}>
                Edit
              </button>
              <button type="button" onClick={() => toggleStatus(selected)}>
                {selected.status === 'Active' ? 'Disable' : 'Enable'}
              </button>
              <button
                type="button"
                className="org-dept__danger"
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
              <strong>
                {
                  employees.filter(
                    (employee) => employee.departmentId === selected.id,
                  ).length
                }
              </strong>
            </div>
            <div>
              <Icon name="devices" />
              <span>Assigned devices</span>
              <strong>
                {
                  devices.filter(
                    (device) => device.assignment?.departmentId === selected.id,
                  ).length
                }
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
            role="tablist"
            aria-label="Department details"
          >
            {(['overview', 'employees', 'devices', 'settings'] as const).map(
              (item) => (
                <button
                  type="button"
                  role="tab"
                  aria-selected={tab === item}
                  key={item}
                  onClick={() => {
                    setTab(item);
                    window.location.hash = `#/departments?department=${encodeURIComponent(
                      selected.id,
                    )}&section=${item}`;
                  }}
                >
                  {item[0].toUpperCase() + item.slice(1)}
                </button>
              ),
            )}
          </div>
          <section className="org-dept__detail" role="tabpanel">
            {tab === 'overview' ? (
              <>
                <h2>Overview</h2>
                <p>
                  Department identity, staffing, and device assignment summary.
                </p>
                <div className="ops-facts">
                  {[
                    ['Department code', selected.code || 'Not set'],
                    ['Manager', selected.manager || 'Manager not assigned'],
                    [
                      'Employees',
                      String(
                        employees.filter(
                          (employee) => employee.departmentId === selected.id,
                        ).length,
                      ),
                    ],
                    [
                      'Assigned devices',
                      String(
                        devices.filter(
                          (device) =>
                            device.assignment?.departmentId === selected.id,
                        ).length,
                      ),
                    ],
                    ['Status', selected.status],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <span>{label}</span>
                      <strong>{value}</strong>
                    </div>
                  ))}
                </div>
              </>
            ) : tab === 'employees' ? (
              <>
                <h2>Employees</h2>
                {employees.filter(
                  (employee) => employee.departmentId === selected.id,
                ).length ? (
                  <div className="org-dept__employee-grid">
                    {employees
                      .filter(
                        (employee) => employee.departmentId === selected.id,
                      )
                      .map((employee) => (
                        <a
                          className="org-dept__employee-card"
                          href={`#/employees/${encodeURIComponent(
                            employee.id,
                          )}?department=${encodeURIComponent(selected.id)}`}
                          key={employee.id}
                        >
                          <strong>{employee.name}</strong>
                          <span>
                            {employee.employeeCode} ·{' '}
                            {employee.devices[0]?.observedSessions[0]
                              ?.username || 'No session observed'}
                          </span>
                          <span>
                            Hostname: {employee.devices[0]?.hostname || '—'} ·
                            IP: {employee.devices[0]?.ipAddress || '—'}
                          </span>
                          <span>
                            {employee.devices[0]?.connectionStatus || 'Offline'}{' '}
                            · Agent:{' '}
                            {employee.devices[0]?.agentVersion
                              ? 'Connected'
                              : 'Not enrolled'}
                          </span>
                        </a>
                      ))}
                  </div>
                ) : (
                  <>
                    <p>No employees are assigned to this department.</p>
                    <a href="#/devices">Review unassigned devices →</a>
                  </>
                )}
              </>
            ) : tab === 'devices' ? (
              <>
                <h2>Devices</h2>
                {devices.some(
                  (device) => device.assignment?.departmentId === selected.id,
                ) ? (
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
                          href={`#/devices?device=${encodeURIComponent(device.id)}`}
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
                ) : (
                  <p>No devices are assigned to this department.</p>
                )}
              </>
            ) : (
              <>
                <h2>Department settings</h2>
                <p>Status: {selected.status}</p>
                <p>Code: {selected.code || 'Not set'}</p>
                <button type="button" onClick={() => openForm(selected)}>
                  Edit department details
                </button>
              </>
            )}
          </section>
        </>
      ) : (
        <>
          <div className="org-dept__summary">
            <div>
              <span>Departments</span>
              <strong>{records.length}</strong>
            </div>
            <div>
              <span>Active</span>
              <strong>
                {records.filter((item) => item.status === 'Active').length}
              </strong>
            </div>
            <div>
              <span>Inactive</span>
              <strong>
                {records.filter((item) => item.status === 'Inactive').length}
              </strong>
            </div>
          </div>
          {selectedId && !selected && (
            <div className="org-dept__legacy">
              This department is not available.
            </div>
          )}
          {records.length === 0 ? (
            <div className="org-dept__empty">
              <span className="org-dept__empty-icon">
                <Icon name="departments" size={30} />
              </span>
              <h2>No departments created.</h2>
              <p>
                Add a department to organize future managed-device assignments.
              </p>
              <button
                type="button"
                className="org-dept__primary"
                onClick={() => openForm()}
              >
                ＋ Add Department
              </button>
            </div>
          ) : (
            <section className="org-dept__directory">
              <div className="org-dept__directory-head">
                <h2>Department directory</h2>
                <SearchInput
                  label="Search departments"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                  placeholder="Name, code, or manager"
                />
              </div>
              <div className="org-dept__table-wrap">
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
                    {matching.map((record) => (
                      <tr key={record.id}>
                        <th>
                          <a
                            href={`#/departments?department=${encodeURIComponent(record.id)}`}
                          >
                            {record.name}
                          </a>
                        </th>
                        <td>{record.code || '—'}</td>
                        <td>{record.manager || 'Unassigned'}</td>
                        <td>
                          {
                            employees.filter(
                              (employee) => employee.departmentId === record.id,
                            ).length
                          }
                        </td>
                        <td>
                          {
                            devices.filter(
                              (device) =>
                                device.assignment?.departmentId === record.id,
                            ).length
                          }
                        </td>
                        <td>{record.status}</td>
                        <td>
                          <button
                            type="button"
                            onClick={() => openForm(record)}
                          >
                            Edit
                          </button>{' '}
                          <button
                            type="button"
                            onClick={() => toggleStatus(record)}
                          >
                            {record.status === 'Active' ? 'Disable' : 'Enable'}
                          </button>{' '}
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(record)}
                          >
                            Delete
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {matching.length === 0 && (
                  <div className="org-dept__no-results">
                    No departments match this search.
                  </div>
                )}
              </div>
            </section>
          )}
        </>
      )}
      <dialog
        ref={formRef}
        className="org-dept__dialog"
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
                maxLength={80}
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
                maxLength={12}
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
                maxLength={300}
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
                maxLength={80}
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
                onClick={() => {
                  formRef.current?.close();
                  setDraft(null);
                }}
              >
                Cancel
              </button>
              <button type="submit" className="org-dept__primary">
                {draft.id ? 'Save Changes' : 'Add Department'}
              </button>
            </div>
          </form>
        )}
      </dialog>
      <dialog
        ref={deleteRef}
        className="org-dept__dialog org-dept__dialog--confirm"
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
            <div className="org-dept__dialog-actions">
              <button
                type="button"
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
