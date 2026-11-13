import { useEffect, useMemo, useRef, useState, type Ref } from 'react';
import {
  getOperationalDepartments,
  mapApiDepartment,
} from '../data/operational';
import {
  api,
  apiErrorMessage,
  type ApiCategory,
  type ApiRule,
  type AdminUser,
} from '../lib/api/client';
import MonitoringPage from './MonitoringPage';
import Skeleton from './Skeleton';
import { useToast } from './Toast';
import './operations.css';

export default function Productivity(props: {
  headingRef: Ref<HTMLHeadingElement>;
  can: (permission: string) => boolean;
  isSuperAdmin: boolean;
  currentUser: AdminUser;
}) {
  const [view, setView] = useState<'analytics' | 'rules'>('analytics');
  return (
    <div>
      <nav
        className="ops-tabs monitoring-productivity-views"
        aria-label="Productivity views"
      >
        <button
          aria-pressed={view === 'analytics'}
          onClick={() => setView('analytics')}
        >
          Observation analytics
        </button>
        <button
          aria-pressed={view === 'rules'}
          onClick={() => setView('rules')}
        >
          Classification rules
        </button>
      </nav>
      {view === 'analytics' ? (
        <MonitoringPage
          page="productivity"
          headingRef={props.headingRef}
          currentUser={props.currentUser}
        />
      ) : (
        <ProductivityRules {...props} />
      )}
    </div>
  );
}

