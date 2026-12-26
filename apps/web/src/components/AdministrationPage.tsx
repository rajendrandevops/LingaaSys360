import PasskeySecurity from './PasskeySecurity';
import { useTabs } from '../lib/tabs';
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
  type AdminRole,
  type ApiDepartment,
  type AuditRecord,
  type AdminUser,
  type UserActivity,
  type UserDirectory,
} from '../lib/api/client';
import { pages, type PageId } from '../navigation';
import { accountSection } from '../lib/routes';
import { formatIstTimestamp } from '../lib/date-time';
import Skeleton from './Skeleton';
import { useToast } from './Toast';
import {
  passwordRequirements,
  passwordConfirmationError,
  passwordPolicyErrors,
  type PasswordPolicy,
} from '../lib/password-policy';
import './operations.css';
import './agent-downloads.css';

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
  onProfileUpdated,
  onSessionsRevoked,
}: {
  page: PageId;
  currentUser: AdminUser | null;
  headingRef: Ref<HTMLHeadingElement>;
  onProfileUpdated?: (user: AdminUser) => void;
  onSessionsRevoked: (codes: string[]) => void;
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
  const [artifactError, setArtifactError] = useState(false);
  const [dialog, setDialog] = useState<DialogState>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState('');
  const [userStatus, setUserStatus] = useState('all');
  const [userRole, setUserRole] = useState('');
  const [userPage, setUserPage] = useState(1);
  const [userDirectory, setUserDirectory] = useState<UserDirectory | null>(
    null,
  );
  const [usersLoading, setUsersLoading] = useState(false);
  const [userRevision, setUserRevision] = useState(0);
  const [userBusy, setUserBusy] = useState(false);
  const userInFlight = useRef(false);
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
  const [profile, setProfile] = useState({
    username: currentUser?.username ?? '',
    display_name: currentUser?.display_name ?? '',
  });
  const [profilePassword, setProfilePassword] = useState('');
  const [profileBusy, setProfileBusy] = useState(false);
  const usernameChanged =
    profile.username.trim().toLowerCase() !== currentUser?.username;
  useEffect(() => {
    setProfile({
      username: currentUser?.username ?? '',
      display_name: currentUser?.display_name ?? '',
    });
    setProfilePassword('');
  }, [currentUser?.id, currentUser?.username, currentUser?.display_name]);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const [accountPasswordPolicy, setAccountPasswordPolicy] =
    useState<PasswordPolicy | null>(null);
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordPolicyError, setPasswordPolicyError] = useState(false);
  const [passwordPolicyAttempt, setPasswordPolicyAttempt] = useState(0);
  const passwordInFlight = useRef(false);
  const profileInFlight = useRef(false);
  const [selectedArtifact, setSelectedArtifact] = useState('');
  const [downloadBusy, setDownloadBusy] = useState(false);
  const downloadInFlight = useRef(false);
  const [downloadError, setDownloadError] = useState('');
  const approvedArtifacts = artifacts.filter(
    (item) => item.platform === 'windows' && item.release_approved === true,
  );
  const release =
    approvedArtifacts.find((item) => item.id === selectedArtifact) ??
    approvedArtifacts[0];

  useEffect(() => {
    if (page !== 'account') return;
    let current = true;
    setAccountPasswordPolicy(null);
    setPasswordPolicyError(false);
    api.passwordPolicy().then(
      (policy) => current && setAccountPasswordPolicy(policy),
      (requestError) => {
        if (current) {
          setPasswordPolicyError(true);
          setError(apiErrorMessage(requestError));
        }
      },
    );
    return () => {
      current = false;
    };
  }, [page, currentUser?.id, passwordPolicyAttempt]);
  const detail = pages[page];
  const isRoot = currentUser?.is_super_admin === true;
  const can = (permission: string) =>
    Boolean(
      currentUser?.is_super_admin ||
      currentUser?.permissions.includes(permission),
    );

  useEffect(() => {
    if (!isRoot)
      setDialog((current) => (current?.kind === 'create' ? current : null));
  }, [isRoot]);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setArtifactError(false);
    if (page === 'agent-management') {
      setArtifacts([]);
      setError('');
      setDownloadError('');
    }
    const loader =
      page === 'user-management' ||
      page === 'roles-permissions' ||
      page === 'audit-logs'
        ? Promise.all([
            page !== 'user-management' && can('users:view')
              ? api.adminUsers()
              : Promise.resolve([]),
            can('roles:view') ? api.adminRoles() : Promise.resolve([]),
            page === 'audit-logs' ? api.auditLogs() : Promise.resolve([]),
          ]).then(([userItems, roleItems, auditItems]) => {
            if (current) {
              if (page !== 'user-management') setUsers(userItems);
              setRoles(roleItems);
              if (page === 'audit-logs') setAudit(auditItems);
            }
          })
        : page === 'agent-management'
          ? (can('agents:view') ? api.agentArtifacts() : Promise.resolve([]))
              .then((items) => current && setArtifacts(items))
              .catch((reason) => {
                if (current) setArtifactError(true);
                throw reason;
              })
          : Promise.resolve();
    loader
      .catch(
        (requestError) =>
          current &&
          page !== 'agent-management' &&
          setError(apiErrorMessage(requestError)),
      )
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [
    page,
    userRevision,
    currentUser?.id,
    currentUser?.is_super_admin,
    currentUser?.permissions,
  ]);

  useEffect(() => {
    if (dialog && !dialogRef.current?.open) dialogRef.current?.showModal();
    if (!dialog && dialogRef.current?.open) dialogRef.current.close();
  }, [dialog]);

  useEffect(() => {
    if (page !== 'user-management') return;
    let current = true;
    setUsersLoading(true);
    setError('');
    const timer = window.setTimeout(() => {
      api
        .adminUserDirectory({
          q: query,
          status: userStatus,
          roleId: userRole,
          page: userPage,
        })
        .then((result) => {
          if (!current) return;
          if (!result.items.length && result.total && userPage > 1)
            setUserPage(
              Math.max(1, Math.ceil(result.total / result.page_size)),
            );
          else {
            setUsers(result.items);
            setUserDirectory(result);
          }
        })
        .catch((reason) => current && setError(apiErrorMessage(reason)))
        .finally(() => current && setUsersLoading(false));
    }, 180);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [page, query, userStatus, userRole, userPage, userRevision]);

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

  async function downloadArtifact(artifact: AgentArtifact) {
    if (
      !can('agents:view') ||
      artifact.release_approved !== true ||
      downloadInFlight.current
    )
      return;
    downloadInFlight.current = true;
    setDownloadBusy(true);
    setDownloadError('');
    try {
      const downloaded = await api.downloadAgentArtifact(artifact.id, artifact);
      const url = URL.createObjectURL(downloaded.blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = downloaded.filename;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
      notify('Windows Agent checksum verified. Download started.');
    } catch (requestError) {
      setDownloadError(apiErrorMessage(requestError));
    } finally {
      downloadInFlight.current = false;
      setDownloadBusy(false);
    }
  }

  function openEdit(user: AdminUser) {
    if (!isRoot) return;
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
    if (!isRoot || dialog?.kind !== 'departments' || departmentAccessBusy)
      return;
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
    if (
      userInFlight.current ||
      !dialog ||
      !['create', 'edit'].includes(dialog.kind)
    )
      return;
    if (
      dialog.kind === 'create'
        ? !can('users:create') || !can('users:administer')
        : !isRoot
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
      if (!roles.find((role) => role.id === draft.role_id)?.password_policy) {
        setError(
          'Role password requirements are unavailable. Refresh users before creating an account.',
        );
        return;
      }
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
        policy: roles.find((role) => role.id === draft.role_id)
          ?.password_policy,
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
    userInFlight.current = true;
    setUserBusy(true);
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
                    ...(dialog.user.roles.includes(
                      roles.find((item) => item.id === draft.role_id)?.name ??
                        '',
                    )
                      ? {}
                      : { role_ids: [draft.role_id] }),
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
      setUserRevision((value) => value + 1);
      notify(
        dialog.kind === 'create'
          ? 'Administrative user created.'
          : 'Administrative user updated.',
      );
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      userInFlight.current = false;
      setUserBusy(false);
    }
  }

  async function toggleUser(user: AdminUser) {
    if (userInFlight.current || !isRoot) return;
    const disabling = user.account_status !== 'disabled';
    if (
      disabling &&
      !window.confirm(
        `Disable ${user.display_name}? Their active sessions will be revoked.`,
      )
    )
      return;
    userInFlight.current = true;
    setUserBusy(true);
    try {
      const saved = await api.updateAdminUser(user.id, {
        is_active: !disabling,
      });
      setUsers((items) =>
        items.map((item) => (item.id === saved.id ? saved : item)),
      );
      setUserRevision((value) => value + 1);
      notify(
        disabling ? 'User disabled and sessions revoked.' : 'User enabled.',
      );
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    } finally {
      userInFlight.current = false;
      setUserBusy(false);
    }
  }

  async function resetPassword(event: FormEvent) {
    event.preventDefault();
    if (!isRoot || !dialog || dialog.kind !== 'reset') return;
    const policyErrors = passwordPolicyErrors(draft.temporary_password, {
      username: dialog.user.username,
      email: dialog.user.email ?? '',
      displayName: dialog.user.display_name,
      policy: dialog.user.password_policy,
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
      setUserRevision((value) => value + 1);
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
      !isRoot ||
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
        setUserRevision((value) => value + 1);
        notify('Administrative user deleted.');
      } else if (dialog.kind === 'reset2fa') {
        await api.resetAdminTotp(dialog.user.id);
        setUserRevision((value) => value + 1);
        notify(
          dialog.user.two_factor_required
            ? 'Factor reset. Required MFA must be enrolled at next sign-in.'
            : 'Factor reset. The existing optional MFA policy is unchanged.',
        );
      } else if (dialog.kind === 'disable2fa') {
        await api.disableAdminTotp(dialog.user.id);
        setUserRevision((value) => value + 1);
        notify(
          'Factor disabled and sessions revoked. The administrator MFA requirement is unchanged.',
        );
      } else {
        await api.forceAdminPasswordChange(dialog.user.id);
        setUserRevision((value) => value + 1);
        notify('Password change required at next sign-in. Sessions revoked.');
      }
      setDialog(null);
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    }
  }

  async function profileChange(event: FormEvent) {
    event.preventDefault();
    if (profileInFlight.current || !currentUser) return;
    const username = profile.username.trim();
    const displayName = profile.display_name.trim();
    setError('');
    if (!/^[A-Za-z0-9._-]{3,80}$/.test(username)) {
      setError(
        'Use 3–80 letters, numbers, periods, underscores or hyphens for your username.',
      );
      return;
    }
    if (displayName.length < 2 || displayName.length > 120) {
      setError('Use 2–120 characters for your display name.');
      return;
    }
    if (usernameChanged && !profilePassword) {
      setError('Confirm your current password to change your username.');
      return;
    }
    profileInFlight.current = true;
    setProfileBusy(true);
    try {
      const result = await api.updateProfile({
        username,
        display_name: displayName,
        ...(usernameChanged ? { current_password: profilePassword } : {}),
      });
      if (result.sessions_revoked) {
        notify('Profile saved. Sign in again with your new username and MFA.');
        window.location.hash = '#/login';
      } else {
        onProfileUpdated?.(result.user);
        notify('Profile saved.');
      }
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      profileInFlight.current = false;
      setProfilePassword('');
      setProfileBusy(false);
    }
  }

  async function passwordChange(event: FormEvent) {
    event.preventDefault();
    if (passwordInFlight.current || !currentUser) return;
    setError('');
    if (!accountPasswordPolicy) {
      setError(
        'Password requirements could not be loaded. Reload this page before changing your password.',
      );
      return;
    }
    if (!password.current) {
      setError('Enter your current password.');
      return;
    }
    const policyErrors = passwordPolicyErrors(password.next, {
      username: currentUser?.username,
      email: currentUser?.email ?? '',
      displayName: currentUser?.display_name,
      policy: accountPasswordPolicy,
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
    passwordInFlight.current = true;
    setPasswordBusy(true);
    try {
      await api.changePassword({
        current_password: password.current,
        new_password: password.next,
        confirm_password: password.confirm,
      });
      setPassword({ current: '', next: '', confirm: '' });
      notify('Password changed. Sign in again.');
      window.location.hash = '#/login';
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      passwordInFlight.current = false;
      setPasswordBusy(false);
    }
  }

  const selectedAccountSection =
    page === 'account' ? accountSection(window.location.hash) : 'profile';
  const accountTabs = useTabs(
    selectedAccountSection,
    (['profile', 'password', 'security'] as const).map((value) => ({ value })),
    (section) => {
      window.location.hash =
        section === 'profile' ? '#/account' : `#/account?section=${section}`;
    },
    { restoreFocusKey: `account-sections:${currentUser?.id ?? ''}` },
  );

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
      {page === 'user-management' && !isRoot && (
        <p className="ops-access-note">
          Editing accounts and security settings requires the root Super Admin.{' '}
          <a href="#/account">Edit your own profile</a> in My Account. User
          visibility and creation follow your existing permissions.
        </p>
      )}
      {error &&
        !dialog &&
        (page !== 'account' || selectedAccountSection === 'security') && (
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
              onChange={(event) => {
                setQuery(event.target.value);
                setUserPage(1);
              }}
              placeholder="Name, username, email, role"
            />
          </div>
          <div className="ops-filters">
            <label>
              Status
              <select
                aria-label="User status filter"
                value={userStatus}
                onChange={(event) => {
                  setUserStatus(event.target.value);
                  setUserPage(1);
                }}
              >
                {[
                  'all',
                  'active',
                  'disabled',
                  'locked',
                  'password_change_required',
                  '2fa_enrollment_required',
                ].map((value) => (
                  <option key={value} value={value}>
                    {value.replaceAll('_', ' ')}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Role
              <select
                aria-label="User role filter"
                value={userRole}
                onChange={(event) => {
                  setUserRole(event.target.value);
                  setUserPage(1);
                }}
              >
                <option value="">All roles</option>
                {roles
                  .filter((role) => role.name !== 'Super Admin')
                  .map((role) => (
                    <option key={role.id} value={role.id}>
                      {role.name}
                    </option>
                  ))}
              </select>
            </label>
            <button
              type="button"
              onClick={() => setUserRevision((value) => value + 1)}
            >
              Refresh users
            </button>
          </div>
          {usersLoading ? (
            <p role="status">Loading users...</p>
          ) : visibleUsers.length ? (
            <div
              className="ops-table users-table"
              role="region"
              aria-label="Users table"
              tabIndex={0}
            >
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
                        {isRoot ? (
                          <details className="ops-action-menu">
                            <summary aria-label={`Manage ${user.display_name}`}>
                              Manage user
                            </summary>
                            <div className="ops-actions">
                              {isRoot && (
                                <button onClick={() => openEdit(user)}>
                                  View / Edit
                                </button>
                              )}
                              {currentUser?.is_super_admin && (
                                <button
                                  onClick={() =>
                                    void openDepartmentAccess(user)
                                  }
                                >
                                  Department Access
                                </button>
                              )}
                              {currentUser?.is_super_admin && (
                                <button onClick={() => void openActivity(user)}>
                                  View Activity
                                </button>
                              )}
                              {isRoot && (
                                <button
                                  disabled={userBusy}
                                  onClick={() => void toggleUser(user)}
                                >
                                  {user.account_status === 'disabled'
                                    ? 'Enable'
                                    : 'Disable'}
                                </button>
                              )}
                              {isRoot && (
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
                              {isRoot && (
                                <button
                                  onClick={() => {
                                    setError('');
                                    setDialog({ kind: 'reset2fa', user });
                                  }}
                                >
                                  Reset 2FA
                                </button>
                              )}
                              {isRoot && (
                                <button
                                  onClick={() => {
                                    setError('');
                                    setDialog({ kind: 'forcepassword', user });
                                  }}
                                >
                                  Force Password Change
                                </button>
                              )}
                              {isRoot && (
                                <button
                                  onClick={() => {
                                    setError('');
                                    setDialog({ kind: 'disable2fa', user });
                                  }}
                                >
                                  Disable factor
                                </button>
                              )}
                              {isRoot && (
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
                          </details>
                        ) : (
                          <span className="ops-hint">Read only</span>
                        )}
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
          {userDirectory && (
            <nav className="directory-pagination" aria-label="User pages">
              <span>
                {userDirectory.total} matching users - Page {userPage} of{' '}
                {Math.max(
                  1,
                  Math.ceil(userDirectory.total / userDirectory.page_size),
                )}
              </span>
              <button
                disabled={userPage === 1}
                onClick={() => setUserPage((value) => value - 1)}
              >
                Previous
              </button>
              <button
                disabled={
                  userPage * userDirectory.page_size >= userDirectory.total
                }
                onClick={() => setUserPage((value) => value + 1)}
              >
                Next
              </button>
            </nav>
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
        <section
          className="agent-downloads"
          aria-label="Windows Agent downloads"
        >
          <div
            className="ops-panel agent-download-card"
            aria-busy={loading || downloadBusy}
          >
            <p className="ops-kicker">WINDOWS SOFTWARE</p>
            <h2>Windows Agent</h2>
            <p>
              Install the approved LingaaSys&#8734; Agent. Device assignment is
              managed separately in Devices.
            </p>
            {!can('agents:view') ? (
              <p role="status">
                You need Agent viewing permission to access downloads.
              </p>
            ) : loading ? (
              <p role="status">Checking approved Windows releases?</p>
            ) : artifactError ? (
              <div role="alert">
                <p>Release availability could not be checked.</p>
                <button
                  type="button"
                  onClick={() => setUserRevision((v) => v + 1)}
                >
                  Retry release lookup
                </button>
              </div>
            ) : release ? (
              <>
                {approvedArtifacts.length > 1 && (
                  <label>
                    Release / architecture
                    <select
                      value={release.id}
                      disabled={downloadBusy}
                      onChange={(event) =>
                        setSelectedArtifact(event.target.value)
                      }
                    >
                      {approvedArtifacts.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.version} ? Windows {item.architecture}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <dl className="agent-download-facts">
                  <div>
                    <dt>Approved version</dt>
                    <dd>{release.version}</dd>
                  </div>
                  <div>
                    <dt>Architecture</dt>
                    <dd>Windows {release.architecture}</dd>
                  </div>
                  <div>
                    <dt>Release status</dt>
                    <dd>Approved for distribution</dd>
                  </div>
                  <div>
                    <dt>Download size</dt>
                    <dd>{release.size.toLocaleString()} bytes</dd>
                  </div>
                  <div className="agent-download-checksum">
                    <dt>SHA-256</dt>
                    <dd>
                      <code>{release.sha256}</code>
                    </dd>
                  </div>
                </dl>
                <button
                  className="ops-primary"
                  type="button"
                  disabled={downloadBusy}
                  onClick={() => downloadArtifact(release)}
                >
                  {downloadBusy
                    ? 'Downloading and verifying?'
                    : 'Download Windows Agent'}
                </button>
                {downloadBusy && (
                  <p role="status">
                    Verifying the downloaded file before saving. Please wait.
                  </p>
                )}
                {downloadError && <p role="alert">{downloadError}</p>}
              </>
            ) : (
              <div className="agent-download-unavailable" role="status">
                <h3>Windows installer unavailable</h3>
                <p>
                  No approved Windows installer is available yet. Diagnostic
                  builds are not distributed here.
                </p>
                <button
                  className="ops-primary"
                  type="button"
                  disabled
                  aria-describedby="agent-download-unavailable"
                >
                  Download Windows Agent
                </button>
                <p id="agent-download-unavailable" className="ops-hint">
                  Download becomes available after signing, native qualification
                  and release approval.
                </p>
              </div>
            )}
          </div>
          <p className="ops-hint">
            Existing devices, enrollment status, assignment and heartbeats
            remain in <a href="#/devices">Devices</a>. Downloading does not
            enroll or activate monitoring.
          </p>
        </section>
      ) : page === 'account' ? (
        <section className="ops-panel product-form account-workspace">
          <h2>My Account</h2>
          <div
            className="ops-tabs"
            {...accountTabs.listProps}
            aria-label="My Account sections"
          >
            {(
              [
                ['profile', 'Profile'],
                ['password', 'Change Password'],
                ['security', 'Security / 2FA'],
              ] as const
            ).map(([section, label]) => (
              <button key={section} {...accountTabs.getTabProps(section)}>
                {label}
              </button>
            ))}
          </div>
          {selectedAccountSection === 'profile' && (
            <div {...accountTabs.panelProps}>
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
              <form onSubmit={profileChange} noValidate aria-busy={profileBusy}>
                <label>
                  Edit Username
                  <input
                    autoComplete="username"
                    disabled={profileBusy}
                    value={profile.username}
                    maxLength={80}
                    onChange={(event) =>
                      setProfile({ ...profile, username: event.target.value })
                    }
                  />
                </label>
                <label>
                  Edit Display Name
                  <input
                    autoComplete="name"
                    disabled={profileBusy}
                    value={profile.display_name}
                    maxLength={120}
                    onChange={(event) =>
                      setProfile({
                        ...profile,
                        display_name: event.target.value,
                      })
                    }
                  />
                </label>
                {usernameChanged && (
                  <>
                    <p>
                      Changing your username requires your current password and
                      recent MFA sign-in. All sessions will be signed out after
                      saving.
                    </p>
                    <label>
                      Current Password
                      <input
                        type="password"
                        autoComplete="current-password"
                        disabled={profileBusy}
                        value={profilePassword}
                        onChange={(event) =>
                          setProfilePassword(event.target.value)
                        }
                      />
                    </label>
                  </>
                )}
                {error && (
                  <p className="ops-error" role="alert">
                    {error}
                  </p>
                )}
                <button
                  className="ops-primary"
                  disabled={profileBusy || !currentUser}
                >
                  {profileBusy ? 'Saving…' : 'Save Changes'}
                </button>
                <button
                  type="button"
                  disabled={profileBusy || !currentUser}
                  onClick={() => {
                    setProfile({
                      username: currentUser?.username ?? '',
                      display_name: currentUser?.display_name ?? '',
                    });
                    setProfilePassword('');
                    setError('');
                  }}
                >
                  Cancel profile changes
                </button>
              </form>
            </div>
          )}
          {selectedAccountSection === 'password' && (
            <div {...accountTabs.panelProps}>
              <h3>Change Password</h3>
              <p>
                A successful change revokes every active session, including this
                one.
              </p>
              <form
                onSubmit={passwordChange}
                noValidate
                aria-busy={passwordBusy}
              >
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
                    disabled={passwordBusy}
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
                    disabled={passwordBusy}
                    value={password.next}
                    onChange={(event) =>
                      setPassword({ ...password, next: event.target.value })
                    }
                  />
                </label>
                <small>
                  {accountPasswordPolicy
                    ? passwordRequirements(accountPasswordPolicy)
                    : passwordPolicyError
                      ? 'Password requirements are unavailable. Retry before changing your password.'
                      : 'Loading password requirements…'}
                </small>
                {passwordPolicyError && (
                  <button
                    type="button"
                    onClick={() => {
                      setError('');
                      setPasswordPolicyAttempt((value) => value + 1);
                    }}
                  >
                    Retry password requirements
                  </button>
                )}
                <label>
                  Confirm New Password
                  <input
                    type="password"
                    autoComplete="new-password"
                    disabled={passwordBusy}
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
                <button
                  className="ops-primary"
                  disabled={passwordBusy || !accountPasswordPolicy}
                >
                  {passwordBusy ? 'Changing password…' : 'Change Password'}
                </button>
                <button
                  type="button"
                  disabled={passwordBusy}
                  onClick={() => {
                    setPassword({ current: '', next: '', confirm: '' });
                    setError('');
                  }}
                >
                  Cancel password changes
                </button>
                {passwordBusy && (
                  <p role="status">Waiting for password change confirmation…</p>
                )}
              </form>
            </div>
          )}
          {selectedAccountSection === 'security' && (
            <div {...accountTabs.panelProps}>
              <h3>Security / 2FA</h3>
              <div className="account-security-overview">
                <p>
                  Current verification method:{' '}
                  <strong>
                    {currentUser?.two_factor_method === 'webauthn'
                      ? 'Passkey / Security Key'
                      : currentUser?.two_factor_method === 'totp'
                        ? 'Authenticator App'
                        : 'Not configured'}
                  </strong>
                </p>
                <p>
                  {currentUser?.two_factor_required
                    ? 'Two-factor authentication is required for this account.'
                    : 'Review your authenticator settings and recovery options.'}
                </p>
              </div>
              <PasskeySecurity
                method={currentUser?.two_factor_method}
                onSessionsRevoked={onSessionsRevoked}
              />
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
        aria-labelledby="administration-dialog-title"
        aria-describedby={
          dialog && !['create', 'edit', 'activity'].includes(dialog.kind)
            ? 'administration-dialog-description'
            : undefined
        }
        onClose={() => setDialog(null)}
      >
        {dialog?.kind === 'create' || dialog?.kind === 'edit' ? (
          <form className="product-form" onSubmit={saveUser} noValidate>
            <h2 id="administration-dialog-title">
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
                  aria-label="Role"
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
                {dialog.kind === 'edit' && dialog.user.roles.length > 1 && (
                  <small>
                    Existing multiple roles are preserved unless you select a
                    role this account does not already have.
                  </small>
                )}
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
                    {passwordRequirements(
                      roles.find((role) => role.id === draft.role_id)
                        ?.password_policy,
                    )}{' '}
                    Share it through an approved out-of-band process. The user
                    must change it at first sign-in.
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
              <button
                type="button"
                disabled={userBusy}
                onClick={() => setDialog(null)}
              >
                Cancel
              </button>
              <button className="ops-primary" disabled={userBusy}>
                {userBusy ? 'Saving...' : 'Save User'}
              </button>
            </div>
          </form>
        ) : dialog?.kind === 'departments' ? (
          <form className="product-form" onSubmit={saveDepartmentAccess}>
            <h2 id="administration-dialog-title">
              Department access for {dialog.user.display_name}
            </h2>
            <p id="administration-dialog-description">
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
            <h2 id="administration-dialog-title">
              Reset {dialog.user.display_name}’s password
            </h2>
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
            <small>{passwordRequirements(dialog.user.password_policy)}</small>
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
            <p id="administration-dialog-description">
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
            <h2 id="administration-dialog-title">
              {dialog.user.display_name} account activity
            </h2>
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
            <h2 id="administration-dialog-title">
              {dialog.kind === 'delete'
                ? 'Delete account?'
                : dialog.kind === 'reset2fa'
                  ? 'Reset two-factor authentication?'
                  : dialog.kind === 'disable2fa'
                    ? 'Disable enrolled factor?'
                    : 'Force password change?'}
            </h2>
            <p id="administration-dialog-description">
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
