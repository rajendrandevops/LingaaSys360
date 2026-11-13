import { useEffect, useState } from 'react';
import { api, apiErrorMessage, type DeviceDirectory } from '../lib/api/client';
import { formatIstTimestamp } from '../lib/date-time';
import { employeeDetailHash } from '../lib/routes';

/** Read-only inventory/version visibility; endpoint security actions live in Employee 360. */
export default function AgentInventory({
  canRead,
  employeeId,
}: {
  canRead: boolean;
  employeeId: string | null;
}) {
  const [inventory, setInventory] = useState<DeviceDirectory | null>(null);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!canRead) return;
    let current = true;
    setLoading(true);
    setError('');
    const timer = window.setTimeout(() => {
      api
        .deviceDirectory({
          q: query,
          employeeId: employeeId ?? undefined,
          page,
        })
        .then((result) => {
          if (!current) return;
          if (!result.items.length && result.total && page > 1) {
            setPage(Math.max(1, Math.ceil(result.total / result.page_size)));
          } else setInventory(result);
        })
        .catch((reason) => current && setError(apiErrorMessage(reason)))
        .finally(() => current && setLoading(false));
    }, 180);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [canRead, employeeId, query, page, revision]);

  if (!canRead)
    return (
      <p>
        Device-view permission is required to inspect enrolled agent status.
      </p>
    );
  const versions = new Map<string, number>();
  inventory?.items.forEach((item) => {
    const version = item.agent_version || 'Not reported';
    versions.set(version, (versions.get(version) ?? 0) + 1);
  });
  return (
    <section
      className="ops-panel"
      aria-label="Agent inventory and version status"
    >
      <div className="agent-lifecycle-context">
        <div>
          <h2>Agent Inventory &amp; Reported Versions</h2>
          <p className="ops-hint">
            Inventory, reported version and lifecycle visibility. This is not an
            update-compliance assessment.
          </p>
        </div>
        <button
          className="nav-action"
          type="button"
          disabled={loading}
          onClick={() => setRevision((value) => value + 1)}
        >
          Refresh inventory
        </button>
      </div>
      <div className="ops-filters">
        <label>
          Search endpoints
          <input
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setPage(1);
            }}
          />
        </label>
      </div>
      {loading && <p role="status">Loading agent inventory…</p>}
      {error && <p role="alert">{error}</p>}
      {!loading && !error && inventory && (
        <>
          <p>
            {inventory.total} endpoints in scope. Version sample:{' '}
            {inventory.items.length} of {inventory.total}.
          </p>
          {inventory.items.length ? (
            <dl className="settings-status-list agent-version-sample">
              {Array.from(versions, ([version, count]) => (
                <div key={version}>
                  <dt>{version}</dt>
                  <dd>{count} in current page</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p>No enrolled endpoints match this scope or search.</p>
          )}
          <div
            className="ops-table agent-inventory-table"
            role="region"
            aria-label="Agent inventory table"
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  <th>Endpoint</th>
                  <th>Enrollment / connectivity</th>
                  <th>Version / heartbeat</th>
                  <th>Reported health / service / inventory</th>
                  <th>Workspace</th>
                </tr>
              </thead>
              <tbody>
                {inventory.items.map((item) => (
                  <tr key={item.id}>
                    <th>
                      {item.hostname}
                      <small>{item.device_uid}</small>
                    </th>
                    <td>
                      {item.enrollment_status}
                      <small>
                        {item.connection_status.replaceAll('_', ' ')}
                      </small>
                    </td>
                    <td>
                      {item.agent_version || 'Not reported'}
                      <small>
                        {item.last_seen_at
                          ? formatIstTimestamp(item.last_seen_at)
                          : 'Never received'}
                      </small>
                    </td>
                    <td>
                      {item.agent_health ?? 'unknown'} /{' '}
                      {item.service_status ?? 'unknown'} /{' '}
                      {item.inventory_status ?? 'unknown'}
                    </td>
                    <td>
                      {item.employee_id ? (
                        <a
                          href={employeeDetailHash(
                            item.employee_id,
                            'agent',
                            item.department_id,
                            item.id,
                          )}
                        >
                          Employee 360 security
                        </a>
                      ) : (
                        <a
                          href={`#/devices?device=${encodeURIComponent(item.id)}`}
                        >
                          Unassigned device inventory
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav className="directory-pagination" aria-label="Agent pages">
            <span>
              {inventory.total} matching endpoints · Page {page} of{' '}
              {Math.max(1, Math.ceil(inventory.total / inventory.page_size))}
            </span>
            <button
              type="button"
              disabled={page === 1}
              onClick={() => setPage((value) => value - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              disabled={page * inventory.page_size >= inventory.total}
              onClick={() => setPage((value) => value + 1)}
            >
              Next
            </button>
          </nav>
        </>
      )}
      <p className="ops-hint">
        Status is based on the latest received heartbeat and is not a live
        service query. Remote service control and automatic updates are
        unavailable.
      </p>
    </section>
  );
}