function ProductivityRules({
  headingRef,
  can,
  isSuperAdmin,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  can: (permission: string) => boolean;
  isSuperAdmin: boolean;
}) {
  const [departments, setDepartments] = useState(() =>
    getOperationalDepartments().filter((item) => item.status === 'Active'),
  );
  const [scope, setScope] = useState('organization');
  const [categories, setCategories] = useState<ApiCategory[]>([]);
  const [organizationRules, setOrganizationRules] = useState<ApiRule[]>([]);
  const [scopeRules, setScopeRules] = useState<ApiRule[]>([]);
  const [query, setQuery] = useState('');
  const [classification, setClassification] = useState('all');
  const [changedOnly, setChangedOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState('');
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const canReadDepartments = can('departments:view');
  const departmentRead = useRef<{
    allowed: boolean;
    attempt: number;
    promise: ReturnType<typeof api.departments>;
  } | null>(null);
  const notify = useToast();
  const canConfigure =
    can('productivity:configure') && (scope !== 'organization' || isSuperAdmin);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setError('');
    if (
      !departmentRead.current ||
      departmentRead.current.allowed !== canReadDepartments ||
      departmentRead.current.attempt !== attempt
    ) {
      departmentRead.current = {
        allowed: canReadDepartments,
        attempt,
        promise: canReadDepartments ? api.departments() : Promise.resolve([]),
      };
    }
    Promise.all([
      api.categories(),
      api.rules(),
      scope === 'organization' ? Promise.resolve([]) : api.rules(scope),
      departmentRead.current.promise,
    ])
      .then(
        ([
          categoryRecords,
          defaultRules,
          departmentRules,
          departmentRecords,
        ]) => {
          if (!current) return;
          setCategories(categoryRecords);
          setDepartments(
            departmentRecords
              .filter((item) => item.status === 'active')
              .map(mapApiDepartment),
          );
          setOrganizationRules(defaultRules);
          setScopeRules(
            scope === 'organization' ? defaultRules : departmentRules,
          );
        },
      )
      .catch(
        (requestError) => current && setError(apiErrorMessage(requestError)),
      )
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [scope, canReadDepartments, attempt]);

  function explicitRule(categoryId: string) {
    return scopeRules.find((item) => item.category_id === categoryId);
  }

  function effectiveRule(categoryId: string) {
    const explicit = explicitRule(categoryId);
    if (explicit)
      return {
        classification: explicit.classification,
        source:
          scope === 'organization'
            ? 'Organization explicit'
            : 'Department override',
      };
    const inherited = organizationRules.find(
      (item) => item.category_id === categoryId,
    );
    if (scope !== 'organization' && inherited)
      return {
        classification: inherited.classification,
        source: 'Inherited from organization',
      };
    return {
      classification: 'neutral' as const,
      source: 'Neutral system default',
    };
  }

  const visible = useMemo(
    () =>
      categories.filter((category) => {
        const rule = scopeRules.find(
          (item) => item.category_id === category.id,
        );
        const inherited = organizationRules.find(
          (item) => item.category_id === category.id,
        );
        const effective =
          rule?.classification ??
          (scope === 'organization' ? undefined : inherited?.classification) ??
          'neutral';
        return (
          category.label.toLowerCase().includes(query.toLowerCase()) &&
          (!changedOnly || Boolean(rule)) &&
          (classification === 'all' || effective === classification)
        );
      }),
    [
      categories,
      changedOnly,
      classification,
      organizationRules,
      query,
      scope,
      scopeRules,
    ],
  );

  async function classify(
    category: ApiCategory,
    value: ApiRule['classification'],
  ) {
    if (!canConfigure) return;
    setSaving(category.id);
    setError('');
    try {
      const saved = await api.saveRule(
        category.id,
        value,
        scope === 'organization' ? null : scope,
      );
      setScopeRules((items) => [
        ...items.filter((item) => item.category_id !== category.id),
        saved,
      ]);
      if (scope === 'organization') {
        setOrganizationRules((items) => [
          ...items.filter((item) => item.category_id !== category.id),
          saved,
        ]);
      }
      notify(`${category.label} saved as ${value} for this scope.`);
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setSaving('');
    }
  }

  async function reset(category: ApiCategory) {
    if (!canConfigure) return;
    setSaving(category.id);
    try {
      await api.deleteRule(
        category.id,
        scope === 'organization' ? null : scope,
      );
      setScopeRules((items) =>
        items.filter((item) => item.category_id !== category.id),
      );
      if (scope === 'organization')
        setOrganizationRules((items) =>
          items.filter((item) => item.category_id !== category.id),
        );
      notify(
        scope === 'organization'
          ? 'Organization rule reset to neutral.'
          : 'Department override removed; organization default now applies.',
      );
    } catch (requestError) {
      setError(apiErrorMessage(requestError));
    } finally {
      setSaving('');
    }
  }

  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">ANALYTICS / PRODUCTIVITY RULES</p>
          <h1 ref={headingRef} tabIndex={-1}>
            Productivity
          </h1>
          <p className="page__description">
            Categorize application and domain activity transparently. These
            rules describe usage context and never create an objective employee
            score.
          </p>
        </div>
      </div>
      <section className="ops-panel">
        <div className="ops-filters">
          <label>
            Rule scope
            <select
              value={scope}
              onChange={(event) => setScope(event.target.value)}
            >
              <option value="organization">Organization Default</option>
              {departments.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Search categories
            <input
              type="search"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search the category catalog"
            />
          </label>
          <label>
            Classification
            <select
              value={classification}
              onChange={(event) => setClassification(event.target.value)}
            >
              <option value="all">All classifications</option>
              <option value="productive">Productive</option>
              <option value="neutral">Neutral</option>
              <option value="unproductive">Unproductive</option>
            </select>
          </label>
          <label className="ops-check">
            <input
              type="checkbox"
              checked={changedOnly}
              onChange={(event) => setChangedOnly(event.target.checked)}
            />
            Explicit rules only
          </label>
        </div>
        <div className="product-callout">
          <strong>Resolution order</strong>
          <p>
            Department explicit rule → organization default → neutral.
            Domain-level rules may later use authorized context metadata, such
            as a normalized training category, without collecting page content.
          </p>
        </div>
        {error && (
          <div className="ops-error" role="alert">
            <p>{error}</p>
            <button
              type="button"
              onClick={() => setAttempt((value) => value + 1)}
            >
              Retry classification data
            </button>
          </div>
        )}
        {loading ? (
          <Skeleton lines={8} />
        ) : visible.length ? (
          <div className="ops-table">
            <table>
              <thead>
                <tr>
                  <th>Category</th>
                  <th>Purpose</th>
                  <th>Effective Classification</th>
                  <th>Rule Source</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((category) => {
                  const explicit = explicitRule(category.id);
                  const effective = effectiveRule(category.id);
                  return (
                    <tr key={category.id}>
                      <th>
                        {category.label}
                        <small>{category.key}</small>
                      </th>
                      <td>{category.description}</td>
                      <td>
                        <select
                          aria-label={`Classify ${category.label}`}
                          value={effective.classification}
                          disabled={saving === category.id || !canConfigure}
                          onChange={(event) =>
                            void classify(
                              category,
                              event.target.value as ApiRule['classification'],
                            )
                          }
                        >
                          <option value="productive">Productive</option>
                          <option value="neutral">Neutral</option>
                          <option value="unproductive">Unproductive</option>
                        </select>
                      </td>
                      <td>
                        <span
                          className={
                            explicit
                              ? 'ops-badge ops-badge--success'
                              : 'ops-badge'
                          }
                        >
                          {effective.source}
                        </span>
                      </td>
                      <td>
                        <button
                          type="button"
                          disabled={
                            !explicit || saving === category.id || !canConfigure
                          }
                          onClick={() => void reset(category)}
                        >
                          Reset{' '}
                          {scope === 'organization'
                            ? 'to neutral'
                            : 'to default'}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="ops-empty ops-empty--flat">
            <h2>No categories match these filters.</h2>
          </div>
        )}
      </section>
    </div>
  );
}
