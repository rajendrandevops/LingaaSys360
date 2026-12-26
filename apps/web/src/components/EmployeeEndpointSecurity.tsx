import { useCallback, useEffect, useState } from 'react';
import {
  api,
  apiErrorMessage,
  type AgentEnrollmentToken,
  type AgentUninstallAuthorization,
  type AgentUninstallAuthorizationMetadata,
  type ApiDevice,
  type EmployeeDetail,
  type EmployeeEnrollmentMetadata,
  type EmployeeEnrollmentToken,
} from '../lib/api/client';
import { formatIstTimestamp } from '../lib/date-time';

/** Employee 360 actions are bound to the selected, server-verified endpoint. */
export default function EmployeeEndpointSecurity({
  employee,
  deviceId,
  canRead,
  canViewAgentManagement,
  canConfigure,
  isRoot,
  onInspect,
}: {
  employee: EmployeeDetail;
  deviceId: string | null;
  canRead: boolean;
  canViewAgentManagement: boolean;
  canConfigure: boolean;
  isRoot: boolean;
  onInspect: (section: 'Overview' | 'Security') => void;
}) {
  const [device, setDevice] = useState<ApiDevice | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [enrollments, setEnrollments] = useState<EmployeeEnrollmentMetadata[]>(
    [],
  );
  const [uninstallGrants, setUninstallGrants] = useState<
    AgentUninstallAuthorizationMetadata[]
  >([]);
  const [employeeToken, setEmployeeToken] =
    useState<EmployeeEnrollmentToken | null>(null);
  const [replacementToken, setReplacementToken] =
    useState<AgentEnrollmentToken | null>(null);
  const [uninstallCode, setUninstallCode] =
    useState<AgentUninstallAuthorization | null>(null);

  useEffect(() => {
    if (!deviceId || !canRead) {
      setDevice(null);
      setError('');
      return;
    }
    let current = true;
    setDevice(null);
    setError('');
    void api
      .deviceById(deviceId)
      .then((record) => {
        if (!current) return;
        if (record.id !== deviceId || record.employee_id !== employee.id) {
          setError(
            'This endpoint is no longer assigned to the selected employee. Refresh the workspace.',
          );
        } else setDevice(record);
      })
      .catch((reason) => current && setError(apiErrorMessage(reason)));
    return () => {
      current = false;
    };
  }, [deviceId, employee.id, canRead, attempt]);

  const refreshSecurityMetadata = useCallback(async () => {
    if (!canRead) return;
    const requests: { label: string; promise: Promise<unknown> }[] = [];
    if (canViewAgentManagement)
      requests.push({
        label: 'Enrollment status',
        promise: api.employeeAgentEnrollments(employee.id).then(setEnrollments),
      });
    if (deviceId)
      requests.push({
        label: 'Endpoint removal authorization status',
        promise: api
          .agentUninstallAuthorizations(employee.id, deviceId)
          .then(setUninstallGrants),
      });
    else setUninstallGrants([]);
    const results = await Promise.allSettled(
      requests.map((request) => request.promise),
    );
    const failures = results.flatMap((result, index) =>
      result.status === 'rejected'
        ? [`${requests[index].label}: ${apiErrorMessage(result.reason)}`]
        : [],
    );
    if (failures.length) throw new Error(failures.join(' '));
  }, [canRead, canViewAgentManagement, employee.id, deviceId]);

  useEffect(() => {
    let current = true;
    setEnrollments([]);
    setUninstallGrants([]);
    setEmployeeToken(null);
    setReplacementToken(null);
    setUninstallCode(null);
    void refreshSecurityMetadata().catch((reason) => {
      if (current)
        setError(
          reason instanceof Error ? reason.message : apiErrorMessage(reason),
        );
    });
    return () => {
      current = false;
    };
  }, [refreshSecurityMetadata, attempt]);

  useEffect(() => {
    const expiring = [employeeToken, replacementToken, uninstallCode].filter(
      Boolean,
    ) as Array<{ expires_at: string }>;
    if (!expiring.length) return;
    const expiry = Math.min(
      ...expiring.map((item) => new Date(item.expires_at).getTime()),
    );
    const timer = window.setTimeout(
      () => {
        setEmployeeToken(null);
        setReplacementToken(null);
        setUninstallCode(null);
        setNotice(
          'A one-time credential expired and was cleared from this page.',
        );
      },
      Math.max(0, expiry - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [employeeToken, replacementToken, uninstallCode]);

  const verified =
    device?.id === deviceId && device?.employee_id === employee.id
      ? device
      : null;
  async function runAction(action: () => Promise<unknown>, success: string) {
    if (busy) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await action();
      setNotice(success);
      try {
        await refreshSecurityMetadata();
      } catch (reason) {
        setError(
          `The action succeeded, but status could not be refreshed. ${reason instanceof Error ? reason.message : apiErrorMessage(reason)}`,
        );
      }
    } catch (reason) {
      setError(apiErrorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  async function copySecret(secret: string, label: string) {
    try {
      await navigator.clipboard.writeText(secret);
      setNotice(
        `${label} copied. Store it only in the approved enrollment workflow.`,
      );
    } catch {
      setError(
        'Clipboard access failed. Select and copy the one-time value manually.',
      );
    }
  }

  return (
    <div className="employee-security-workspace">
      {!canRead ? (
        <p role="alert">
          Device-view permission is required to inspect endpoint security.
        </p>
      ) : error && !verified ? (
        <div role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="nav-action"
            onClick={() => setAttempt((value) => value + 1)}
          >
            Retry endpoint details
          </button>
        </div>
      ) : !deviceId ? (
        <p>
          No endpoint is assigned. An authorized administrator can issue an
          employee-bound enrollment credential below.
        </p>
      ) : !verified ? (
        <p role="status">Loading selected endpoint…</p>
      ) : (
        <>
          <section
            className="ops-panel"
            aria-label="Selected endpoint security"
          >
            <h3>Selected Endpoint</h3>
            <dl className="device-drawer-facts">
              {[
                ['Hostname', verified.hostname],
                ['Stable device ID', verified.id],
                ['Agent identity (device UID)', verified.device_uid],
                [
                  'Assigned employee',
                  `${verified.employee_name || employee.display_name || employee.employee_code} · ${verified.employee_code || employee.employee_code}`,
                ],
                [
                  'Department',
                  verified.department_name ||
                    employee.department_name ||
                    'Not reported',
                ],
                [
                  'Operating system',
                  [verified.operating_system, verified.os_version]
                    .filter(Boolean)
                    .join(' ') || 'Not reported',
                ],
                ['Agent version', verified.agent_version || 'Not reported'],
                [
                  'Enrollment status',
                  verified.enrollment_status.replaceAll('_', ' '),
                ],
                [
                  'Latest heartbeat',
                  verified.last_seen_at
                    ? formatIstTimestamp(
                        verified.last_seen_at,
                        'Timestamp unavailable',
                      )
                    : 'Never received',
                ],
                [
                  'Connectivity',
                  verified.connection_status.replaceAll('_', ' '),
                ],
                ['Reported service', verified.service_status || 'Unknown'],
              ].map(([label, value]) => (
                <div key={label}>
                  <dt>{label}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
            <p className="ops-hint">
              Connectivity and diagnostics reflect the latest received report,
              not a live health or security assessment.
            </p>
            <div className="ops-actions">
              <button
                type="button"
                className="nav-action"
                onClick={() => onInspect('Overview')}
              >
                View Agent Details
              </button>
              <button
                type="button"
                className="nav-action"
                onClick={() => onInspect('Security')}
              >
                View Enrollment Status
              </button>
            </div>
          </section>
        </>
      )}

      <section className="ops-panel" aria-label="Agent enrollment for employee">
        <h3>Enrollment Credential</h3>
        <p>Employee-bound enrollment. Recent MFA is required; shown once.</p>
        <details className="endpoint-action-help">
          <summary>Enrollment limits and replacement</summary>
          <p>
            {employee.display_name || employee.employee_code} ·{' '}
            {employee.employee_code} ·{' '}
            {employee.department_name || 'Department not reported'}
          </p>
          <p>
            Credentials expire after 20 minutes and permit only remaining device
            capacity (maximum five assigned endpoints). Issuing a new credential
            revokes the previous active credential for this employee and
            department.
          </p>
        </details>
        {canConfigure ? (
          <button
            type="button"
            className="ops-primary"
            disabled={busy}
            onClick={() => {
              if (
                !window.confirm(
                  `Generate a new enrollment credential for ${employee.display_name || employee.employee_code} in ${employee.department_name || 'the current department'}? Any active credential for this employee will be revoked.`,
                )
              )
                return;
              void runAction(
                async () =>
                  setEmployeeToken(
                    await api.createEmployeeAgentEnrollment(employee.id),
                  ),
                'Employee enrollment credential generated. Copy it now; it cannot be retrieved later.',
              );
            }}
          >
            {busy ? 'Working…' : 'Generate Employee Enrollment Credential'}
          </button>
        ) : (
          <p className="ops-hint">
            Agent configuration permission is required. Sensitive issuance also
            requires recent MFA.
          </p>
        )}
        {employeeToken && (
          <div className="ops-token" role="status">
            <h4>One-time employee enrollment credential</h4>
            <p>
              Expires {formatIstTimestamp(employeeToken.expires_at)} ·{' '}
              {employeeToken.remaining_uses} permitted use(s) for currently
              available device slots.
            </p>
            <textarea
              readOnly
              value={employeeToken.enrollment_token}
              rows={3}
              aria-label="One-time employee enrollment credential"
            />
            <div className="ops-actions">
              <button
                type="button"
                className="ops-primary"
                onClick={() =>
                  void copySecret(
                    employeeToken.enrollment_token,
                    'Enrollment credential',
                  )
                }
              >
                Copy credential
              </button>
              <button type="button" onClick={() => setEmployeeToken(null)}>
                Clear from page
              </button>
            </div>
          </div>
        )}
        {enrollments.length > 0 && (
          <div aria-label="Employee enrollment history">
            <h4>Enrollment credential status</h4>
            <ul className="ops-list">
              {enrollments.map((item) => (
                <li key={item.id}>
                  {item.status} · {item.used_count}/{item.max_uses} uses ·{' '}
                  {item.remaining_uses} remaining · expires{' '}
                  {formatIstTimestamp(item.expires_at)}
                  {item.status === 'active' && canConfigure && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() =>
                        void runAction(
                          () =>
                            api.revokeEmployeeAgentEnrollment(
                              employee.id,
                              item.id,
                            ),
                          'Enrollment credential revoked.',
                        )
                      }
                    >
                      Revoke
                    </button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {verified && (
        <section
          className="ops-panel"
          aria-label="Selected endpoint credential replacement"
        >
          <h3>Replace Endpoint Credential</h3>
          <p>
            This action rotates only the selected endpoint’s credential. It
            requires agent configuration permission and recent MFA. The
            replacement token is displayed once and must be used by this
            endpoint.
          </p>
          {canConfigure ? (
            <button
              type="button"
              className="nav-action"
              disabled={busy}
              onClick={() => {
                if (
                  !window.confirm(
                    `Issue a replacement credential bound to endpoint ${verified.hostname} (${verified.id})?`,
                  )
                )
                  return;
                void runAction(
                  async () =>
                    setReplacementToken(
                      await api.createAgentEnrollment(verified.id),
                    ),
                  'Endpoint-specific replacement credential generated.',
                );
              }}
            >
              Authorize Endpoint Credential Replacement
            </button>
          ) : (
            <p className="ops-hint">
              Agent configuration permission is required.
            </p>
          )}
          {replacementToken && (
            <div className="ops-token" role="status">
              <h4>One-time endpoint replacement token</h4>
              <p>
                Expires {formatIstTimestamp(replacementToken.expires_at)}. It is
                not recoverable after this page is cleared.
              </p>
              <textarea
                readOnly
                value={replacementToken.enrollment_token}
                rows={3}
                aria-label="One-time endpoint replacement token"
              />
              <button
                type="button"
                className="ops-primary"
                onClick={() =>
                  void copySecret(
                    replacementToken.enrollment_token,
                    'Replacement token',
                  )
                }
              >
                Copy token
              </button>
            </div>
          )}
        </section>
      )}

      {verified && (
        <section
          className="ops-panel"
          aria-label="Endpoint uninstall authorization"
        >
          <h3>Authorized Endpoint Removal</h3>
          <p>
            A Super Admin with recent MFA can issue a five-minute, single-use
            code bound to this endpoint's current credential.
          </p>
          <p role="note">
            <strong>Enforcement limitation:</strong> the current MSI/Apps &amp;
            Features uninstall path does not redeem this authorization. A local
            Windows administrator can also remove the service by other OS-level
            means. This workflow therefore does not provide tamper protection.
          </p>
          <details className="endpoint-action-help">
            <summary>Supported removal workflow</summary>
            <p>
              The Agent CLI requires the matching device credential and consumes
              the code online before removing its Windows Service and local
              identity. Authorization consumption does not prove removal
              completed.
            </p>
          </details>
          {isRoot ? (
            <button
              type="button"
              className="ops-primary"
              disabled={busy}
              onClick={() => {
                if (
                  !window.confirm(
                    `Issue a one-time removal authorization for ${verified.hostname} (${verified.id})? The matching endpoint will be able to remove its enrolled Agent.`,
                  )
                )
                  return;
                void runAction(
                  async () =>
                    setUninstallCode(
                      await api.createAgentUninstallAuthorization(
                        employee.id,
                        verified.id,
                      ),
                    ),
                  'Endpoint removal authorization issued. Copy it now; the code is shown once.',
                );
              }}
            >
              {busy ? 'Working…' : 'Issue Endpoint Removal Authorization'}
            </button>
          ) : (
            <p className="ops-hint">
              Only a Super Admin may authorize removal. Recent MFA is required.
            </p>
          )}
          {uninstallCode && (
            <div className="ops-token" role="status">
              <h4>One-time removal authorization</h4>
              <p>
                {uninstallCode.warning} Expires{' '}
                {formatIstTimestamp(uninstallCode.expires_at)}.
              </p>
              <textarea
                readOnly
                value={uninstallCode.authorization_code}
                rows={3}
                aria-label="One-time endpoint removal authorization"
              />
              <button
                type="button"
                className="ops-primary"
                onClick={() =>
                  void copySecret(
                    uninstallCode.authorization_code,
                    'Removal authorization',
                  )
                }
              >
                Copy authorization
              </button>
              <p>
                Enter this value only at the visible, elevated Agent uninstall
                prompt on the selected endpoint.
              </p>
            </div>
          )}
          {uninstallGrants.length > 0 && (
            <div>
              <h4>Removal authorization status</h4>
              <ul className="ops-list">
                {uninstallGrants.map((grant) => (
                  <li key={grant.id}>
                    {grant.status} · expires{' '}
                    {formatIstTimestamp(grant.expires_at)}
                    {grant.status === 'active' && isRoot && (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() =>
                          void runAction(
                            () =>
                              api.revokeAgentUninstallAuthorization(
                                employee.id,
                                verified.id,
                                grant.id,
                              ),
                            'Removal authorization revoked.',
                          )
                        }
                      >
                        Revoke
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
      {error && (
        <div className="endpoint-security-error" role="alert">
          <p>{error}</p>
          <button
            type="button"
            className="nav-action"
            disabled={busy}
            onClick={() => setAttempt((value) => value + 1)}
          >
            Retry endpoint security status
          </button>
        </div>
      )}
      {notice && <p role="status">{notice}</p>}
    </div>
  );
}
