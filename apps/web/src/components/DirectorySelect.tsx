import { useEffect, useId, useRef, useState } from 'react';
import {
  api,
  apiErrorMessage,
  type ApiDepartment,
  type ApiEmployee,
} from '../lib/api/client';

export type DirectoryChoice = ApiDepartment | ApiEmployee;

/** Component-owned, bounded choices; never a shared authorization/data cache. */
export default function DirectorySelect({
  kind,
  label,
  presentation = 'inline',
  searchLabel,
  value,
  onPick,
  onResolved,
  onStatus,
  onQueryChange,
  departmentId = '',
  activeOnly = false,
  canRead = true,
  disabled = false,
  autoLoad = false,
  required = false,
}: {
  kind: 'department' | 'employee';
  presentation?: 'inline' | 'filter';
  label: string;
  searchLabel?: string;
  value: string;
  onPick: (item: DirectoryChoice | null) => void;
  onResolved?: (item: DirectoryChoice) => void;
  onStatus?: (loading: boolean, error: string) => void;
  onQueryChange?: () => void;
  departmentId?: string;
  activeOnly?: boolean;
  canRead?: boolean;
  disabled?: boolean;
  autoLoad?: boolean;
  required?: boolean;
}) {
  const id = useId();
  const picker = useRef<HTMLDetailsElement>(null);
  const [active, setActive] = useState(autoLoad);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [rows, setRows] = useState<DirectoryChoice[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const [pinned, setPinned] = useState<DirectoryChoice | null>(null);
  const selected = useRef<DirectoryChoice | null>(null);
  const callbacks = useRef({ onPick, onResolved, onStatus, onQueryChange });
  callbacks.current = { onPick, onResolved, onStatus, onQueryChange };

  useEffect(() => {
    if (presentation !== 'filter') return;
    const dismiss = (event: PointerEvent) => {
      if (
        event.target instanceof Node &&
        !picker.current?.contains(event.target)
      ) {
        if (picker.current) picker.current.open = false;
      }
    };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [presentation]);

  useEffect(() => {
    setPage(1);
    setRows([]);
  }, [departmentId]);

  useEffect(() => {
    if (!canRead || !value) {
      setPinned(null);
      selected.current = null;
      return;
    }
    if (selected.current?.id === value) return;
    const owner = new AbortController();
    const read =
      kind === 'department'
        ? api.departmentById(value, owner.signal)
        : api.getEmployeeById(value, owner.signal).then((item) => ({
            ...item,
            department_id: item.department_id ?? '',
            department_name: item.department_name ?? '',
            device_ids: (item.devices ?? []).map((device) => device.id),
            device_hostnames: (item.devices ?? []).map(
              (device) => device.hostname,
            ),
          }));
    void read
      .then((item) => {
        if (owner.signal.aborted) return;
        if (
          kind === 'employee' &&
          departmentId &&
          (!('department_id' in item) || item.department_id !== departmentId)
        )
          return;
        selected.current = item;
        setPinned(item);
        callbacks.current.onResolved?.(item);
      })
      .catch((reason) => {
        if (!owner.signal.aborted) {
          setError(apiErrorMessage(reason));
          callbacks.current.onStatus?.(false, apiErrorMessage(reason));
        }
      });
    return () => owner.abort();
  }, [value, kind, departmentId, canRead]);

  useEffect(() => {
    setRows([]);
    setError('');
    if (!active || !canRead) {
      setLoading(false);
      return;
    }
    const owner = new AbortController();
    setLoading(true);
    callbacks.current.onStatus?.(true, '');
    const timer = window.setTimeout(() => {
      let failure = '';
      const read =
        kind === 'department'
          ? api.departmentDirectory(
              { q: query, page, status: activeOnly ? 'active' : 'all' },
              owner.signal,
            )
          : api.employeeDirectory(
              { q: query, page, departmentId },
              owner.signal,
            );
      void read
        .then((result) => {
          if (owner.signal.aborted) return;
          if (!result.items.length && result.total && page > 1)
            setPage(Math.ceil(result.total / result.page_size));
          else {
            setRows(result.items);
            setTotal(result.total);
          }
        })
        .catch((reason) => {
          if (!owner.signal.aborted) {
            failure = apiErrorMessage(reason);
            setError(failure);
            callbacks.current.onStatus?.(false, failure);
          }
        })
        .finally(() => {
          if (!owner.signal.aborted) {
            setLoading(false);
            callbacks.current.onStatus?.(false, failure);
          }
        });
    }, 180);
    return () => {
      owner.abort();
      window.clearTimeout(timer);
    };
  }, [active, canRead, kind, query, page, departmentId, activeOnly, retry]);

  const name = (item: DirectoryChoice) =>
    'employee_code' in item
      ? `${item.display_name || 'Name not provided'} · ${item.employee_code}${item.ec_number ? ` · EC ${item.ec_number}` : ''}`
      : item.name;
  const choices = canRead
    ? pinned?.id === value && !rows.some((item) => item.id === value)
      ? [pinned, ...rows]
      : rows
    : [];
  const fields = (
    <>
      <label htmlFor={`${id}-search`}>{searchLabel ?? `Search ${kind}s`}</label>
      <input
        id={`${id}-search`}
        type="search"
        autoComplete="off"
        maxLength={120}
        value={query}
        disabled={disabled || !canRead}
        onFocus={() => setActive(true)}
        onChange={(event) => {
          setQuery(event.target.value);
          setPage(1);
          setActive(true);
          callbacks.current.onQueryChange?.();
        }}
      />
      <label htmlFor={id}>{label}</label>
      <select
        id={id}
        value={value}
        required={required}
        disabled={disabled || !canRead}
        onFocus={() => setActive(true)}
        onChange={(event) => {
          const item =
            choices.find((row) => row.id === event.target.value) ?? null;
          selected.current = item;
          setPinned(item);
          callbacks.current.onPick(item);
          if (presentation === 'filter' && picker.current) {
            picker.current.open = false;
            picker.current.querySelector('summary')?.focus();
          }
        }}
      >
        <option value="">
          {loading
            ? `Loading ${kind}s…`
            : required
              ? `Select ${kind}`
              : `All ${kind}s`}
        </option>
        {choices.map((item) => (
          <option
            key={item.id}
            value={item.id}
            disabled={
              (kind === 'employee' || activeOnly) &&
              item.status.toLowerCase() !== 'active'
            }
          >
            {name(item)}
          </option>
        ))}
      </select>
      {loading && <p role="status">Loading {kind}s…</p>}
      {error && (
        <p role="alert">
          {error}{' '}
          <button
            type="button"
            onClick={() => {
              setActive(true);
              setRetry((n) => n + 1);
            }}
          >
            Retry {kind}s
          </button>
        </p>
      )}
      {active && !loading && !error && (
        <nav
          className="directory-pagination"
          aria-label={`${label} choices pages`}
        >
          <span>
            {total} matching {kind}s · Page {page} of{' '}
            {Math.max(1, Math.ceil(total / 20))}
          </span>
          <button
            type="button"
            disabled={disabled || page === 1}
            onClick={() => setPage((n) => n - 1)}
          >
            Previous
          </button>
          <button
            type="button"
            disabled={disabled || page * 20 >= total}
            onClick={() => setPage((n) => n + 1)}
          >
            Next
          </button>
        </nav>
      )}
    </>
  );
  if (presentation === 'inline')
    return (
      <div className="device-assignment-field" aria-busy={loading}>
        {fields}
      </div>
    );
  return (
    <div className="directory-filter-field">
      <span>{label}</span>
      <details
        className="directory-filter"
        ref={picker}
        onToggle={(event) => {
          if (event.currentTarget.open) {
            setActive(true);
            event.currentTarget
              .closest('.ops-filters')
              ?.querySelectorAll<HTMLDetailsElement>('details[open]')
              .forEach((other) => {
                if (other !== event.currentTarget) other.open = false;
              });
          }
        }}
        onKeyDown={(event) => {
          if (event.key === 'Escape' && picker.current?.open) {
            event.preventDefault();
            event.stopPropagation();
            picker.current.open = false;
            picker.current.querySelector('summary')?.focus();
          }
        }}
      >
        <summary
          aria-label={`Filter by ${label}`}
          aria-disabled={disabled || !canRead}
          onClick={(event) => {
            if (disabled || !canRead) event.preventDefault();
          }}
        >
          {pinned?.id === value
            ? name(pinned)
            : value
              ? 'Resolving selection...'
              : `All ${kind}s`}
        </summary>
        <div
          className="directory-filter-panel device-assignment-field"
          aria-busy={loading}
        >
          {fields}
          {!canRead && <p>View permission is required to use this filter.</p>}
        </div>
      </details>
    </div>
  );
}
