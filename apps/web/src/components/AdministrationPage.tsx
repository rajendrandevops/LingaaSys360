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
  type ApiDepartment,
  type AuditRecord,
  type AdminUser,
  type UserActivity,
} from '../lib/api/client';
import { pages, type PageId } from '../navigation';
import { accountSection } from '../lib/routes';
import { formatIstTimestamp } from '../lib/date-time';
import Skeleton from './Skeleton';
import { useToast } from './Toast';
import {
  PASSWORD_REQUIREMENTS,
  passwordConfirmationError,
  passwordPolicyErrors,
} from '../lib/password-policy';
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
  | { kind: 'departments'; user: AdminUser }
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
  const [departmentOptions, setDepartmentOptions] = useState<ApiDepartment[]>(
    [],
  );
  const [departmentIds, setDepartmentIds] = useState<string[]>([]);
  const [departmentAccessBusy, setDepartmentAccessBusy] = useState(false);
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
  const agentContext = new URLSearchParams(
    window.location.hash.split('?')[1] ?? '',
  );
  const agentEmployeeId = agentContext.get('employee');
  const agentDeviceId = agentContext.get('device');
  const deviceContext = new URLSearchParams();
  if (agentEmployeeId) deviceContext.set('employee', agentEmployeeId);
  if (agentDeviceId) deviceContext.set('device', agentDeviceId);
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
    if (!can('users:create') || !can('users:administer') || !can('roles:view'))
      return;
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
    if (!can('agents:configure') || enrollmentBusy) return;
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

  async function openDepartmentAccess(user: AdminUser) {
    if (!currentUser?.is_super_admin) return;
    setError('');
    setDepartmentAccessBusy(true);
    setDepartmentOptions([]);
    setDepartmentIds([]);
    setDialog({ kind: 'departments', user });
    try {
      const [options, access] = await Promise.all([
        api.departments(),
        api.adminUserDepartments(user.id),
      ]);
      setDepartmentOptions(options);
      setDepartmentIds(access.department_ids);
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setDepartmentAccessBusy(false);
    }
  }

  async function saveDepartmentAccess(event: FormEvent) {
    event.preventDefault();
    if (dialog?.kind !== 'departments' || departmentAccessBusy) return;
    setDepartmentAccessBusy(true);
    setError('');
    try {
      await api.setAdminUserDepartments(dialog.user.id, departmentIds);
      setDialog(null);
      notify('Department access updated. Existing sessions were invalidated.');
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setDepartmentAccessBusy(false);
    }
  }

  async function saveUser(event: FormEvent) {
    event.preventDefault();
    if (!dialog || !['create', 'edit'].includes(dialog.kind)) return;
    if (
      dialog.kind === 'create'
        ? !can('users:create') || !can('users:administer')
        : !can('users:edit')
    )
      return;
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
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setError('Enter a valid email address or leave it blank.');
      return;
    }
    if (dialog.kind === 'create') {
      if (!/^[A-Za-z0-9._-]{3,80}$/.test(username)) {
        setError(
          'Username must be 3 to 80 characters and may use letters, numbers, dots, underscores, or hyphens.',
        );
        return;
      }
      const policyErrors = passwordPolicyErrors(draft.temporary_password, {
        username,
        email,
        displayName: draft.display_name,
      });
      if (policyErrors.length) {
        setError(policyErrors.join(' '));
        return;
      }
      const confirmationError = passwordConfirmationError(
        draft.temporary_password,
        draft.confirm_password,
      );
      if (confirmationError) {
        setError(confirmationError);
        return;
      }
    }
    try {
      const saved =
        dialog.kind === 'create'
          ? await api.createAdminUser({
              username,
              display_name: draft.display_name.trim(),
              email: email || null,
              temporary_password: draft.temporary_password,
              role_ids: [draft.role_id],
              two_factor_required: draft.two_factor_required,
            })
          : await api.updateAdminUser(dialog.user.id, {
              display_name: draft.display_name.trim(),
              email: email || null,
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
    const policyErrors = passwordPolicyErrors(draft.temporary_password, {
      username: dialog.user.username,
      email: dialog.user.email ?? '',
      displayName: dialog.user.display_name,
    });
    if (policyErrors.length) {
      setError(policyErrors.join(' '));
      return;
    }
    const confirmationError = passwordConfirmationError(
      draft.temporary_password,
      draft.confirm_password,
    );
    if (confirmationError) {
      setError(confirmationError);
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
    if (!currentUser?.is_super_admin) return;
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
        notify(
          dialog.user.two_factor_required
            ? 'Factor reset. Required MFA must be enrolled at next sign-in.'
            : 'Factor reset. The existing optional MFA policy is unchanged.',
        );
      } else if (dialog.kind === 'disable2fa') {
        await api.disableAdminTotp(dialog.user.id);
        const saved = await api.adminUsers();
        setUsers(saved);
        notify(
          'Factor disabled and sessions revoked. The administrator MFA requirement is unchanged.',
        );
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
    if (!password.current) {
      setError('Enter your current password.');
      return;
    }
    const policyErrors = passwordPolicyErrors(password.next, {
      username: currentUser?.username,
      email: currentUser?.email ?? '',
      displayName: currentUser?.display_name,
    });
    if (policyErrors.length) {
      setError(policyErrors.join(' '));
      return;
    }
    const confirmationError = passwordConfirmationError(
      password.next,
      password.confirm,
    );
    if (confirmationError) {
      setError(confirmationError);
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

  const selectedAccountSection =
    page === 'account' ? accountSection(window.location.hash) : 'profile';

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
          can('users:administer') &&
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
                          ? formatIstTimestamp(user.last_login_at)
                          : 'Never'}
                      </td>
                      <td>
                        <div className="ops-actions">
                          {can('users:edit') && (
                            <button onClick={() => openEdit(user)}>
                              View / Edit
                            </button>
                          )}
                          {currentUser?.is_super_admin && (
                            <button
                              onClick={() => void openDepartmentAccess(user)}
                            >
                              Department Access
                            </button>
                          )}
                          {currentUser?.is_super_admin && (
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
                              Disable factor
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
                      <td>{formatIstTimestamp(event.occurred_at)}</td>
                      <td>
                        {event.actor_user_id
                          ? (event.actor_username ??
                            auditUsers.get(event.actor_user_id) ??
                            'Former user')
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
          {(agentEmployeeId || agentDeviceId) && (
            <p className="ops-hint">
              Device context selected.{' '}
              <a href={`#/devices?${deviceContext.toString()}`}>
                View matching enrolled devices
              </a>
              . Agent deployment and enrollment are organization-wide
              operations.
            </p>
          )}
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
            disabled={enrollmentBusy || !can('agents:configure')}
          >
            {enrollmentBusy ? 'Generating…' : 'Generate Enrollment Token'}
          </button>
          {!can('agents:configure') && (
            <p className="ops-hint">
              Enrollment token generation requires agent configuration
              permission.
            </p>
          )}
          {enrollment ? (
            <div className="ops-token" role="status">
              <h3>Copy this token now</h3>
              <p>
                {enrollment.warning} It expires at{' '}
                {formatIstTimestamp(enrollment.expires_at)}.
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
          <hr />
          <section aria-labelledby="agent-management-readiness">
            <h2 id="agent-management-readiness">Management readiness</h2>
            <p className="ops-hint">
              Device health, agent version, and last heartbeat are shown on
              Devices when reported by an enrolled agent. Assignment is reviewed
              there after enrollment. The controls below require server-side
              authorization and are not available yet.
            </p>
            <ul className="ops-list">
              <li>
                Tamper protection policy and reported device status — planned.
              </li>
              <li>
                Device-specific maintenance or uninstall request with MFA,
                expiry, single use, and audit — planned.
              </li>
              <li>Agent update version and rollout status — planned.</li>
              <li>Device-scoped agent audit history — planned.</li>
            </ul>
          </section>
        </section>
      ) : page === 'account' ? (
        <section className="ops-panel product-form">
          <h2>My Account</h2>
          <div
            className="ops-tabs"
            role="tablist"
            aria-label="My Account sections"
          >
            {(
              [
                ['profile', 'Profile'],
                ['password', 'Change Password'],
                ['security', 'Security / 2FA'],
              ] as const
            ).map(([section, label]) => (
              <button
                key={section}
                type="button"
                role="tab"
                aria-selected={selectedAccountSection === section}
                onClick={() => {
                  window.location.hash =
                    section === 'profile'
                      ? '#/account'
                      : `#/account?section=${section}`;
                }}
              >
                {label}
              </button>
            ))}
          </div>
          {selectedAccountSection === 'profile' && (
            <div role="tabpanel" aria-label="Profile">
              <h3>Profile</h3>
              <p>
                <strong>{currentUser?.display_name}</strong>
              </p>
              <p>Username: {currentUser?.username}</p>
              <p>
                Role:{' '}
                {currentUser?.is_super_admin
                  ? 'Super Admin'
                  : currentUser?.roles.join(', ') || 'No role'}
              </p>
            </div>
          )}
          {selectedAccountSection === 'password' && (
            <div role="tabpanel" aria-label="Change Password">
              <h3>Change Password</h3>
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
                <small>{PASSWORD_REQUIREMENTS}</small>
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
            </div>
          )}
          {selectedAccountSection === 'security' && (
            <div role="tabpanel" aria-label="Security / 2FA">
              <h3>Security / 2FA</h3>
              <p>
                Authenticator:{' '}
                {currentUser?.two_factor_method ?? 'Not configured'}
              </p>
              <p>
                {currentUser?.two_factor_required
                  ? 'Two-factor authentication is required for this account.'
                  : 'Review your authenticator settings and recovery options.'}
              </p>
              <a href="#/settings?section=security">
                Manage two-factor authentication →
              </a>
            </div>
          )}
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
              Email (optional)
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
                    onChange={(event) =>
                      setDraft({
                        ...draft,
                        temporary_password: event.target.value,
                      })
                    }
                  />
                  <small>
                    {PASSWORD_REQUIREMENTS} Share it through an approved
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
        ) : dialog?.kind === 'departments' ? (
          <form className="product-form" onSubmit={saveDepartmentAccess}>
            <h2>Department access for {dialog.user.display_name}</h2>
            <p>
              This user can access only the selected departments. Changes revoke
              their current sessions. Leave all unchecked to remove department
              access.
            </p>
            {departmentAccessBusy && !departmentOptions.length ? (
              <Skeleton lines={3} />
            ) : (
              departmentOptions.map((department) => (
                <label className="ops-check" key={department.id}>
                  <input
                    type="checkbox"
                    checked={departmentIds.includes(department.id)}
                    disabled={department.status !== 'active'}
                    onChange={(event) =>
                      setDepartmentIds((items) =>
                        event.target.checked
                          ? [...items, department.id]
                          : items.filter((id) => id !== department.id),
                      )
                    }
                  />
                  {department.name}
                  {department.status !== 'active' ? ' (inactive)' : ''}
                </label>
              ))
            )}
            {!departmentAccessBusy && !departmentOptions.length && !error && (
              <p>No departments are available.</p>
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
              <button
                className="ops-primary"
                disabled={departmentAccessBusy || Boolean(error)}
              >
                Save Department Access
              </button>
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
            <small>{PASSWORD_REQUIREMENTS}</small>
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
                        ? formatIstTimestamp(
                            activity.summary.last_successful_login_at,
                          )
                        : 'Never',
                    ],
                    [
                      'Last logout',
                      activity.summary.last_logout_at
                        ? formatIstTimestamp(activity.summary.last_logout_at)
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
                          <td>{formatIstTimestamp(session.created_at)}</td>
                          <td>
                            {formatIstTimestamp(session.last_activity_at)}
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
                            {formatIstTimestamp(String(event.occurred_at))}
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
                    ? 'Disable enrolled factor?'
                    : 'Force password change?'}
            </h2>
            <p>
              {dialog.kind === 'delete'
                ? `Delete ${dialog.user.display_name} and revoke their sessions? Audit history is retained.`
                : dialog.kind === 'reset2fa'
                  ? `${dialog.user.display_name}: reset the enrolled factor and revoke sessions. The existing MFA requirement is preserved.`
                  : dialog.kind === 'disable2fa'
                    ? `Disable the enrolled factor for ${dialog.user.display_name} and revoke their sessions? Required MFA remains required and must be enrolled again.`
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
