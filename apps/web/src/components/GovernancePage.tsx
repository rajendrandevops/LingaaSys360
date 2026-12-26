import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  type AdminUser,
  type GovernancePageData,
  type PermissionDescription,
} from '../lib/api/client';
import { formatIstTimestamp } from '../lib/date-time';
import { useToast } from './Toast';
import { prioritizeReportColumns } from '../lib/report-columns';
import './operations.css';
import './reports-layout.css';

type Section = 'roles' | 'audit' | 'alerts' | 'reports';
const labels: Record<Section, string> = {
  roles: 'Roles & Permissions',
  audit: 'Audit Log',
  alerts: 'Alerts',
  reports: 'Reports',
};
type RoleDraft = {
  id?: string;
  name: string;
  description: string;
  permission_keys: string[];
};
function display(value: unknown) {
  if (value === null || value === undefined || value === '')
    return 'Not reported';
  return typeof value === 'object' ? JSON.stringify(value) : String(value);
}
function columnLabel(column: string) {
  const names: Record<string, string> = {
    id: 'ID',
    device_uid: 'Device ID',
    connection_status: 'Connectivity',
    last_seen_at: 'Last heartbeat',
    employee_id: 'Employee ID',
    department_id: 'Department ID',
    actor_user_id: 'Actor ID',
    built_in: 'Built-in role',
  };
  return (
    names[column] ??
    column.replaceAll('_', ' ').replace(/^./, (letter) => letter.toUpperCase())
  );
}
export default function GovernancePage({
  section,
  currentUser,
  headingRef,
}: {
  section: Section;
  currentUser: AdminUser;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const isRoot = currentUser.is_super_admin === true;
  const can = (key: string) =>
    currentUser.is_super_admin || currentUser.permissions.includes(key);
  const [data, setData] = useState<GovernancePageData | null>(null);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('all');
  const [severity, setSeverity] = useState('all');
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [kind, setKind] = useState('inventory');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [exporting, setExporting] = useState<'csv' | 'pdf' | null>(null);
  const [exportError, setExportError] = useState('');
  const pdfAvailable = data?.export_formats?.includes('pdf') ?? false;
  const inFlight = useRef(false);
  const [draft, setDraft] = useState<RoleDraft | null>(null);
  const [permissions, setPermissions] = useState<PermissionDescription[]>([]);
  const [permissionError, setPermissionError] = useState('');
  const [history, setHistory] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const options = {
    q: query,
    page: String(page),
    page_size: '20',
    ...(section === 'audit' ? { actor_name: actor, action } : {}),
    ...(section === 'alerts' ? { status, severity } : {}),
    ...(section === 'reports' ? { kind } : {}),
    ...(start ? { date_from: start } : {}),
    ...(end ? { date_to: end } : {}),
  } as Record<string, string>;
  useEffect(() => {
    let current = true;
    setLoading(true);
    setError('');
    const timer = window.setTimeout(() => {
      api
        .governanceDirectory(section, options)
        .then((result) => {
          if (!current) return;
          if (!result.items.length && page > 1)
            setPage(Math.max(1, Math.ceil(result.total / result.page_size)));
          else setData(result);
        })
        .catch((reason) => current && setError(apiErrorMessage(reason)))
        .finally(() => current && setLoading(false));
    }, 180);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
    // Filter primitives define the request; the options object is reconstructed per render.
  }, [
    section,
    query,
    page,
    status,
    severity,
    actor,
    action,
    start,
    end,
    kind,
    revision,
  ]);
  useEffect(() => {
    if (section !== 'roles') return;
    let current = true;
    api
      .permissionCatalog()
      .then((items) => {
        if (current) {
          setPermissions(items);
          setPermissionError('');
        }
      })
      .catch(
        (reason) => current && setPermissionError(apiErrorMessage(reason)),
      );
    return () => {
      current = false;
    };
  }, [section, revision]);
  useEffect(() => {
    if (!isRoot) setDraft(null);
  }, [isRoot]);
  useEffect(() => {
    if (draft && !dialog.current?.open) dialog.current?.showModal();
    if (!draft && dialog.current?.open) dialog.current.close();
  }, [draft]);
  async function mutate(operation: () => Promise<unknown>, message: string) {
    if (inFlight.current || (section === 'roles' && !isRoot)) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      await operation();
      setDraft(null);
      setRevision((value) => value + 1);
      notify(message);
    } catch (reason) {
      setError(apiErrorMessage(reason));
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }
  function saveRole(event: FormEvent) {
    event.preventDefault();
    if (!isRoot || !draft) return;
    if (
      draft.name.trim().length < 2 ||
      !permissions.length ||
      permissionError
    ) {
      setError(
        'Enter a role name and load the permission catalog before saving.',
      );
      return;
    }
    void mutate(
      () =>
        api.writeRole(draft.id, {
          name: draft.name.trim(),
          description: draft.description.trim(),
          permission_keys: draft.permission_keys,
        }),
      'Role saved. Changed grants revoke affected sessions.',
    );
  }
  async function exportReport(format: 'csv' | 'pdf') {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setExporting(format);
    setExportError('');
    try {
      const result =
        format === 'pdf'
          ? await api.exportPdfReport(options)
          : await api.exportReport(options).then(({ csv, filename }) => ({
              blob: new Blob(['\uFEFF', csv], {
                type: 'text/csv;charset=utf-8',
              }),
              filename,
            }));
      const url = URL.createObjectURL(result.blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = result.filename;
      document.body.appendChild(link);
      try {
        link.click();
      } finally {
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
      notify(`Filtered ${format.toUpperCase()} export prepared.`);
    } catch (reason) {
      setExportError(apiErrorMessage(reason));
    } finally {
      inFlight.current = false;
      setBusy(false);
      setExporting(null);
    }
  }
  const columns =
    section === 'roles'
      ? ['name', 'description', 'user_count']
      : section === 'audit'
        ? [
            'occurred_at',
            'actor_username',
            'action',
            'target_type',
            'target_id',
          ]
        : section === 'alerts'
          ? ['occurred_at', 'rule_name', 'event_summary', 'severity', 'status']
          : prioritizeReportColumns(data?.columns ?? [], kind);
  const change = (setter: (value: string) => void, value: string) => {
    setter(value);
    setPage(1);
  };
  return (
    <div
      className={`ops governance-page${section === 'reports' ? ' reports-page' : ''}`}
    >
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">
            GOVERNANCE / {labels[section].toUpperCase()}
          </p>
          <h1 ref={headingRef} tabIndex={-1}>
            {labels[section]}
          </h1>
        </div>
        <div className="ops-actions">
          <button
            disabled={busy}
            onClick={() => setRevision((value) => value + 1)}
          >
            Refresh {labels[section]}
          </button>
          {section === 'roles' && isRoot && (
            <button
              className="ops-primary"
              disabled={busy || !permissions.length || Boolean(permissionError)}
              aria-describedby={
                !permissions.length && !permissionError
                  ? 'role-catalog-status'
                  : undefined
              }
              onClick={() => {
                setError('');
                setDraft({ name: '', description: '', permission_keys: [] });
              }}
            >
              Create Role
            </button>
          )}
        </div>
      </div>
      {section === 'roles' && !isRoot && (
        <p className="ops-access-note">
          Only the root Super Admin can create, edit or delete shared roles. You
          can review the permissions below.
        </p>
      )}
      {section === 'roles' && (
        <p>
          Built-in roles and Super Admin privileges are protected. Changed
          permission grants revoke affected sessions.{' '}
          {isRoot && <a href="#/user-management">Assign roles through Users</a>}
        </p>
      )}
      {section === 'roles' &&
        isRoot &&
        !permissions.length &&
        !permissionError && (
          <p id="role-catalog-status" role="status" className="ops-hint">
            Role creation is unavailable until the permission catalog is loaded.
          </p>
        )}
      {section === 'audit' && (
        <p>
          Read-only audit history. Legacy/global security events remain Super
          Admin only; scoped events use their immutable event-time department.
          Dates below are UTC.
        </p>
      )}
      {section === 'alerts' && (
        <div>
          <p>
            Persisted alerts only. Evaluation supports active device-status
            policies and real server heartbeat records. Other monitoring
            evaluation and notification dispatch are unavailable.
          </p>
          {currentUser.is_super_admin && can('alerts:edit') && (
            <div className="ops-actions">
              <button
                disabled={busy}
                onClick={() => {
                  if (
                    window.confirm(
                      'Evaluate active device-status policies against current server heartbeat records? This may create real alerts.',
                    )
                  )
                    void mutate(
                      () => api.evaluateAlerts(),
                      'Server heartbeat policy evaluation completed.',
                    );
                }}
              >
                Evaluate heartbeat policies
              </button>
            </div>
          )}
        </div>
      )}
      {section === 'reports' && (
        <>
          <p>
            Persisted administration records only. Monitoring collection reports
            are unavailable. Dates apply to enrollment, assignment start or
            alert event time in UTC, depending on the report.
          </p>
          {can('reports:export') && (
            <div className="ops-export-hint">
              {pdfAvailable
                ? 'Download filtered reports as CSV or PDF. PDF supports up to 1,000 records and requires a recent MFA sign-in.'
                : 'Download available reports as CSV. PDF export is not available on this server.'}
            </div>
          )}
        </>
      )}
      <section className="ops-panel">
        <div className="ops-filters">
          <label>
            Search {labels[section]}
            <input
              value={query}
              onChange={(event) => change(setQuery, event.target.value)}
              maxLength={120}
            />
          </label>
          {section === 'audit' && (
            <>
              <label>
                Actor username
                <input
                  value={actor}
                  onChange={(event) => change(setActor, event.target.value)}
                  maxLength={80}
                />
              </label>
              <label>
                Exact action
                <input
                  value={action}
                  onChange={(event) => change(setAction, event.target.value)}
                  maxLength={120}
                />
              </label>
            </>
          )}
          {section === 'alerts' && (
            <>
              <label>
                Status
                <select
                  aria-label="Alert status filter"
                  value={status}
                  onChange={(event) => change(setStatus, event.target.value)}
                >
                  {['all', 'open', 'acknowledged', 'resolved'].map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
              <label>
                Severity
                <select
                  aria-label="Alert severity filter"
                  value={severity}
                  onChange={(event) => change(setSeverity, event.target.value)}
                >
                  {['all', 'info', 'warning', 'critical'].map((value) => (
                    <option key={value}>{value}</option>
                  ))}
                </select>
              </label>
            </>
          )}
          {section === 'reports' && (
            <label>
              Report
              <select
                aria-label="Report dataset"
                value={kind}
                onChange={(event) => change(setKind, event.target.value)}
              >
                <option value="inventory">Device inventory</option>
                <option value="assignments">Assignment history</option>
                <option value="alerts">Alerts</option>
              </select>
            </label>
          )}
          {section !== 'roles' && (
            <>
              <label>
                From (UTC)
                <input
                  type="date"
                  value={start}
                  onChange={(event) => change(setStart, event.target.value)}
                />
              </label>
              <label>
                Through (UTC)
                <input
                  type="date"
                  value={end}
                  onChange={(event) => change(setEnd, event.target.value)}
                />
              </label>
            </>
          )}
          {section === 'reports' && can('reports:export') && (
            <div className="ops-actions report-export-actions">
              <button
                className="ops-export-pdf"
                disabled={!pdfAvailable || busy || loading || Boolean(error)}
                aria-busy={exporting === 'pdf'}
                title={
                  pdfAvailable
                    ? 'Download the filtered server-generated report'
                    : 'PDF export requires the backend report-generation endpoint'
                }
                onClick={() => void exportReport('pdf')}
              >
                {exporting === 'pdf'
                  ? 'Preparing PDF…'
                  : pdfAvailable
                    ? 'Export PDF'
                    : 'Export PDF (unavailable)'}
              </button>
              <button
                disabled={busy || loading || Boolean(error)}
                aria-busy={exporting === 'csv'}
                onClick={() => void exportReport('csv')}
              >
                Export filtered CSV
              </button>
            </div>
          )}
        </div>
        {exportError && (
          <p className="ops-error" role="alert">
            {exportError}
          </p>
        )}
        {!draft && error && (
          <p className="ops-error" role="alert">
            {error}
          </p>
        )}
        {permissionError && (
          <p role="alert">Permission catalog: {permissionError}</p>
        )}
        {loading ? (
          <p role="status">Loading {labels[section]}...</p>
        ) : (
          !error &&
          data && (
            <>
              {(data.notice || data.scope_notice || data.date_basis) && (
                <p className="ops-hint">
                  {data.notice} {data.scope_notice} {data.date_basis}
                </p>
              )}
              {data.items.length ? (
                <>
                  {section === 'reports' && (
                    <p className="report-table-guidance">
                      All {columns.length} report columns are included. Wide
                      tables scroll horizontally; the identifying column stays
                      visible. Focus the table to scroll with the arrow keys.
                    </p>
                  )}
                  <div
                    className={`ops-table governance-table${section === 'reports' ? ` reports-table${columns.length <= 5 ? ' reports-table--short' : ''}` : ''}`}
                    role="region"
                    aria-label={
                      section === 'reports'
                        ? 'Report results, scroll horizontally for more columns'
                        : `${labels[section]} table`
                    }
                    tabIndex={0}
                  >
                    <table>
                      <thead>
                        <tr>
                          {columns.map((column) => (
                            <th key={column} scope="col">
                              {columnLabel(column)}
                            </th>
                          ))}
                          {section !== 'reports' && <th>Details / Actions</th>}
                        </tr>
                      </thead>
                      <tbody>
                        {data.items.map((item) => (
                          <tr key={String(item.id)}>
                            {columns.map((column) => (
                              <td key={column}>
                                {column.endsWith('_at') && item[column]
                                  ? formatIstTimestamp(String(item[column]))
                                  : display(item[column])}
                              </td>
                            ))}
                            {section !== 'reports' && (
                              <td>
                                {section === 'audit' && (
                                  <details>
                                    <summary>Event details</summary>
                                    <pre>
                                      {JSON.stringify(item.metadata, null, 2)}
                                    </pre>
                                    <small>{display(item.source_ip)}</small>
                                  </details>
                                )}
                                {section === 'roles' && (
                                  <div className="ops-actions">
                                    {item.built_in ? (
                                      <span>Protected built-in role</span>
                                    ) : (
                                      <>
                                        {isRoot && (
                                          <button
                                            disabled={busy}
                                            onClick={() => {
                                              setError('');
                                              setDraft({
                                                id: String(item.id),
                                                name: String(item.name),
                                                description: String(
                                                  item.description,
                                                ),
                                                permission_keys:
                                                  item.permission_keys as string[],
                                              });
                                            }}
                                          >
                                            Edit Role
                                          </button>
                                        )}
                                        {isRoot && (
                                          <button
                                            disabled={
                                              busy ||
                                              Number(item.user_count) > 0
                                            }
                                            title={
                                              Number(item.user_count) > 0
                                                ? 'Reassign associated accounts first'
                                                : 'Delete an unused custom role'
                                            }
                                            onClick={() => {
                                              if (
                                                window.confirm(
                                                  `Delete unused role ${String(item.name)}?`,
                                                )
                                              )
                                                void mutate(
                                                  () =>
                                                    api.deleteRole(
                                                      String(item.id),
                                                    ),
                                                  'Unused role deleted.',
                                                );
                                            }}
                                          >
                                            Delete Role
                                          </button>
                                        )}
                                      </>
                                    )}
                                    <details>
                                      <summary>Permissions</summary>
                                      {(item.permission_keys as string[]).join(
                                        ', ',
                                      ) || 'No permissions'}
                                    </details>
                                  </div>
                                )}
                                {section === 'alerts' && (
                                  <div className="ops-actions">
                                    {can('alerts:edit') &&
                                      item.status !== 'resolved' && (
                                        <>
                                          {item.status === 'open' && (
                                            <button
                                              disabled={busy}
                                              onClick={() =>
                                                void mutate(
                                                  () =>
                                                    api.transitionAlert(
                                                      String(item.id),
                                                      'acknowledged',
                                                    ),
                                                  'Alert acknowledged.',
                                                )
                                              }
                                            >
                                              Acknowledge
                                            </button>
                                          )}
                                          <button
                                            disabled={busy}
                                            onClick={() => {
                                              if (
                                                window.confirm(
                                                  'Resolve this alert and preserve its event history?',
                                                )
                                              )
                                                void mutate(
                                                  () =>
                                                    api.transitionAlert(
                                                      String(item.id),
                                                      'resolved',
                                                    ),
                                                  'Alert resolved.',
                                                );
                                            }}
                                          >
                                            Resolve
                                          </button>
                                        </>
                                      )}
                                    <button
                                      disabled={busy}
                                      onClick={() => {
                                        void api
                                          .alertHistory(String(item.id))
                                          .then((events) =>
                                            setHistory(
                                              events
                                                .map(
                                                  (entry) =>
                                                    `${formatIstTimestamp(entry.occurred_at)}: ${entry.event_type}`,
                                                )
                                                .join('\n') ||
                                                'No lifecycle events recorded.',
                                            ),
                                          )
                                          .catch((reason) =>
                                            setError(apiErrorMessage(reason)),
                                          );
                                      }}
                                    >
                                      View History
                                    </button>
                                  </div>
                                )}
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              ) : (
                <p>
                  No {labels[section].toLowerCase()} records match these
                  filters.
                </p>
              )}
              <nav
                className="directory-pagination"
                aria-label={`${labels[section]} pages`}
              >
                <span>
                  {data.total} matching records - Page {page} of{' '}
                  {Math.max(1, Math.ceil(data.total / data.page_size))}
                </span>
                <button
                  disabled={page === 1 || busy}
                  onClick={() => setPage((value) => value - 1)}
                >
                  Previous
                </button>
                <button
                  disabled={page * data.page_size >= data.total || busy}
                  onClick={() => setPage((value) => value + 1)}
                >
                  Next
                </button>
              </nav>
            </>
          )
        )}
        {history !== null && (
          <section aria-label="Alert history">
            <h2>Alert history</h2>
            <pre>{history}</pre>
            <button onClick={() => setHistory(null)}>Close history</button>
          </section>
        )}
      </section>
      <dialog
        ref={dialog}
        className="ops-dialog ops-dialog--wide"
        aria-label="Role editor"
        onCancel={(event) => {
          if (busy) event.preventDefault();
        }}
        onClose={() => {
          // A queued close event from a previous save must not dismiss a
          // newly opened editor after the refreshed list becomes interactive.
          if (!dialog.current?.open) setDraft(null);
        }}
      >
        {draft && (
          <form className="product-form" onSubmit={saveRole} noValidate>
            <h2>{draft.id ? 'Edit Role' : 'Create Role'}</h2>
            <label>
              Role name
              <input
                value={draft.name}
                maxLength={80}
                onChange={(event) =>
                  setDraft({ ...draft, name: event.target.value })
                }
              />
            </label>
            <label>
              Description
              <textarea
                aria-label="Description"
                value={draft.description}
                maxLength={500}
                onChange={(event) =>
                  setDraft({ ...draft, description: event.target.value })
                }
              />
            </label>
            <fieldset className="governance-permissions" disabled={busy}>
              <legend>Permissions</legend>
              {permissions.map((permission) => (
                <label className="ops-check" key={permission.key}>
                  <input
                    type="checkbox"
                    disabled={
                      !currentUser.is_super_admin &&
                      !currentUser.permissions.includes(permission.key)
                    }
                    checked={draft.permission_keys.includes(permission.key)}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        permission_keys: event.target.checked
                          ? [...draft.permission_keys, permission.key]
                          : draft.permission_keys.filter(
                              (key) => key !== permission.key,
                            ),
                      })
                    }
                  />
                  <span>
                    {permission.description}
                    <small>{permission.key}</small>
                  </span>
                </label>
              ))}
            </fieldset>
            {error && <p role="alert">{error}</p>}
            <div className="ops-actions">
              <button
                type="button"
                disabled={busy}
                onClick={() => setDraft(null)}
              >
                Cancel
              </button>
              <button
                className="ops-primary"
                disabled={busy || Boolean(permissionError)}
              >
                {busy ? 'Saving...' : 'Save Role'}
              </button>
            </div>
          </form>
        )}
      </dialog>
    </div>
  );
}
