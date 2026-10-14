import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
  type Ref,
} from 'react';
import { getOperationalDepartments } from '../data/operational';
import { api, apiErrorMessage, type ApiPolicy } from '../lib/api/client';
import Skeleton from './Skeleton';
import { useToast } from './Toast';
import './operations.css';

type Draft = {
  id?: string;
  name: string;
  description: string;
  policy_type: ApiPolicy['policy_type'];
  target: string;
  action: ApiPolicy['action'];
  scope_type: ApiPolicy['scope_type'];
  department_id: string;
  alert_enabled: boolean;
  notification_enabled: boolean;
  is_active: boolean;
};

const blank: Draft = {
  name: '',
  description: '',
  policy_type: 'domain',
  target: '',
  action: 'monitor',
  scope_type: 'organization',
  department_id: '',
  alert_enabled: false,
  notification_enabled: false,
  is_active: true,
};

function toDraft(policy: ApiPolicy): Draft {
  return {
    id: policy.id,
    name: policy.name,
    description: policy.description,
    policy_type: policy.policy_type,
    target: policy.target ?? '',
    action: policy.action,
    scope_type: policy.scope_type,
    department_id: policy.department_id ?? '',
    alert_enabled: policy.alert_enabled,
    notification_enabled: policy.notification_enabled,
    is_active: policy.is_active,
  };
}

