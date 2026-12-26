import { useEffect, useState } from 'react';
import SearchInput from './SearchInput';
import { api, apiErrorMessage, hasAccessToken } from '../lib/api/client';
import { employeeDetailHash } from '../lib/routes';
import {
  endpointWorkspaceHash,
  isLoopbackSearch,
} from '../lib/workspace-navigation';

type WorkspaceResult = {
  id: string;
  kind: string;
  title: string;
  subtitle: string;
  href: string;
};

export default function GlobalSearch({
  compact = false,
  can,
}: {
  compact?: boolean;
  can: (permission: string) => boolean;
}) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState<WorkspaceResult[]>([]);
  const [state, setState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [message, setMessage] = useState('');
  useEffect(() => {
    const close = () => {
      setOpen(false);
      setQuery('');
    };
    window.addEventListener('hashchange', close);
    return () => window.removeEventListener('hashchange', close);
  }, []);
  const permissions = ['employees:view', 'devices:view', 'departments:view']
    .map(can)
    .join(',');

  useEffect(() => {
    const needle = query.trim();
    if (needle.length < 2 || !hasAccessToken()) {
      setResults([]);
      setState('idle');
      return;
    }
    let current = true;
    setResults([]);
    setState('loading');
    setMessage('');
    const timer = window.setTimeout(async () => {
      try {
        const [employeesAllowed, devicesAllowed, departmentsAllowed] =
          permissions.split(',').map((value) => value === 'true');
        const sources: Promise<{ items: WorkspaceResult[]; total: number }>[] =
          [];
        if (employeesAllowed)
          sources.push(
            api.employeeDirectory({ q: needle }).then((result) => ({
              total: result.total,
              items: result.items.map((item) => ({
                id: item.id,
                kind: 'Employee',
                title: item.display_name || item.employee_code,
                subtitle: `${item.employee_code}${item.ec_number ? ` · EC ${item.ec_number}` : ''} · ${item.department_name}`,
                href: employeeDetailHash(item.id, null, item.department_id),
              })),
            })),
          );
        if (devicesAllowed)
          sources.push(
            api.deviceDirectory({ q: needle }).then((result) => ({
              total: result.total,
              items: result.items.map((item) => ({
                id: item.id,
                kind: 'Device',
                title: item.hostname || item.device_uid,
                subtitle: `${item.device_uid} · ${item.employee_id ? `Assigned · ${item.employee_name || item.employee_code}` : 'Unassigned'}`,
                href: endpointWorkspaceHash(item, employeesAllowed),
              })),
            })),
          );
        if (departmentsAllowed)
          sources.push(
            api.departmentDirectory({ q: needle }).then((result) => ({
              total: result.total,
              items: result.items.map((item) => ({
                id: item.id,
                kind: 'Department',
                title: item.name,
                subtitle: item.code || item.status,
                href: `#/departments?department=${encodeURIComponent(item.id)}&section=employees`,
              })),
            })),
          );
        const settled = await Promise.allSettled(sources);
        if (!current) return;
        const records = settled.flatMap((item) =>
          item.status === 'fulfilled' ? item.value.items : [],
        );
        const failed = settled.find((item) => item.status === 'rejected');
        const limited = settled.some(
          (item) =>
            item.status === 'fulfilled' &&
            item.value.total > item.value.items.length,
        );
        setResults(records);
        setState(failed && !records.length ? 'error' : 'idle');
        setMessage(
          failed?.status === 'rejected'
            ? `Some search sources are unavailable. ${apiErrorMessage(failed.reason)}`
            : limited
              ? 'Showing the first 20 matches per directory. Refine your search for more results.'
              : '',
        );
      } catch (error) {
        if (!current) return;
        setResults([]);
        setState('error');
        setMessage(apiErrorMessage(error));
      }
    }, 220);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [query, permissions]);

  const needle = query.trim();
  return (
    <div
      className={`global-search${compact ? ' global-search--compact' : ''}`}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null))
          setOpen(false);
      }}
      onKeyDown={(event) => {
        if (
          event.nativeEvent.isComposing ||
          event.altKey ||
          event.ctrlKey ||
          event.metaKey
        )
          return;
        const input = event.currentTarget.querySelector('input');
        if (event.key === 'Escape') {
          event.preventDefault();
          event.stopPropagation();
          input?.focus();
          setOpen(false);
          return;
        }
        if (!open || needle.length < 2) return;
        const links = Array.from(
          event.currentTarget.querySelectorAll<HTMLAnchorElement>(
            '.global-search__results a[href]',
          ),
        );
        if (!links.length) return;
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          event.preventDefault();
          const current = links.indexOf(
            document.activeElement as HTMLAnchorElement,
          );
          const next =
            current < 0
              ? event.key === 'ArrowDown'
                ? 0
                : links.length - 1
              : (current +
                  (event.key === 'ArrowDown' ? 1 : -1) +
                  links.length) %
                links.length;
          links[next].focus();
        } else if (event.key === 'Enter' && event.target === input) {
          event.preventDefault();
          links[0].click();
        }
      }}
    >
      <SearchInput
        compact={compact}
        label={
          compact
            ? 'Global employee and device search'
            : 'Find a managed device or employee'
        }
        id={compact ? 'top-search' : 'dashboard-search'}
        autoComplete="off"
        maxLength={120}
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        placeholder={
          compact
            ? 'Search Employee ID or device'
            : 'Search Employee ID, hostname, IP or device ID'
        }
        aria-controls={
          compact ? 'top-search-results' : 'dashboard-search-results'
        }
        aria-expanded={open && needle.length >= 2}
      />
      {open && needle.length >= 2 && (
        <div
          className="global-search__results"
          id={compact ? 'top-search-results' : 'dashboard-search-results'}
          role="region"
          aria-label="Search results"
        >
          {!hasAccessToken() ? (
            <p>Sign in to search persisted employee and device records.</p>
          ) : state === 'loading' ? (
            <p role="status">Searching persisted records…</p>
          ) : state === 'error' ? (
            <p>{message}</p>
          ) : results.length ? (
            results.map((result) => (
              <a
                key={`${result.kind}-${result.id}`}
                href={result.href}
                onClick={(event) => {
                  event.currentTarget
                    .closest('.global-search')
                    ?.querySelector('input')
                    ?.focus();
                  setOpen(false);
                  setQuery('');
                }}
              >
                <strong>{result.title}</strong>
                <span>
                  {result.kind} · {result.subtitle}
                </span>
              </a>
            ))
          ) : (
            <p role="status">No matching authorized records found.</p>
          )}
          {message && state !== 'error' && <p>{message}</p>}
          <div className="ops-actions">
            <button
              type="button"
              onClick={(event) => {
                event.currentTarget
                  .closest('.global-search')
                  ?.querySelector('input')
                  ?.focus();
                setOpen(false);
                setQuery('');
              }}
            >
              Clear search
            </button>
          </div>
          {isLoopbackSearch(needle) && (
            <p>
              Loopback addresses identify the local host, not a unique endpoint.
              Select a verified device identity.
            </p>
          )}
          {results.length > 1 && (
            <p>
              Multiple matches — select the intended record. IP addresses may be
              shared.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
