import SearchInput from './SearchInput';
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type Ref,
} from 'react';
import {
  api,
  apiErrorMessage,
  type AgentArtifact,
  type AgentEnrollmentToken,
  type AdminRole,
  type AuditRecord,
  type AdminUser,
  type UserActivity,
} from '../lib/api/client';
import { pages, type PageId } from '../navigation';
import Skeleton from './Skeleton';
import { useToast } from './Toast';
import './operations.css';

type DialogState =
  | { kind: 'create' }
  | { kind: 'edit'; user: AdminUser }
  | { kind: 'reset'; user: AdminUser }
  | { kind: 'delete'; user: AdminUser }
  | { kind: 'reset2fa'; user: AdminUser }
  | { kind: 'disable2fa'; user: AdminUser }
  | { kind: 'forcepassword'; user: AdminUser }
  | { kind: 'activity'; user: AdminUser }
  | null;

export default function AdministrationPage({
  page,
  currentUser,
  headingRef,
}: {
  page: PageId;
  currentUser: AdminUser | null;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [audit, setAudit] = useState<AuditRecord[]>([]);
  const [activity, setActivity] = useState<UserActivity | null>(null);
  const [artifacts, setArtifacts] = useState<AgentArtifact[]>([]);
  const [enrollment, setEnrollment] = useState<AgentEnrollmentToken | null>(
    null,
  );
  const [enrollmentBusy, setEnrollmentBusy] = useState(false);
  const [dialog, setDialog] = useState<DialogState>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [auditAction, setAuditAction] = useState('all');
  const [auditUser, setAuditUser] = useState('all');
  const [auditResult, setAuditResult] = useState('all');
  const [error, setError] = useState('');
  const [draft, setDraft] = useState({
    username: '',
    display_name: '',
    email: '',
    temporary_password: '',
    confirm_password: '',
    role_id: '',
    two_factor_required: true,
  });
  const [password, setPassword] = useState({
    current: '',
    next: '',
    confirm: '',
  });
  const dialogRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const detail = pages[page];
  const can = (permission: string) =>
    Boolean(
      currentUser?.is_super_admin ||
      currentUser?.permissions.includes(permission),
    );

  useEffect(() => {
    let current = true;
    setLoading(true);
    const loader =
      page === 'user-management' ||
      page === 'roles-permissions' ||
      page === 'audit-logs'
        ? Promise.all([
            can('users:view') ? api.adminUsers() : Promise.resolve([]),
            can('roles:view') ? api.adminRoles() : Promise.resolve([]),
            page === 'audit-logs' ? api.auditLogs() : Promise.resolve([]),
          ]).then(([userItems, roleItems, auditItems]) => {
            if (current) {
              setUsers(userItems);
              setRoles(roleItems);
              if (page === 'audit-logs') setAudit(auditItems);
            }
          })
        : page === 'agent-management'
          ? api.agentArtifacts().then((items) => current && setArtifacts(items))
          : Promise.resolve();
    loader
      .catch(
        (requestError) => current && setError(apiErrorMessage(requestError)),
      )
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [page]);

  useEffect(() => {
    if (dialog && !dialogRef.current?.open) dialogRef.current?.showModal();
    if (!dialog && dialogRef.current?.open) dialogRef.current.close();
  }, [dialog]);

  const visibleUsers = useMemo(
    () =>
      users.filter(
        (user) =>
          !user.is_super_admin &&
          [user.display_name, user.username, user.email, ...user.roles]
            .join(' ')
            .toLowerCase()
            .includes(query.toLowerCase()),
      ),
    [query, users],
  );

  const auditActions = useMemo(
    () => [
      'all',
      ...Array.from(new Set(audit.map((item) => item.action))).sort(),
    ],
    [audit],
  );
  const auditUsers = useMemo(
    () =>
      new Map(
        users.map((user) => [
          user.id,
          `${user.display_name} (${user.username})`,
        ]),
      ),
    [users],
  );
  const auditOutcome = (action: string) =>
    /failed|invalid|rejected|denied/i.test(action)
      ? 'failure'
      : /timeout|logout|revoked/i.test(action)
        ? 'ended'
        : 'success';
  const filteredAudit = useMemo(
    () =>
      audit.filter((event) => {
        const actor = event.actor_user_id ?? 'system';
        return (
          (auditAction === 'all' || event.action === auditAction) &&
          (auditUser === 'all' || actor === auditUser) &&
          (auditResult === 'all' || auditOutcome(event.action) === auditResult)
        );
      }),
    [audit, auditAction, auditResult, auditUser],
  );

  function openCreate() {
    setDraft({
      username: '',
      display_name: '',
      email: '',
      temporary_password: '',
      confirm_password: '',
      role_id: roles.find((role) => role.name !== 'Super Admin')?.id ?? '',
      two_factor_required: true,
    });
    setError('');
    setDialog({ kind: 'create' });
  }

  async function createEnrollmentToken() {
    setEnrollmentBusy(true);
    setError('');
    try {
      const token = await api.createAgentEnrollment();
      setEnrollment(token);
      notify('Enrollment token generated. Copy it now; it is shown once.');
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setEnrollmentBusy(false);
    }
  }

  async function copyEnrollmentToken() {
    if (!enrollment?.enrollment_token) return;
    try {
      await navigator.clipboard.writeText(enrollment.enrollment_token);
      notify('Enrollment token copied.');
    } catch {
      notify('Copy failed. Select and copy the token manually.', 'error');
    }
  }

  async function downloadArtifact(artifact: AgentArtifact) {
    try {
      const downloaded = await api.downloadAgentArtifact(artifact.id);
      const url = URL.createObjectURL(downloaded.blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = downloaded.filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      notify('Windows Agent download started.');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }

  function openEdit(user: AdminUser) {
    const role = roles.find((item) => user.roles.includes(item.name));
    setDraft({
      username: user.username,
      display_name: user.display_name,
      email: user.email ?? '',
      temporary_password: '',
      confirm_password: '',
      role_id: role?.id ?? '',
      two_factor_required: user.two_factor_required,
    });
    setError('');
    setDialog({ kind: 'edit', user });
  }

  async function saveUser(event: FormEvent) {
    event.preventDefault();
    if (!dialog || !['create', 'edit'].includes(dialog.kind)) return;
    const username = draft.username.trim();
    const email = draft.email.trim();
    if (
      draft.display_name.trim().length < 2 ||
      (dialog.kind === 'create' && !draft.role_id) ||
      (can('users:administer') && can('roles:view') && !draft.role_id)
    ) {
      setError('Enter a display name and choose a role when required.');
      return;
    }
    if (dialog.kind === 'create') {
      if (!/^[A-Za-z0-9._-]{3,80}$/.test(username)) {
        setError(
          'Username must be 3 to 80 characters and may use letters, numbers, dots, underscores, or hyphens.',
        );
        return;
      }
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        setError('Enter a valid email address.');
        return;
      }
      if (draft.temporary_password.length < 14) {
        setError('Temporary password must be at least 14 characters.');
        return;
      }
      if (draft.temporary_password !== draft.confirm_password) {
        setError('The temporary passwords do not match.');
        return;
      }
    }
    try {
      const saved =
        dialog.kind === 'create'
          ? await api.createAdminUser({
              username,
              display_name: draft.display_name.trim(),
              email,
              temporary_password: draft.temporary_password,
              role_ids: [draft.role_id],
              two_factor_required: draft.two_factor_required,
            })
          : await api.updateAdminUser(dialog.user.id, {
              display_name: draft.display_name.trim(),
              email: draft.email.trim(),
              ...(can('users:administer') && can('roles:view')
                ? {
                    role_ids: [draft.role_id],
                    two_factor_required: draft.two_factor_required,
                  }
                : {}),
            });
      setUsers((items) =>
        items.some((item) => item.id === saved.id)
          ? items.map((item) => (item.id === saved.id ? saved : item))
          : [...items, saved],
      );
      setDialog(null);
      notify(
        dialog.kind === 'create'
          ? 'Administrative user created.'
          : 'Administrative user updated.',
      );
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }

  async function toggleUser(user: AdminUser) {
    const disabling = user.account_status !== 'disabled';
    if (
      disabling &&
      !window.confirm(
        `Disable ${user.display_name}? Their active sessions will be revoked.`,
      )
    )
      return;
    try {
      const saved = await api.updateAdminUser(user.id, {
        is_active: !disabling,
      });
      setUsers((items) =>
        items.map((item) => (item.id === saved.id ? saved : item)),
      );
      notify(
        disabling ? 'User disabled and sessions revoked.' : 'User enabled.',
      );
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }

  async function resetPassword(event: FormEvent) {
    event.preventDefault();
    if (!dialog || dialog.kind !== 'reset') return;
    if (draft.temporary_password !== draft.confirm_password) {
      setError('The temporary passwords do not match.');
      return;
    }
    try {
      await api.resetAdminPassword(dialog.user.id, {
        temporary_password: draft.temporary_password,
        confirm_password: draft.confirm_password,
        force_change: true,
      });
      setUsers(await api.adminUsers());
      setDialog(null);
      notify(
        'Temporary password set. The user must change it at next sign-in.',
      );
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }

  async function openActivity(user: AdminUser) {
    setError('');
    setActivity(null);
    setDialog({ kind: 'activity', user });
    try {
      setActivity(await api.adminUserActivity(user.id));
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }

  async function confirmAction() {
    if (
      !dialog ||
      (dialog.kind !== 'delete' &&
        dialog.kind !== 'reset2fa' &&
        dialog.kind !== 'disable2fa' &&
        dialog.kind !== 'forcepassword')
    )
      return;
    try {
      if (dialog.kind === 'delete') {
        await api.deleteAdminUser(dialog.user.id);
        setUsers((items) => items.filter((item) => item.id !== dialog.user.id));
        notify('Administrative user deleted.');
      } else if (dialog.kind === 'reset2fa') {
        await api.resetAdminTotp(dialog.user.id);
        setUsers(await api.adminUsers());
        notify('Two-factor enrollment reset. Re-enrollment is required.');
      } else if (dialog.kind === 'disable2fa') {
        await api.disableAdminTotp(dialog.user.id);
        const saved = await api.adminUsers();
        setUsers(saved);
        notify('Two-factor authentication disabled and sessions revoked.');
      } else {
        await api.forceAdminPasswordChange(dialog.user.id);
        const saved = await api.adminUsers();
        setUsers(saved);
        notify('Password change required at next sign-in. Sessions revoked.');
      }
      setDialog(null);
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }

  async function passwordChange(event: FormEvent) {
    event.preventDefault();
    if (
      !password.current ||
      password.next.length < 14 ||
      password.next !== password.confirm
    ) {
      setError(
        'Enter the current password and matching new passwords of at least 14 characters.',
      );
      return;
    }
    try {
      await api.changePassword({
        current_password: password.current,
        new_password: password.next,
        confirm_password: password.confirm,
      });
      notify('Password changed. Sign in again.');
      window.location.hash = '#/login';
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }

  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">
            ADMINISTRATION / {detail.label.toUpperCase()}
          </p>
          <h1 ref={headingRef} tabIndex={-1}>
            {detail.label}
          </h1>
          <p className="page__description">{detail.description}</p>
        </div>
        {page === 'user-management' &&
          can('users:create') &&
          can('roles:view') && (
            <button
              className="ops-primary"
              onClick={openCreate}
              disabled={!roles.length}
            >
              Create User
            </button>
          )}
      </div>
      {error && !dialog && (
        <p className="ops-error" role="alert">
          {error}
        </p>
      )}
      {loading ? (
        <section className="ops-panel">
          <Skeleton lines={6} />
        </section>
      ) : page === 'user-management' ? (
        <section className="ops-panel">
          <div className="ops-filters">
            <SearchInput
              label="Search users"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Name, username, email, role"
            />
          </div>
          {visibleUsers.length ? (
            <div className="ops-table">
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Official Email</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>2FA</th>
                    <th>Last login</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleUsers.map((user) => (
                    <tr key={user.id}>
                      <th>
                        <strong>{user.display_name}</strong>
                        <small>{user.username}</small>
                      </th>
                      <td>
                        {user.email ?? 'No email'}
                        <small>
                          {user.email_verified_at ? 'Verified' : 'Not verified'}
                        </small>
                      </td>
                      <td>{user.roles.join(', ') || 'No role'}</td>
                      <td>{user.account_status.replaceAll('_', ' ')}</td>
                      <td>
                        {user.two_factor_method ??
                          (user.two_factor_required
                            ? 'Enrollment required'
                            : 'Optional')}
                      </td>
                      <td>
                        {user.last_login_at
                          ? new Date(user.last_login_at).toLocaleString()
                          : 'Never'}
                      </td>
                      <td>
                        <div className="ops-actions">
                          {can('users:edit') && (
                            <button onClick={() => openEdit(user)}>
                              View / Edit
                            </button>
                          )}
                          {can('audit_logs:view') && (
                            <button onClick={() => void openActivity(user)}>
                              View Activity
                            </button>
                          )}
                          {can('users:administer') && (
                            <button onClick={() => void toggleUser(user)}>
                              {user.account_status === 'disabled'
                                ? 'Enable'
                                : 'Disable'}
                            </button>
                          )}
                          {can('users:administer') && (
                            <button
                              onClick={() => {
                                setDraft((value) => ({
                                  ...value,
                                  temporary_password: '',
                                  confirm_password: '',
                                }));
                                setError('');
                                setDialog({ kind: 'reset', user });
                              }}
                            >
                              Reset Password
                            </button>
                          )}
                          {can('users:administer') && (
                            <button
                              onClick={() => {
                                setError('');
                                setDialog({ kind: 'reset2fa', user });
                              }}
                            >
                              Reset 2FA
                            </button>
                          )}
                          {can('users:administer') && (
                            <button
                              onClick={() => {
                                setError('');
                                setDialog({ kind: 'forcepassword', user });
                              }}
                            >
                              Force Password Change
                            </button>
                          )}
                          {can('users:administer') && (
                            <button
                              onClick={() => {
                                setError('');
                                setDialog({ kind: 'disable2fa', user });
                              }}
                            >
                              Disable 2FA
                            </button>
                          )}
                          {can('users:delete') && (
                            <button
                              className="ops-danger"
                              onClick={() => {
                                setError('');
                                setDialog({ kind: 'delete', user });
                              }}
                            >
                              Delete
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="ops-empty ops-empty--flat">
              <h2>No users match this search.</h2>
            </div>
          )}
        </section>
      ) : page === 'roles-permissions' ? (
        <section className="ops-panel">
          <h2>Server-enforced Roles</h2>
          <p>
            API authorization is authoritative. React visibility is only a
            presentation aid.
          </p>
          <div className="ops-table">
            <table>
              <thead>
                <tr>
                  <th>Role</th>
                  <th>Description</th>
                  <th>Users</th>
                  <th>Permissions</th>
                </tr>
              </thead>
              <tbody>
                {roles.map((role) => (
                  <tr key={role.id}>
                    <th>{role.name}</th>
                    <td>{role.description}</td>
                    <td>{role.user_count}</td>
                    <td>
                      {role.permission_keys.length
                        ? role.permission_keys.join(', ')
                        : 'No permissions'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : page === 'audit-logs' ? (
        <section className="ops-panel">
          <h2>Administrative Audit Trail</h2>
          <p>
            Backend-authored security and administration events. Secrets, OTPs,
            passwords, SMTP credentials, and session tokens are never shown.
          </p>
          <div className="ops-filters">
            <label>
              Event
              <select
                value={auditAction}
                onChange={(event) => setAuditAction(event.target.value)}
              >
                {auditActions.map((action) => (
                  <option key={action} value={action}>
                    {action === 'all' ? 'All events' : action}
                  </option>
                ))}
              </select>
            </label>
            <label>
              User
              <select
                value={auditUser}
                onChange={(event) => setAuditUser(event.target.value)}
              >
                <option value="all">All users and system events</option>
                <option value="system">System / unauthenticated</option>
                {users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.display_name} ({user.username})
                  </option>
                ))}
              </select>
            </label>
            <label>
              Result
              <select
                value={auditResult}
                onChange={(event) => setAuditResult(event.target.value)}
              >
                <option value="all">All results</option>
                <option value="success">Success / change</option>
                <option value="failure">Failure / denied</option>
                <option value="ended">Session ended</option>
              </select>
            </label>
          </div>
          {filteredAudit.length ? (
            <div className="ops-table">
              <table>
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>User</th>
                    <th>Event</th>
                    <th>Result</th>
                    <th>Target</th>
                    <th>Source IP</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAudit.map((event) => (
                    <tr key={event.id}>
                      <td>{new Date(event.occurred_at).toLocaleString()}</td>
                      <td>
                        {event.actor_user_id
                          ? (auditUsers.get(event.actor_user_id) ??
                            event.actor_user_id)
                          : 'System / unauthenticated'}
                      </td>
                      <th>{event.action}</th>
                      <td>{auditOutcome(event.action)}</td>
                      <td>
                        {event.target_type ?? '—'} · {event.target_id ?? '—'}
                      </td>
                      <td>{event.source_ip ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="ops-empty ops-empty--flat">
              <h2>No audit events match the selected filters.</h2>
              <p>Try clearing the event, user, or result filter.</p>
            </div>
          )}
        </section>
      ) : page === 'agent-management' ? (
        <section className="ops-panel product-form">
          <h2>Windows Agent</h2>
          <p>
            Download the self-contained Windows Agent installer after a release
            artifact has been built and published by an authorized release
            process. Python, VS Code, Git, and the source repository are not
            required on employee endpoints.
          </p>
          {artifacts.find(
            (artifact) =>
              artifact.platform === 'windows' &&
              artifact.architecture === 'x64',
          ) ? (
            artifacts
              .filter(
                (artifact) =>
                  artifact.platform === 'windows' &&
                  artifact.architecture === 'x64',
              )
              .slice(0, 1)
              .map((artifact) => (
                <div className="ops-artifact" key={artifact.id}>
                  <div>
                    <span>Version</span>
                    <strong>{artifact.version}</strong>
                  </div>
                  <div>
                    <span>Architecture</span>
                    <strong>{artifact.architecture}</strong>
                  </div>
                  <div>
                    <span>Status</span>
                    <strong>Available</strong>
                  </div>
                  <div>
                    <span>SHA-256</span>
                    <code>{artifact.sha256}</code>
                  </div>
                  <button
                    className="ops-primary"
                    type="button"
                    onClick={() => downloadArtifact(artifact)}
                  >
                    Download Windows Agent
                  </button>
                </div>
              ))
          ) : (
            <div className="ops-empty ops-empty--flat">
              <h2>Windows build not published yet.</h2>
              <p>
                No verified Windows installer artifact is available from the
                server manifest. This page enables downloads only after a real
                release artifact is published.
              </p>
              <button className="ops-primary" type="button" disabled>
                Download Windows Agent
              </button>
            </div>
          )}
          <hr />
          <h2>Agent enrollment</h2>
          <p>
            Generate a short-lived one-time token for an endpoint agent. The raw
            token is shown once and is not stored by the browser.
          </p>
          <ol className="ops-list">
            <li>Download and install the Windows Agent.</li>
            <li>Generate a one-time enrollment token.</li>
            <li>Enroll the Windows endpoint.</li>
            <li>Start the LingaaSys360 Agent service.</li>
            <li>The device appears as Unassigned.</li>
            <li>Assign it to an employee from Devices.</li>
          </ol>
          <button
            className="ops-primary"
            type="button"
            onClick={createEnrollmentToken}
            disabled={enrollmentBusy}
          >
            {enrollmentBusy ? 'Generating…' : 'Generate Enrollment Token'}
          </button>
          {enrollment ? (
            <div className="ops-token" role="status">
              <h3>Copy this token now</h3>
              <p>
                {enrollment.warning} It expires at{' '}
                {new Date(enrollment.expires_at).toLocaleString()}.
              </p>
              <textarea
                readOnly
                value={enrollment.enrollment_token}
                rows={4}
                aria-label="One-time enrollment token"
              />
              <div className="ops-actions">
                <button
                  className="ops-primary"
                  type="button"
                  onClick={copyEnrollmentToken}
                >
                  Copy Token
                </button>
                <button type="button" onClick={() => setEnrollment(null)}>
                  Dismiss Token
                </button>
              </div>
            </div>
          ) : null}
        </section>
      ) : page === 'account' ? (
        <section className="ops-panel product-form">
          <h2>My Account</h2>
          <p>
            <strong>{currentUser?.display_name}</strong> ·{' '}
            {currentUser?.username} ·{' '}
            {currentUser?.is_super_admin
              ? 'Super Admin'
              : currentUser?.roles.join(', ') || 'No role'}
          </p>
          <h2>Change Password</h2>
          <p>
            A successful change revokes every active session, including this
            one.
          </p>
          <form onSubmit={passwordChange} noValidate>
            <input
              className="sr-only"
              type="text"
              autoComplete="username"
              value={currentUser?.username ?? ''}
              readOnly
              tabIndex={-1}
              aria-hidden="true"
            />
            <label>
              Current Password
              <input
                type="password"
                autoComplete="current-password"
                value={password.current}
                onChange={(event) =>
                  setPassword({ ...password, current: event.target.value })
                }
              />
            </label>
            <label>
              New Password
              <input
                type="password"
                autoComplete="new-password"
                value={password.next}
                onChange={(event) =>
                  setPassword({ ...password, next: event.target.value })
                }
              />
            </label>
            <label>
              Confirm New Password
              <input
                type="password"
                autoComplete="new-password"
                value={password.confirm}
                onChange={(event) =>
                  setPassword({ ...password, confirm: event.target.value })
                }
              />
            </label>
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            <button className="ops-primary">Change Password</button>
          </form>
          <a href="#/settings?section=security">
            Manage two-factor authentication →
          </a>
        </section>
      ) : null}
      <dialog
        ref={dialogRef}
        className="ops-dialog ops-dialog--wide"
        onClose={() => setDialog(null)}
      >
        {dialog?.kind === 'create' || dialog?.kind === 'edit' ? (
          <form className="product-form" onSubmit={saveUser} noValidate>
            <h2>
              {dialog.kind === 'create'
                ? 'Create Administrative User'
                : `Edit ${dialog.user.display_name}`}
            </h2>
            {dialog.kind === 'create' && (
              <label>
                Username
                <input
                  autoComplete="username"
                  value={draft.username}
                  onChange={(event) =>
                    setDraft({ ...draft, username: event.target.value })
                  }
                />
              </label>
            )}
            <label>
              Display Name
              <input
                value={draft.display_name}
                onChange={(event) =>
                  setDraft({ ...draft, display_name: event.target.value })
                }
              />
            </label>
            <label>
              Email
              <input
                type="email"
                value={draft.email}
                onChange={(event) =>
                  setDraft({ ...draft, email: event.target.value })
                }
              />
            </label>
            {(dialog.kind === 'create' ||
              (can('users:administer') && can('roles:view'))) && (
              <label>
                Role
                <select
                  value={draft.role_id}
                  onChange={(event) =>
                    setDraft({ ...draft, role_id: event.target.value })
                  }
                >
                  <option value="">Choose role</option>
                  {roles
                    .filter((role) => role.name !== 'Super Admin')
                    .map((role) => (
                      <option value={role.id} key={role.id}>
                        {role.name}
                      </option>
                    ))}
                </select>
              </label>
            )}
            {dialog.kind === 'create' && (
              <>
                <label>
                  Initial Password
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={draft.temporary_password}
                    minLength={14}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        temporary_password: event.target.value,
                      })
                    }
                  />
                  <small>
                    Use at least 14 characters and share it through an approved
                    out-of-band process. The user must change it at first
                    sign-in.
                  </small>
                </label>
                <label>
                  Confirm Temporary Password
                  <input
                    type="password"
                    autoComplete="new-password"
                    value={draft.confirm_password}
                    minLength={14}
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        confirm_password: event.target.value,
                      })
                    }
                  />
                </label>
              </>
            )}
            {(dialog.kind === 'create' || can('users:administer')) && (
              <label className="ops-check">
                <input
                  type="checkbox"
                  checked={draft.two_factor_required}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      two_factor_required: event.target.checked,
                    })
                  }
                />
                Require two-factor authentication
              </label>
            )}
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button type="button" onClick={() => setDialog(null)}>
                Cancel
              </button>
              <button className="ops-primary">Save User</button>
            </div>
          </form>
        ) : dialog?.kind === 'reset' ? (
          <form className="product-form" onSubmit={resetPassword} noValidate>
            <input
              className="sr-only"
              type="text"
              autoComplete="username"
              value={dialog.user.username}
              readOnly
              tabIndex={-1}
              aria-hidden="true"
            />
            <h2>Reset {dialog.user.display_name}’s password</h2>
            <label>
              Temporary Password
              <input
                type="password"
                autoComplete="new-password"
                value={draft.temporary_password}
                onChange={(event) =>
                  setDraft({ ...draft, temporary_password: event.target.value })
                }
              />
            </label>
            <label>
              Confirm Password
              <input
                type="password"
                autoComplete="new-password"
                value={draft.confirm_password}
                onChange={(event) =>
                  setDraft({ ...draft, confirm_password: event.target.value })
                }
              />
            </label>
            <p>
              The user must change this password at the next sign-in. Existing
              sessions will be revoked.
            </p>
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button type="button" onClick={() => setDialog(null)}>
                Cancel
              </button>
              <button className="ops-primary">Reset Password</button>
            </div>
          </form>
        ) : dialog?.kind === 'activity' ? (
          <div className="product-form">
            <h2>{dialog.user.display_name} account activity</h2>
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            {activity ? (
              <>
                <div className="ops-facts">
                  {[
                    [
                      'Last login',
                      activity.summary.last_successful_login_at
                        ? new Date(
                            activity.summary.last_successful_login_at,
                          ).toLocaleString()
                        : 'Never',
                    ],
                    [
                      'Last logout',
                      activity.summary.last_logout_at
                        ? new Date(
                            activity.summary.last_logout_at,
                          ).toLocaleString()
                        : 'No recorded logout',
                    ],
                    [
                      'Active sessions',
                      String(activity.summary.active_session_count),
                    ],
                    [
                      '2FA method',
                      activity.summary.two_factor_method ??
                        (activity.summary.two_factor_required
                          ? 'Enrollment required'
                          : 'Optional'),
                    ],
                  ].map(([label, value]) => (
                    <div key={label}>
                      <span>{label}</span>
                      <strong>{value}</strong>
                    </div>
                  ))}
                </div>
                <h3>Recent sessions</h3>
                <div className="ops-table">
                  <table>
                    <thead>
                      <tr>
                        <th>Started</th>
                        <th>Last activity</th>
                        <th>Status</th>
                        <th>Source IP</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activity.sessions.map((session) => (
                        <tr key={session.id}>
                          <td>
                            {new Date(session.created_at).toLocaleString()}
                          </td>
                          <td>
                            {new Date(
                              session.last_activity_at,
                            ).toLocaleString()}
                          </td>
                          <td>{session.status}</td>
                          <td>{session.source_ip ?? '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <h3>Recent security events</h3>
                <div className="ops-table">
                  <table>
                    <thead>
                      <tr>
                        <th>Time</th>
                        <th>Action</th>
                        <th>Target</th>
                      </tr>
                    </thead>
                    <tbody>
                      {activity.events.map((event) => (
                        <tr key={String(event.id)}>
                          <td>
                            {new Date(
                              String(event.occurred_at),
                            ).toLocaleString()}
                          </td>
                          <td>{String(event.action)}</td>
                          <td>
                            {String(event.target_type ?? '—')} ·{' '}
                            {String(event.target_id ?? '—')}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
              <Skeleton lines={6} />
            )}
            <div className="ops-actions">
              <button onClick={() => setDialog(null)}>Close</button>
            </div>
          </div>
        ) : dialog ? (
          <div>
            <h2>
              {dialog.kind === 'delete'
                ? 'Delete account?'
                : dialog.kind === 'reset2fa'
                  ? 'Reset two-factor authentication?'
                  : dialog.kind === 'disable2fa'
                    ? 'Disable two-factor authentication?'
                    : 'Force password change?'}
            </h2>
            <p>
              {dialog.kind === 'delete'
                ? `Delete ${dialog.user.display_name} and revoke their sessions? Audit history is retained.`
                : dialog.kind === 'reset2fa'
                  ? `${dialog.user.display_name} must enroll again at next sign-in.`
                  : dialog.kind === 'disable2fa'
                    ? `Disable 2FA for ${dialog.user.display_name} and revoke their sessions?`
                    : `Require ${dialog.user.display_name} to change their password and revoke their sessions?`}
            </p>
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button onClick={() => setDialog(null)}>Cancel</button>
              <button
                className={
                  dialog.kind === 'delete' ? 'ops-danger' : 'ops-primary'
                }
                onClick={() => void confirmAction()}
              >
                Confirm
              </button>
            </div>
          </div>
        ) : null}
      </dialog>
    </div>
  );
}
