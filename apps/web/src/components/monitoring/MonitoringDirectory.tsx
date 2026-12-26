import { useEffect, useMemo, useRef, useState } from 'react';
import type { AdminUser } from '../../lib/api/client';
import type {
  Aggregate,
  Analytics,
  Attendance,
  MonitoringClient,
  MonitoringModule,
  MonitoringPageId,
  MonitoringQuery,
  MonitoringResult,
  Observation,
  StoredScreenshot,
} from '../../lib/api/monitoring';
import {
  duration,
  initialMonitoringRange,
  monitoringError,
  timestamp,
  uuidPattern,
} from '../../lib/monitoring';
import { Dialog, Pager, ScopeFilters, useFocusError } from './shared';
import AttendanceEditor from './AttendanceEditor';
import AttendanceHistory from './AttendanceHistory';
import MediaViewer from './MediaViewer';

type Row = Attendance | Observation | StoredScreenshot | Aggregate;
function observationSource(source: Observation['source']) {
  return source === 'device_agent'
    ? 'Device submission — native collector unqualified'
    : 'Operator import';
}
function hashContext() {
  const query = new URLSearchParams(window.location.hash.split('?')[1] ?? '');
  return {
    employee_id: query.get('employee') ?? '',
    device_id: query.get('device') ?? '',
    department_id: query.get('department') ?? '',
  };
}
export default function MonitoringDirectory({
  page,
  module,
  client,
  currentUser,
}: {
  page: MonitoringPageId;
  module: MonitoringModule;
  client: MonitoringClient;
  currentUser: AdminUser;
}) {
  const [view, setView] = useState<'summary' | 'records'>(
    module === 'usage' ? 'summary' : 'records',
  );
  const analyticsView =
    module === 'productivity' || (module === 'usage' && view === 'summary');
  const [filters, setFilters] = useState<MonitoringQuery>(() => ({
    ...initialMonitoringRange(),
    ...hashContext(),
  }));
  const [number, setNumber] = useState(1);
  const [revision, setRevision] = useState(0);
  const [data, setData] = useState<MonitoringResult<Row> | Analytics | null>(
    null,
  );
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [sort, setSort] = useState('server');
  const [editor, setEditor] = useState<Attendance | 'new' | null>(null);
  const [history, setHistory] = useState<Attendance | null>(null);
  const [detail, setDetail] = useState<Observation | null>(null);
  const [image, setImage] = useState<StoredScreenshot | null>(null);
  const [deleting, setDeleting] = useState<StoredScreenshot | null>(null);
  const [confirmExport, setConfirmExport] = useState(false);
  const lock = useRef(false);
  const mounted = useRef(true);
  const errorRef = useFocusError(error);
  const can = (key: string) =>
    currentUser.is_super_admin || currentUser.permissions.includes(key);
  const permissionModule =
    module === 'usage' ? 'apps_urls' : module === 'usb' ? 'usb_events' : module;
  const canExport =
    ['attendance', 'activity', 'usage', 'usb'].includes(module) &&
    can(`${permissionModule}:export`) &&
    (module !== 'usb' || currentUser.is_super_admin);
  const query = useMemo(
    () => ({ ...filters, page: String(number), page_size: '20' }),
    [filters, number],
  );
  const badContext = Object.values(hashContext()).some(
    (v) => v && !uuidPattern.test(v),
  );
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setData(null);
    setError('');
    const timer = window.setTimeout(() => {
      if (badContext) {
        setError(
          'The bookmarked employee, device or department identity is invalid. No data request was made.',
        );
        setLoading(false);
        return;
      }
      const operation = analyticsView
        ? client.analytics(
            module as 'usage' | 'productivity',
            query,
            controller.signal,
          )
        : client.directory<Row>(module, query, controller.signal);
      operation
        .then((value) => {
          if (!active) return;
          const lastPage = Math.max(
            1,
            Math.ceil(value.total / value.page_size),
          );
          if (number > lastPage) setNumber(lastPage);
          else setData(value);
        })
        .catch((reason) => {
          if (active) setError(monitoringError(reason));
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    }, 120);
    return () => {
      active = false;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [client, module, analyticsView, query, number, revision, badContext]);
  async function mutate(operation: () => Promise<unknown>, success: string) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      await operation();
      if (!mounted.current) return;
      setDeleting(null);
      setRevision((v) => v + 1);
      setNotice(success);
    } catch (reason) {
      if (mounted.current) setError(monitoringError(reason));
    } finally {
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  async function exportCsv() {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError('');
    let url = '';
    try {
      const blob = await client.export(module, query);
      if (!mounted.current) return;
      url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `lingaasys-${module}-${filters.date_from}-${filters.date_to}.csv`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      setConfirmExport(false);
      setNotice('Authorized filtered CSV prepared.');
    } catch (reason) {
      if (mounted.current) setError(monitoringError(reason));
    } finally {
      if (url) {
        const release = url;
        window.setTimeout(() => URL.revokeObjectURL(release), 1000);
      }
      lock.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  const analytics = analyticsView ? (data as Analytics | null) : null;
  const rows = useMemo(() => {
    const items = [...(data?.items ?? [])];
    if (!analyticsView || sort === 'server') return items;
    return (items as Aggregate[]).sort((a, b) =>
      sort === 'duration'
        ? b.observed_seconds - a.observed_seconds ||
          a.identity.localeCompare(b.identity)
        : a.identity.localeCompare(b.identity),
    );
  }, [data, sort, analyticsView]);
  return (
    <section className="ops-panel" aria-label={`${page} workspace`}>
      {module === 'usage' && (
        <nav className="ops-tabs" aria-label="Usage views">
          {(['summary', 'records'] as const).map((v) => (
            <button
              key={v}
              aria-pressed={view === v}
              onClick={() => {
                setView(v);
                setNumber(1);
              }}
            >
              {v === 'summary' ? 'Usage aggregates' : 'Observation records'}
            </button>
          ))}
        </nav>
      )}
      <ScopeFilters
        key={String(analyticsView)}
        module={module}
        analytics={analyticsView}
        initial={filters}
        currentUser={currentUser}
        busy={loading || busy}
        onApply={(value) => {
          setNotice('');
          setFilters(value);
          setNumber(1);
        }}
      />
      <div className="ops-actions monitoring-toolbar">
        <button
          disabled={loading || busy}
          onClick={() => setRevision((v) => v + 1)}
        >
          Refresh records
        </button>
        {canExport && (
          <button
            disabled={loading || busy || !data || !data.total || analyticsView}
            onClick={() => setConfirmExport(true)}
          >
            Export CSV
          </button>
        )}
        {module === 'attendance' && can('attendance:edit') && (
          <button
            className="ops-primary"
            disabled={busy || badContext}
            onClick={() => setEditor('new')}
          >
            Add manual attendance
          </button>
        )}
      </div>
      {error && !deleting && !confirmExport && (
        <p ref={errorRef} tabIndex={-1} className="ops-error" role="alert">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {loading ? (
        <p role="status" aria-busy="true">
          Loading authorized records…
        </p>
      ) : (
        data && (
          <>
            <p className="ops-hint">
              As of {timestamp(data.as_of)} · {data.time_zone}. Date range:{' '}
              {data.applied_range.date_from} to {data.applied_range.date_to}.
              Only your authorized scope is included.
            </p>
            {analytics && (
              <>
                <div className="ops-metrics">
                  <div>
                    <span>Matched observations</span>
                    <strong>{analytics.matched_observations}</strong>
                  </div>
                  <div>
                    <span>Observed time (union per employee)</span>
                    <strong>{duration(analytics.observed_seconds)}</strong>
                  </div>
                  <div>
                    <span>Overlap removed</span>
                    <strong>{duration(analytics.overlap_seconds)}</strong>
                  </div>
                  <div>
                    <span>Coverage / employee score</span>
                    <strong>Unavailable</strong>
                    <small>No verified work denominator</small>
                  </div>
                </div>
                <figure className="monitoring-chart">
                  <figcaption>
                    Recorded usage classification · observed time only
                  </figcaption>
                  {(['productive', 'neutral', 'unproductive'] as const).map(
                    (key) => (
                      <div key={key}>
                        <span>
                          {key}:{' '}
                          {duration(analytics.classification_seconds[key])}
                        </span>
                        <meter
                          min={0}
                          max={Math.max(1, analytics.observed_seconds)}
                          value={analytics.classification_seconds[key]}
                          aria-label={`${key} recorded seconds`}
                        />
                      </div>
                    ),
                  )}
                </figure>
                <p>
                  These are recorded operator classifications, not employee
                  performance scores. Per-identity times may overlap and must
                  not be summed into a work-time total. Applications and domains
                  are distinct normalized identities; no browsing paths or page
                  contents are provided.
                </p>
                <label className="monitoring-sort">
                  Sort current page
                  <select
                    aria-label="Sort current page"
                    value={sort}
                    onChange={(e) => setSort(e.target.value)}
                  >
                    <option value="server">Server identity order</option>
                    <option value="name">Identity A–Z (this page)</option>
                    <option value="duration">Observed time (this page)</option>
                  </select>
                </label>
              </>
            )}
            {data.limitations.length > 0 && (
              <details className="monitoring-limitations">
                <summary>Data limitations</summary>
                <ul>
                  {data.limitations.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </details>
            )}
            {!rows.length ? (
              <div className="ops-empty ops-empty--flat">
                <h2>
                  No recorded{' '}
                  {module === 'attendance' ? 'attendance' : 'observations'} in
                  this range
                </h2>
                <p>
                  {module === 'attendance'
                    ? 'No manual records match the selected filters.'
                    : 'No validated stored observations match these filters. Missing observations do not establish inactivity, application use or employee performance.'}
                </p>
              </div>
            ) : analyticsView ? (
              <div
                className="ops-table monitoring-table monitoring-analytics-table"
                role="region"
                aria-label="Observation aggregates, scroll horizontally for more columns"
                tabIndex={0}
              >
                <table>
                  <caption>
                    Application and domain aggregates — current page
                  </caption>
                  <thead>
                    <tr>
                      <th>Type</th>
                      <th>Normalized identity</th>
                      <th>Observed time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(rows as Aggregate[]).map((r) => (
                      <tr key={`${r.kind}:${r.identity}`}>
                        <td>
                          {r.kind === 'domain' ? 'Domain' : 'Application'}
                        </td>
                        <th scope="row">{r.identity}</th>
                        <td>{duration(r.observed_seconds)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : module === 'attendance' ? (
              <div className="ops-table monitoring-table">
                <table>
                  <caption>Manual attendance records</caption>
                  <thead>
                    <tr>
                      <th>Employee / department</th>
                      <th>Work date / zone</th>
                      <th>Status / source</th>
                      <th>Recorded clock times (UTC)</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(rows as Attendance[]).map((r) => (
                      <tr key={r.id}>
                        <th scope="row">
                          <span className="monitoring-id">{r.employee_id}</span>
                          <small className="monitoring-id">
                            Department {r.department_id}
                          </small>
                        </th>
                        <td>
                          {r.work_date}
                          <small>{r.time_zone}</small>
                        </td>
                        <td>
                          {r.status}
                          <small>Manual · revision {r.revision}</small>
                        </td>
                        <td>
                          {timestamp(r.clock_in_at)}
                          <small>{timestamp(r.clock_out_at)}</small>
                        </td>
                        <td>
                          <div className="monitoring-row-actions">
                            <button onClick={() => setHistory(r)}>
                              History
                            </button>
                            {can('attendance:edit') && (
                              <button
                                disabled={busy}
                                onClick={() => setEditor(r)}
                              >
                                Correct
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : module === 'screenshots' ? (
              <ul className="monitoring-gallery">
                {(rows as StoredScreenshot[]).map((r) => (
                  <li key={r.id}>
                    <div
                      className="monitoring-media-placeholder"
                      aria-hidden="true"
                    >
                      Stored image
                    </div>
                    <h3>{timestamp(r.captured_at)}</h3>
                    <p className="monitoring-id">Employee {r.employee_id}</p>
                    <p className="monitoring-id">Device {r.device_id}</p>
                    <p className="monitoring-id">
                      Department {r.department_id}
                    </p>
                    <p>
                      {r.width} × {r.height} · {r.byte_size} bytes ·{' '}
                      {r.availability}
                    </p>
                    <p>Read expiry: {timestamp(r.expires_at)}</p>
                    <div className="monitoring-row-actions">
                      <button
                        disabled={r.availability !== 'available'}
                        onClick={() => setImage(r)}
                      >
                        View stored image
                      </button>
                      {can('screenshots:delete') && (
                        <button
                          className="ops-danger"
                          disabled={busy || r.availability !== 'available'}
                          onClick={() => setDeleting(r)}
                        >
                          Delete stored image
                        </button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            ) : module === 'activity' ? (
              <ol
                className="monitoring-timeline"
                aria-label="Activity timeline"
              >
                {(rows as Observation[]).map((r) => (
                  <li key={r.id}>
                    <h3>
                      {r.state} · {duration(r.duration_seconds)}
                    </h3>
                    <p>
                      {timestamp(r.occurred_at)} → {timestamp(r.ended_at)}
                    </p>
                    <p className="monitoring-id">
                      Employee {r.employee_id} · Device {r.device_id}
                    </p>
                    <p>
                      Source: {observationSource(r.source)} · event-time
                      assignment
                    </p>
                    <button onClick={() => setDetail(r)}>Event details</button>
                  </li>
                ))}
              </ol>
            ) : (
              <div className="ops-table monitoring-table">
                <table>
                  <caption>
                    {module === 'usb'
                      ? 'Restricted USB events'
                      : 'Application and domain observations'}
                  </caption>
                  <thead>
                    <tr>
                      <th>Occurred (UTC)</th>
                      <th>Employee / device</th>
                      <th>
                        {module === 'usb'
                          ? 'Event / identifier'
                          : 'Type / identity'}
                      </th>
                      <th>
                        {module === 'usb'
                          ? 'Source'
                          : 'Duration / recorded classification'}
                      </th>
                      <th>Details</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(rows as Observation[]).map((r) => (
                      <tr key={r.id}>
                        <td>{timestamp(r.occurred_at)}</td>
                        <td>
                          <span className="monitoring-id">{r.employee_id}</span>
                          <small className="monitoring-id">{r.device_id}</small>
                        </td>
                        <td>
                          {module === 'usb' ? r.state : r.identity}
                          <small>
                            {module === 'usb'
                              ? r.serial_display
                                ? '[redacted]'
                                : 'No identifier recorded'
                              : r.kind}
                          </small>
                        </td>
                        <td>
                          {module === 'usb' ? (
                            'Operator import'
                          ) : (
                            <>
                              {duration(r.duration_seconds)}
                              <small>{r.classification}</small>
                            </>
                          )}
                        </td>
                        <td>
                          <button onClick={() => setDetail(r)}>
                            Event details
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager
              page={data.page}
              total={data.total}
              size={data.page_size}
              setPage={setNumber}
              busy={loading || busy}
              label={page}
            />
          </>
        )
      )}
      {editor && (
        <AttendanceEditor
          row={editor === 'new' ? null : editor}
          client={client}
          currentUser={currentUser}
          onClose={() => setEditor(null)}
          onSaved={() => {
            setEditor(null);
            setNotice(
              'Manual attendance saved. Lists refreshed; adjust filters if needed.',
            );
            setRevision((v) => v + 1);
          }}
        />
      )}
      {history && (
        <AttendanceHistory
          row={history}
          client={client}
          onClose={() => setHistory(null)}
        />
      )}
      {detail && (
        <Dialog title="Observation details" onClose={() => setDetail(null)}>
          <dl className="monitoring-details">
            <dt>Event ID</dt>
            <dd>{detail.event_id}</dd>
            <dt>Employee</dt>
            <dd>{detail.employee_id}</dd>
            <dt>Department at event time</dt>
            <dd>{detail.department_id}</dd>
            <dt>Device</dt>
            <dd>{detail.device_id}</dd>
            <dt>Occurred</dt>
            <dd>{timestamp(detail.occurred_at)}</dd>
            <dt>Ended</dt>
            <dd>{timestamp(detail.ended_at)}</dd>
            <dt>Source</dt>
            <dd>
              {observationSource(detail.source)} — not verified endpoint
              telemetry
            </dd>
            <dt>Read expiry</dt>
            <dd>{timestamp(detail.expires_at)}</dd>
            {detail.kind === 'usb' ? (
              <>
                <dt>Identifier</dt>
                <dd>{detail.serial_display ? '[redacted]' : 'Not recorded'}</dd>
              </>
            ) : (
              detail.kind !== 'activity' && (
                <>
                  <dt>Recorded classification</dt>
                  <dd>
                    {detail.classification} · {detail.rule_source} ·{' '}
                    {detail.classification_version}
                  </dd>
                </>
              )
            )}
          </dl>
        </Dialog>
      )}
      {image && (
        <MediaViewer
          row={image}
          client={client}
          onClose={() => setImage(null)}
        />
      )}
      {deleting && (
        <Dialog
          title="Delete stored screenshot"
          onClose={() => setDeleting(null)}
          busy={busy}
        >
          <p>
            Delete the stored image captured {timestamp(deleting.captured_at)}?
            Encrypted content is cleared; the audit trail and deletion metadata
            remain. This does not erase backups or database WAL.
          </p>
          <div className="ops-actions">
            <button disabled={busy} onClick={() => setDeleting(null)}>
              Cancel
            </button>
            <button
              disabled={busy}
              className="ops-danger"
              onClick={() =>
                void mutate(
                  () => client.deleteImage(deleting.id),
                  'Stored image deleted; audit history preserved.',
                )
              }
            >
              Confirm deletion
            </button>
          </div>
          {error && (
            <p role="alert" className="ops-error">
              {error}
            </p>
          )}
        </Dialog>
      )}
      {confirmExport && (
        <Dialog
          title="Export monitoring records"
          onClose={() => setConfirmExport(false)}
          busy={busy}
        >
          <p>
            Export all authorized records matching the applied filters from{' '}
            {filters.date_from} to {filters.date_to}? This requires fresh MFA
            and is audited. Maximum 10,000 records; larger exports fail
            explicitly.
          </p>
          <div className="ops-actions">
            <button disabled={busy} onClick={() => setConfirmExport(false)}>
              Cancel
            </button>
            <button
              className="ops-primary"
              disabled={busy}
              onClick={() => void exportCsv()}
            >
              Confirm CSV export
            </button>
          </div>
          {error && (
            <p role="alert" className="ops-error">
              {error}
            </p>
          )}
        </Dialog>
      )}
    </section>
  );
}
