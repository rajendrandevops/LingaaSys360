import {
  useEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from 'react';
import { api, type AdminUser, type ApiDepartment } from '../../lib/api/client';
import type {
  MonitoringModule,
  MonitoringQuery,
} from '../../lib/api/monitoring';
import {
  initialMonitoringRange,
  rangeError,
  uuidPattern,
} from '../../lib/monitoring';

export function Dialog({
  title,
  children,
  onClose,
  busy = false,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  busy?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const node = ref.current;
    const opener =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    node?.showModal();
    return () => {
      node?.close();
      if (opener?.isConnected) opener.focus();
    };
  }, []);
  return (
    <dialog
      ref={ref}
      className="ops-dialog monitoring-dialog"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
    >
      <div className="monitoring-dialog__heading">
        <h2>{title}</h2>
        <button
          type="button"
          disabled={busy}
          onClick={onClose}
          aria-label={`Close ${title}`}
        >
          Close
        </button>
      </div>
      {children}
    </dialog>
  );
}
export function Pager({
  page,
  total,
  size = 20,
  setPage,
  busy,
  label,
}: {
  page: number;
  total: number;
  size?: number;
  setPage: (n: number) => void;
  busy: boolean;
  label: string;
}) {
  const count = Math.max(1, Math.ceil(total / size));
  return (
    <nav className="directory-pagination" aria-label={`${label} pages`}>
      <span>
        {total} records · Page {page} of {count}
      </span>
      <button disabled={busy || page <= 1} onClick={() => setPage(page - 1)}>
        Previous
      </button>
      <button
        disabled={busy || page >= count}
        onClick={() => setPage(page + 1)}
      >
        Next
      </button>
    </nav>
  );
}
export function ScopeFilters({
  module,
  analytics,
  currentUser,
  onApply,
  busy,
  initial,
}: {
  module: MonitoringModule;
  analytics: boolean;
  currentUser: AdminUser;
  onApply: (q: MonitoringQuery) => void;
  busy: boolean;
  initial: MonitoringQuery;
}) {
  const [draft, setDraft] = useState<MonitoringQuery>({
    ...initialMonitoringRange(),
    ...initial,
  });
  const [departments, setDepartments] = useState<ApiDepartment[]>([]);
  const [directoryError, setDirectoryError] = useState('');
  const [error, setError] = useState('');
  const departmentPermission =
    currentUser.is_super_admin ||
    currentUser.permissions.includes('departments:view');
  useEffect(() => {
    if (!departmentPermission) return;
    let active = true;
    api
      .departments()
      .then((rows) => {
        if (active) setDepartments(rows);
      })
      .catch(() => {
        if (active)
          setDirectoryError(
            'Department options unavailable. An authorized department UUID can still be used.',
          );
      });
    return () => {
      active = false;
    };
  }, [departmentPermission]);
  const field = (key: keyof MonitoringQuery, value: string) =>
    setDraft((v) => ({ ...v, [key]: value }));
  return (
    <form
      className="monitoring-filters"
      onSubmit={(event) => {
        event.preventDefault();
        const invalid =
          rangeError(
            draft.date_from ?? '',
            draft.date_to ?? '',
            module === 'attendance',
          ) ||
          ([
            'employee_id',
            'department_id',
            ...(!analytics && module !== 'attendance' ? ['device_id'] : []),
          ].some((key) => {
            const value = draft[key as keyof MonitoringQuery];
            return value && !uuidPattern.test(value);
          })
            ? 'Enter valid UUIDs for identity filters.'
            : '');
        setError(invalid);
        if (!invalid) onApply({ ...draft });
      }}
    >
      <div className="ops-filters">
        <label>
          From ({module === 'attendance' ? 'work date' : 'UTC'})
          <input
            type="date"
            required
            value={draft.date_from ?? ''}
            onChange={(e) => field('date_from', e.target.value)}
          />
        </label>
        <label>
          To ({module === 'attendance' ? 'work date' : 'UTC'})
          <input
            type="date"
            required
            value={draft.date_to ?? ''}
            onChange={(e) => field('date_to', e.target.value)}
          />
        </label>
        {departmentPermission && !directoryError ? (
          <label>
            Department
            <select
              aria-label="Department"
              value={draft.department_id ?? ''}
              onChange={(e) => field('department_id', e.target.value)}
            >
              <option value="">All authorized departments</option>
              {draft.department_id &&
                !departments.some((d) => d.id === draft.department_id) && (
                  <option value={draft.department_id}>
                    {draft.department_id}
                  </option>
                )}
              {departments.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <label>
            Department UUID
            <input
              value={draft.department_id ?? ''}
              onChange={(e) => field('department_id', e.target.value)}
              placeholder="All authorized departments"
            />
          </label>
        )}
        <label>
          Employee UUID
          <input
            value={draft.employee_id ?? ''}
            onChange={(e) => field('employee_id', e.target.value)}
            placeholder="All authorized employees"
          />
        </label>
        {!analytics && module !== 'attendance' && (
          <label>
            Device UUID
            <input
              value={draft.device_id ?? ''}
              onChange={(e) => field('device_id', e.target.value)}
              placeholder="All authorized devices"
            />
          </label>
        )}
        {module === 'attendance' && (
          <label>
            Search employee ID
            <input
              type="search"
              maxLength={120}
              value={draft.q ?? ''}
              onChange={(e) => field('q', e.target.value)}
            />
          </label>
        )}
        {module === 'usage' && (
          <label>
            Search identity
            <input
              type="search"
              maxLength={120}
              value={draft.q ?? ''}
              onChange={(e) => field('q', e.target.value)}
            />
          </label>
        )}
        {module === 'attendance' && (
          <label>
            Attendance status
            <select
              aria-label="Attendance status"
              value={draft.status ?? ''}
              onChange={(e) => field('status', e.target.value)}
            >
              <option value="">All statuses</option>
              {['present', 'absent', 'leave', 'incomplete'].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        )}
        {!analytics && module === 'usage' && (
          <label>
            Record type
            <select
              aria-label="Record type"
              value={draft.kind ?? 'all'}
              onChange={(e) => field('kind', e.target.value)}
            >
              <option value="all">Applications and domains</option>
              <option value="application">Applications</option>
              <option value="domain">Domains only</option>
            </select>
          </label>
        )}
        {!analytics && (module === 'activity' || module === 'usb') && (
          <label>
            Event state
            <select
              aria-label="Event state"
              value={draft.state ?? ''}
              onChange={(e) => field('state', e.target.value)}
            >
              <option value="">All states</option>
              {(module === 'activity'
                ? ['ACTIVE', 'IDLE', 'LOCKED', 'BREAK', 'OFFLINE', 'UNKNOWN']
                : ['attached', 'detached']
              ).map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        )}
        {!analytics && module === 'usage' && (
          <label>
            Recorded classification
            <select
              aria-label="Recorded classification"
              value={draft.classification ?? ''}
              onChange={(e) => field('classification', e.target.value)}
            >
              <option value="">All classifications</option>
              {['productive', 'neutral', 'unproductive'].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
        )}
      </div>
      {directoryError && <p>{directoryError}</p>}
      {error && (
        <p className="ops-error" role="alert">
          {error}
        </p>
      )}
      <div className="ops-actions">
        <button className="ops-primary" disabled={busy}>
          Apply filters
        </button>
      </div>
    </form>
  );
}
export function useFocusError(
  error: string,
): RefObject<HTMLParagraphElement | null> {
  const ref = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (error) ref.current?.focus();
  }, [error]);
  return ref;
}