export default function Policies({
  headingRef,
  can,
  isSuperAdmin,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  can: (permission: string) => boolean;
  isSuperAdmin: boolean;
}) {
  const [records, setRecords] = useState<ApiPolicy[]>([]);
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');
  const [scopeFilter, setScopeFilter] = useState('all');
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<ApiPolicy | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const deleteRef = useRef<HTMLDialogElement>(null);
  const notify = useToast();
  const departments = getOperationalDepartments().filter(
    (item) => item.status === 'Active',
  );

  useEffect(() => {
    let current = true;
    api
      .policies()
      .then((items) => current && setRecords(items))
      .catch(
        (requestError) => current && setError(apiErrorMessage(requestError)),
      )
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, []);

  useEffect(() => {
    if (draft && !dialogRef.current?.open) dialogRef.current?.showModal();
    if (!draft && dialogRef.current?.open) dialogRef.current.close();
  }, [draft]);

  useEffect(() => {
    if (deleteTarget && !deleteRef.current?.open)
      deleteRef.current?.showModal();
    if (!deleteTarget && deleteRef.current?.open) deleteRef.current.close();
  }, [deleteTarget]);

  const visible = useMemo(
    () =>
      records.filter((item) => {
        const matchesQuery = [
          item.name,
          item.target,
          item.policy_type,
          item.department_name,
        ]
          .join(' ')
          .toLowerCase()
          .includes(query.toLowerCase());
        const matchesStatus =
          statusFilter === 'all' ||
          (statusFilter === 'enabled' ? item.is_active : !item.is_active);
        const matchesScope =
          scopeFilter === 'all' || item.scope_type === scopeFilter;
        return matchesQuery && matchesStatus && matchesScope;
      }),
    [query, records, scopeFilter, statusFilter],
  );

  function payload(value: Draft) {
    return {
      name: value.name.trim(),
      description: value.description.trim(),
      policy_type: value.policy_type,
      target: value.target.trim() || null,
      action: value.action,
      scope_type: value.scope_type,
      department_id:
        value.scope_type === 'department' ? value.department_id : null,
      alert_enabled: value.alert_enabled,
      notification_enabled: value.notification_enabled,
      is_active: value.is_active,
      created_by_user_id: null,
    };
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!draft || !can(draft.id ? 'policies:edit' : 'policies:create')) return;
    if (!isSuperAdmin && draft.scope_type === 'organization') {
      setError('Organization policies require Super Admin.');
      return;
    }
    if (draft.name.trim().length < 3) {
      setError('Enter a policy name of at least three characters.');
      return;
    }
    if (
      draft.policy_type === 'domain' &&
      !/^(?!-)[a-z0-9-]+(\.[a-z0-9-]+)+$/i.test(draft.target.trim())
    ) {
      setError('Enter a domain only, without a URL path.');
      return;
    }
    if (draft.scope_type === 'department' && !draft.department_id) {
      setError('Choose an active department.');
      return;
    }
    setSaving(true);
    setError('');
    try {
      const saved = draft.id
        ? await api.updatePolicy(draft.id, payload(draft))
        : await api.createPolicy(payload(draft));
      setRecords((items) =>
        items.some((item) => item.id === saved.id)
          ? items.map((item) => (item.id === saved.id ? saved : item))
          : [saved, ...items],
      );
      setDraft(null);
      notify(
        'Policy configuration saved and audited. Endpoint enforcement remains unavailable.',
      );
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setSaving(false);
    }
  }

  async function toggle(policy: ApiPolicy) {
    if (!can('policies:edit')) return;
    try {
      const saved = await api.updatePolicy(policy.id, {
        ...policy,
        is_active: !policy.is_active,
      });
      setRecords((items) =>
        items.map((item) => (item.id === saved.id ? saved : item)),
      );
      notify(saved.is_active ? 'Policy enabled.' : 'Policy disabled.');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }

  async function remove() {
    if (!deleteTarget || !can('policies:delete')) return;
    try {
      await api.deletePolicy(deleteTarget.id);
      setRecords((items) =>
        items.filter((item) => item.id !== deleteTarget.id),
      );
      setDeleteTarget(null);
      notify('Policy deleted and the action was audited.');
    } catch (requestError) {
      notify(apiErrorMessage(requestError), 'error');
    }
  }

  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">GOVERNANCE / POLICIES</p>
          <h1 ref={headingRef} tabIndex={-1}>
            Policies
          </h1>
          <p className="page__description">
            Configure transparent monitoring and alert rules by organization or
            department. Endpoint blocking remains unavailable until an approved
            agent exists.
          </p>
        </div>
        <button
          className="ops-primary"
          type="button"
          disabled={
            !can('policies:create') || (!isSuperAdmin && !departments.length)
          }
          onClick={() => {
            if (!can('policies:create')) return;
            setDraft(
              isSuperAdmin
                ? { ...blank }
                : { ...blank, scope_type: 'department' },
            );
            setError('');
          }}
        >
          Create Policy
        </button>
      </div>
      <section className="ops-panel">
        <div className="ops-filters">
          <label>
            Search policies
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Name, target, type, department"
            />
          </label>
          <label>
            Status
            <select
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
            >
              <option value="all">All statuses</option>
              <option value="enabled">Enabled</option>
              <option value="disabled">Disabled</option>
            </select>
          </label>
          <label>
            Scope
            <select
              value={scopeFilter}
              onChange={(event) => setScopeFilter(event.target.value)}
            >
              <option value="all">All scopes</option>
              <option value="organization">Organization</option>
              <option value="department">Department</option>
            </select>
          </label>
        </div>
        {error && !draft && (
          <p className="ops-error" role="alert">
            {error}
          </p>
        )}
        {loading ? (
          <Skeleton lines={5} />
        ) : visible.length ? (
          <div className="ops-table">
            <table>
              <thead>
                <tr>
                  <th>Policy</th>
                  <th>Type / Target</th>
                  <th>Action</th>
                  <th>Scope</th>
                  <th>Status</th>
                  <th>Enforcement</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((item) => (
                  <tr key={item.id}>
                    <th>
                      <strong>{item.name}</strong>
                      <small>{item.description || 'No description'}</small>
                    </th>
                    <td>
                      {item.policy_type.replace('_', ' ')}
                      <small>{item.target || 'No target required'}</small>
                    </td>
                    <td>{item.action}</td>
                    <td>{item.department_name ?? 'All managed devices'}</td>
                    <td>
                      <span
                        className={
                          item.is_active
                            ? 'ops-badge ops-badge--success'
                            : 'ops-badge'
                        }
                      >
                        {item.is_active ? 'Enabled' : 'Disabled'}
                      </span>
                    </td>
                    <td>Configuration only</td>
                    <td>
                      <div className="ops-actions">
                        <button
                          type="button"
                          disabled={!can('policies:edit')}
                          onClick={() => {
                            if (!can('policies:edit')) return;
                            setDraft(toDraft(item));
                            setError('');
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          disabled={!can('policies:edit')}
                          onClick={() => void toggle(item)}
                        >
                          {item.is_active ? 'Disable' : 'Enable'}
                        </button>
                        <button
                          type="button"
                          className="ops-danger"
                          disabled={!can('policies:delete')}
                          onClick={() => setDeleteTarget(item)}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="ops-empty ops-empty--flat">
            <h2>
              {records.length
                ? 'No policies match these filters.'
                : 'No policies configured.'}
            </h2>
            <p>
              Create a policy to define future monitoring scope and alert
              behavior.
            </p>
          </div>
        )}
      </section>
      <dialog
        ref={dialogRef}
        className="ops-dialog ops-dialog--wide"
        aria-label="Policy editor"
        onClose={() => setDraft(null)}
      >
        {draft && (
          <form onSubmit={save} noValidate>
            <h2>{draft.id ? 'Edit Policy' : 'Create Policy'}</h2>
            <p>
              Configuration is persisted and audited. Block does not currently
              restrict endpoints.
            </p>
            <label>
              Policy Name
              <input
                value={draft.name}
                onChange={(event) =>
                  setDraft({ ...draft, name: event.target.value })
                }
                maxLength={160}
              />
            </label>
            <label>
              Description
              <textarea
                value={draft.description}
                onChange={(event) =>
                  setDraft({ ...draft, description: event.target.value })
                }
                rows={3}
                maxLength={1000}
              />
            </label>
            <div className="product-form__grid">
              <label>
                Policy Type
                <select
                  value={draft.policy_type}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      policy_type: event.target.value as Draft['policy_type'],
                    })
                  }
                >
                  <option value="domain">Website / Domain</option>
                  <option value="application">Application</option>
                  <option value="usb">USB</option>
                  <option value="attendance">Attendance</option>
                  <option value="device_status">Device Status</option>
                </select>
              </label>
              <label>
                Action
                <select
                  value={draft.action}
                  onChange={(event) =>
                    setDraft({
                      ...draft,
                      action: event.target.value as Draft['action'],
                    })
                  }
                >
                  <option value="monitor">Monitor</option>
                  <option value="alert">Alert</option>
                  <option value="block">Block (future agent)</option>
                </select>
              </label>
            </div>
            {(draft.policy_type === 'domain' ||
              draft.policy_type === 'application') && (
              <label>
                {draft.policy_type === 'domain'
                  ? 'Domain'
                  : 'Application target'}
                <input
                  value={draft.target}
                  onChange={(event) =>
                    setDraft({ ...draft, target: event.target.value })
                  }
                  placeholder={
                    draft.policy_type === 'domain'
                      ? 'domain.tld'
                      : 'Application identity'
                  }
                />
              </label>
            )}
            <label>
              Scope
              <select
                value={draft.scope_type}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    scope_type: event.target.value as Draft['scope_type'],
                    department_id: '',
                  })
                }
              >
                {isSuperAdmin && (
                  <option value="organization">
                    Organization / All Managed Devices
                  </option>
                )}
                <option value="department">Department</option>
              </select>
            </label>
            {draft.scope_type === 'department' && (
              <label>
                Department
                <select
                  value={draft.department_id}
                  onChange={(event) =>
                    setDraft({ ...draft, department_id: event.target.value })
                  }
                >
                  <option value="">Select department</option>
                  {departments.map((item) => (
                    <option value={item.id} key={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label className="ops-check">
              <input
                type="checkbox"
                checked={draft.alert_enabled}
                onChange={(event) =>
                  setDraft({ ...draft, alert_enabled: event.target.checked })
                }
              />
              Create an alert when triggered
            </label>
            <label className="ops-check">
              <input
                type="checkbox"
                checked={draft.notification_enabled}
                onChange={(event) =>
                  setDraft({
                    ...draft,
                    notification_enabled: event.target.checked,
                  })
                }
              />
              Send configured notification
            </label>
            <label className="ops-check">
              <input
                type="checkbox"
                checked={draft.is_active}
                onChange={(event) =>
                  setDraft({ ...draft, is_active: event.target.checked })
                }
              />
              Policy enabled
            </label>
            {error && (
              <p className="ops-error" role="alert">
                {error}
              </p>
            )}
            <div className="ops-actions">
              <button type="button" onClick={() => setDraft(null)}>
                Cancel
              </button>
              <button
                className="ops-primary"
                disabled={
                  saving || !can(draft.id ? 'policies:edit' : 'policies:create')
                }
              >
                {saving ? 'Saving…' : 'Save Policy'}
              </button>
            </div>
          </form>
        )}
      </dialog>
      <dialog
        ref={deleteRef}
        className="ops-dialog"
        aria-label="Delete policy confirmation"
        onClose={() => setDeleteTarget(null)}
      >
        {deleteTarget && (
          <div>
            <h2>Delete {deleteTarget.name}?</h2>
            <p>
              This removes the saved configuration and records an audit event.
            </p>
            <div className="ops-actions">
              <button onClick={() => setDeleteTarget(null)}>Cancel</button>
              <button
                className="ops-danger"
                disabled={!can('policies:delete')}
                onClick={() => void remove()}
              >
                Delete Policy
              </button>
            </div>
          </div>
        )}
      </dialog>
    </div>
  );
}
