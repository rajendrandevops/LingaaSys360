import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import AuthPreview from './components/AuthPreview';
import GlobalSearch from './components/GlobalSearch';
import Skeleton from './components/Skeleton';
import { canPerform } from './lib/settings';
import { bindAccountMenuDismissal } from './lib/account-menu';
import {
  canonicalDepartmentHash,
  canRestoreAuthorizedRoute,
  clearReturnRoute,
  employeeRoute,
  primaryNavPage,
  rememberRoute,
  restoredRoute,
} from './lib/routes';
import { watchSession } from './lib/session';

const Dashboard = lazy(() => import('./components/Dashboard'));
const Departments = lazy(() => import('./components/Departments'));
const Devices = lazy(() => import('./components/Devices'));
const Employees = lazy(() => import('./components/Employees'));
const MonitoringPage = lazy(() => import('./components/MonitoringPage'));
const Policies = lazy(() => import('./components/Policies'));
const Productivity = lazy(() => import('./components/Productivity'));
const Settings = lazy(() => import('./components/Settings'));
const AdministrationPage = lazy(
  () => import('./components/AdministrationPage'),
);
const EmployeeDetail = lazy(() => import('./components/EmployeeDetail'));
import { BrandMark, Icon } from './components/ui';
import {
  clearOperationalData,
  hydrateOperationalData,
} from './data/operational';
import {
  api,
  addAuthExpiredListener,
  apiErrorMessage,
  assetUrl,
  clearAccessToken,
  type AdminUser,
} from './lib/api/client';
import { navigation, pages, type PageId } from './navigation';
const pagePermissions: Partial<Record<PageId, string>> = {
  dashboard: 'dashboard:view',
  departments: 'departments:view',
  employees: 'employees:view',
  devices: 'devices:view',
  activity: 'activity:view',
  screenshots: 'screenshots:view',
  'apps-urls': 'apps_urls:view',
  'usb-events': 'usb_events:view',
  attendance: 'attendance:view',
  productivity: 'productivity:view',
  alerts: 'alerts:view',
  policies: 'policies:view',
  reports: 'reports:view',
  'user-management': 'users:view',
  'roles-permissions': 'roles:view',
  'agent-management': 'agents:view',
  'audit-logs': 'audit_logs:view',
};
/* Pages that must never fall back to an ordinary role permission. Each entry
 * is granted only to the root Super Admin account, independent of the
 * `usb_events:*` catalog keys, which are retained for future policy work. */
const superAdminOnlyPages: ReadonlySet<PageId> = new Set<PageId>([
  'usb-events',
  'audit-logs',
]);
function canViewPage(page: PageId, user: AdminUser | null) {
  if (!user) return false;
  if (page === 'settings') return true;
  if (page === 'account') return true;
  if (superAdminOnlyPages.has(page)) return user.is_super_admin === true;
  if (page === 'live-view')
    return user.is_super_admin || user.permissions.includes('devices:view');
  const permission = pagePermissions[page];
  return (
    user.is_super_admin || !permission || user.permissions.includes(permission)
  );
}
function canRestoreRoute(hash: string, user: AdminUser) {
  return canRestoreAuthorizedRoute(hash, user, (requested) =>
    Object.hasOwn(pages, requested)
      ? canViewPage(requested as PageId, user)
      : false,
  );
}
function routeFromHash(): PageId {
  const requested = primaryNavPage(window.location.hash);
  return Object.hasOwn(pages, requested) ? (requested as PageId) : 'dashboard';
}
function employeeIdFromHash(): string | null {
  return employeeRoute(window.location.hash).id;
}
function employeeTabFromHash(): string | undefined {
  return employeeRoute(window.location.hash).tab;
}
function authFromHash(): 'login' | 'verify' | null {
  const route = window.location.hash.replace(/^#\/?/, '').split('?')[0];
  return route === 'login' || route === 'verify' ? route : null;
}
export default function App() {
  const [page, setPage] = useState(routeFromHash);
  const [auth, setAuth] = useState(authFromHash);
  const [routeKey, setRouteKey] = useState(window.location.hash);
  const [activeEmployeeId, setActiveEmployeeId] = useState(employeeIdFromHash);
  const [activeEmployeeTab, setActiveEmployeeTab] =
    useState(employeeTabFromHash);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [pinned, setPinned] = useState(
    () => window.localStorage.getItem('lingaasys-sidebar-pinned') === 'true',
  );
  const [expanded, setExpanded] = useState(false);
  const [accountMenuOpen, setAccountMenuOpen] = useState(false);
  const [currentUser, setCurrentUser] = useState<AdminUser | null>(null);
  const [theme, setTheme] = useState<'light' | 'dark'>(() =>
    window.localStorage.getItem('lingaasys-theme') === 'dark'
      ? 'dark'
      : 'light',
  );
  const [logo, setLogo] = useState<string | null>(null);
  const [organizationName, setOrganizationName] = useState('LingaaSys360');
  const [serviceState, setServiceState] = useState<
    'auth' | 'loading' | 'online' | 'error'
  >('loading');
  const [serviceMessage, setServiceMessage] = useState('');
  const [integrationRevision, setIntegrationRevision] = useState(0);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const menuRef = useRef<HTMLButtonElement>(null);
  const accountRef = useRef<HTMLDivElement>(null);
  const accountTriggerRef = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const collapseTimer = useRef<number | null>(null);
  const pointerInsideSidebar = useRef(false);
  const hasNavigated = useRef(false);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    window.localStorage.setItem('lingaasys-theme', theme);
  }, [theme]);
  useEffect(() => {
    window.localStorage.setItem('lingaasys-sidebar-pinned', String(pinned));
  }, [pinned]);
  useEffect(() => {
    let current = true;
    api
      .publicOrganization()
      .then((profile) => {
        if (!current) return;
        setOrganizationName(profile.name);
        setLogo(
          profile.logo_url
            ? assetUrl(profile.logo_url) +
                '?v=' +
                encodeURIComponent(profile.updated_at)
            : null,
        );
      })
      .catch(() => undefined);
    return () => {
      current = false;
    };
  }, []);
  useEffect(() => {
    const onHash = () => {
      const canonical = canonicalDepartmentHash(window.location.hash);
      if (canonical !== window.location.hash) {
        window.history.replaceState(window.history.state, '', canonical);
      }
      hasNavigated.current = true;
      setPage(routeFromHash());
      setAuth(authFromHash());
      setRouteKey(window.location.hash);
      setActiveEmployeeId(employeeIdFromHash());
      setActiveEmployeeTab(employeeTabFromHash());
      setMobileOpen(false);
      setAccountMenuOpen(false);
    };
    if (canonicalDepartmentHash(window.location.hash) !== window.location.hash)
      onHash();
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    // EmployeeDetail focuses its heading after the lazy route has mounted.
    if (hasNavigated.current && !auth && !activeEmployeeId)
      headingRef.current?.focus();
  }, [page, activeEmployeeId, auth]);
  useEffect(() => {
    if (auth === 'verify') return;
    let current = true;
    if (auth === 'login') {
      api
        .me()
        .then((profile) => {
          if (current)
            window.location.hash = restoredRoute((route) =>
              canRestoreRoute(route, profile),
            );
        })
        .catch(() => undefined);
      return () => {
        current = false;
      };
    }
    setServiceState('loading');
    setServiceMessage('Loading persisted records');
    api
      .me()
      .then(async (profile) => {
        if (!current) return profile;
        await hydrateOperationalData(
          profile.permissions,
          profile.is_super_admin,
        );
        return profile;
      })
      .then((profile) => {
        if (!current) return;
        setCurrentUser(profile);
        setServiceState('online');
        setServiceMessage('API connected');
        setIntegrationRevision((value) => value + 1);
      })
      .catch((requestError) => {
        if (!current) return;
        if (
          requestError &&
          typeof requestError === 'object' &&
          'status' in requestError &&
          (requestError as { status?: number }).status === 401
        ) {
          // A fresh browser has no session to expire. The API's 401 only
          // establishes that this initial session restore did not succeed.
          redirectToLogin(
            (requestError as { code?: string }).code === 'signed_out'
              ? 'Signed out'
              : '',
          );
          return;
        }
        clearOperationalData();
        setServiceState('error');
        setServiceMessage(apiErrorMessage(requestError));
        setIntegrationRevision((value) => value + 1);
      });
    return () => {
      current = false;
    };
  }, [auth]);

  useEffect(() => {
    if (!mobileOpen) return;
    const firstLink =
      sidebarRef.current?.querySelector<HTMLAnchorElement>('.nav-link');
    firstLink?.focus();
  }, [mobileOpen]);
  useEffect(() => {
    const unsubscribe = addAuthExpiredListener((event) => {
      redirectToLogin(
        event.reason === 'inactivity'
          ? 'Session expired after inactivity. Sign in again.'
          : event.message || 'Session expired. Sign in again.',
      );
    });
    return () => {
      unsubscribe();
    };
  }, []);

  useEffect(() => {
    if (!currentUser || auth) return;
    return watchSession((message) =>
      redirectToLogin(message, message !== 'Signed out in another tab.'),
    );
  }, [auth, currentUser]);

  useEffect(() => {
    if (!accountMenuOpen) return;
    const container = accountRef.current;
    const trigger = accountTriggerRef.current;
    if (!container || !trigger) return;
    return bindAccountMenuDismissal(container, trigger, () =>
      setAccountMenuOpen(false),
    );
  }, [accountMenuOpen]);
  useEffect(() => {
    const onEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && mobileOpen && !accountMenuOpen) {
        setMobileOpen(false);
        menuRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onEscape);
    return () => window.removeEventListener('keydown', onEscape);
  }, [mobileOpen, accountMenuOpen]);
  function openSidebar() {
    if (collapseTimer.current) window.clearTimeout(collapseTimer.current);
    setExpanded(true);
  }
  function closeSidebar() {
    if (collapseTimer.current) window.clearTimeout(collapseTimer.current);
    if (!pinned)
      collapseTimer.current = window.setTimeout(() => setExpanded(false), 300);
  }
  function redirectToLogin(message = 'Sign in required', preserveRoute = true) {
    if (preserveRoute) rememberRoute(window.location.hash);
    else clearReturnRoute();
    clearAccessToken();
    clearOperationalData();
    setCurrentUser(null);
    setAccountMenuOpen(false);
    setMobileOpen(false);
    setServiceState('auth');
    setServiceMessage(message);
    setIntegrationRevision((value) => value + 1);
    if (window.location.hash !== '#/login') window.location.hash = '#/login';
  }

  async function signOut() {
    clearReturnRoute();
    setAccountMenuOpen(false);
    setMobileOpen(false);
    let message = 'Signed out';
    try {
      await api.logout();
    } catch {
      message =
        'Signed out locally. Server revocation could not be confirmed; the session still expires under the inactivity policy.';
    } finally {
      redirectToLogin(message, false);
    }
  }
  if (auth)
    return (
      <AuthPreview
        screen={auth}
        logo={logo}
        organizationName={organizationName}
        sessionMessage={serviceMessage}
        canRestoreRoute={canRestoreRoute}
      />
    );
  const detail = pages[page];
  const breadcrumbGroup =
    page === 'employees' && activeEmployeeId
      ? 'Organization / Employees'
      : detail.group;
  const breadcrumbLabel =
    page === 'employees' && activeEmployeeId
      ? 'Employee 360'
      : page === 'departments' && window.location.hash.includes('department=')
        ? 'Department Workspace'
        : detail.label;
  const shellClass = `app-shell product-shell${pinned ? ' product-shell--pinned' : ''}${expanded || pinned ? ' product-shell--expanded' : ''}`;
  return (
    <div className={shellClass}>
      <a
        className="skip-link"
        href="#main-content"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById('main-content')?.focus();
        }}
      >
        Skip to content
      </a>
      {mobileOpen && (
        <button
          className="sidebar-scrim"
          type="button"
          aria-label="Close navigation"
          onClick={() => {
            setMobileOpen(false);
            menuRef.current?.focus();
          }}
        />
      )}
      <aside
        ref={sidebarRef}
        className={`sidebar product-sidebar${mobileOpen ? ' sidebar--open' : ''}`}
        id="primary-navigation"
        aria-label="Application navigation"
        onPointerEnter={() => {
          pointerInsideSidebar.current = true;
          openSidebar();
        }}
        onPointerLeave={() => {
          pointerInsideSidebar.current = false;
          closeSidebar();
        }}
        onFocusCapture={openSidebar}
        aria-expanded={expanded || pinned || mobileOpen}
        onBlurCapture={(event) => {
          if (
            !event.currentTarget.contains(event.relatedTarget as Node) &&
            !pointerInsideSidebar.current
          )
            closeSidebar();
        }}
      >
        <div
          className={`sidebar__brand${logo ? ' sidebar__brand--uploaded' : ''}`}
        >
          {logo ? (
            <img
              className="brand-uploaded"
              src={logo}
              alt="LingaaSys360 logo"
            />
          ) : (
            <>
              <BrandMark />
              <span className="brand-name">
                LingaaSys<span>360</span>
              </span>
            </>
          )}
        </div>
        <div className="sidebar-pin-wrap">
          <button
            type="button"
            className="sidebar-pin"
            aria-label={pinned ? 'Unpin sidebar' : 'Pin sidebar open'}
            aria-pressed={pinned}
            title={pinned ? 'Unpin sidebar' : 'Pin sidebar open'}
            onClick={() => {
              if (pinned) {
                setPinned(false);
                if (!pointerInsideSidebar.current) closeSidebar();
              } else {
                if (collapseTimer.current)
                  window.clearTimeout(collapseTimer.current);
                setPinned(true);
                setExpanded(true);
              }
            }}
          >
            {pinned ? '●' : '○'}
            <span>{pinned ? 'Pinned' : 'Pin navigation'}</span>
          </button>
        </div>
        <nav aria-label="Primary navigation" className="sidebar__nav">
          {navigation.map((group) => (
            <div className="nav-group" key={group.label}>
              <p className="nav-group__label">{group.label}</p>
              {group.items
                .filter((id) => canViewPage(id, currentUser))
                .map((id) => {
                  const active = id === page;
                  const href = `#/${id}`;
                  return (
                    <a
                      key={id}
                      className={`nav-link${active ? ' nav-link--active' : ''}`}
                      href={href}
                      title={pages[id].label}
                      aria-current={active ? 'page' : undefined}
                      onClick={() => {
                        setMobileOpen(false);
                        if (!pinned) openSidebar();
                      }}
                    >
                      <Icon name={pages[id].icon} size={19} />
                      <span>{pages[id].label}</span>
                      {active && (
                        <span
                          className="nav-link__indicator"
                          aria-hidden="true"
                        />
                      )}
                    </a>
                  );
                })}
            </div>
          ))}
        </nav>
        <div className="sidebar-account" ref={accountRef}>
          <button
            ref={accountTriggerRef}
            type="button"
            className="sidebar-account__trigger"
            aria-expanded={accountMenuOpen}
            aria-controls="sidebar-account-actions"
            aria-label="Account menu"
            onClick={() => {
              openSidebar();
              setAccountMenuOpen(!accountMenuOpen);
            }}
          >
            <span className="sidebar-account__avatar">
              {(currentUser?.display_name || 'A').slice(0, 1).toUpperCase()}
            </span>
            <span className="sidebar-account__identity">
              <strong>{currentUser?.display_name || 'Account'}</strong>
              <small>
                {currentUser?.is_super_admin
                  ? 'Super Admin'
                  : currentUser?.roles.join(', ') || 'Loading role'}
              </small>
            </span>
          </button>
          {accountMenuOpen && (
            <nav
              id="sidebar-account-actions"
              className="sidebar-account__menu"
              aria-label="Account actions"
            >
              <a href="#/account" onClick={() => setAccountMenuOpen(false)}>
                My Account
              </a>
              <button type="button" onClick={() => void signOut()}>
                Sign Out
              </button>
            </nav>
          )}
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="topbar__leading">
            <button
              ref={menuRef}
              className="icon-button menu-button"
              type="button"
              aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
              aria-expanded={mobileOpen}
              aria-controls="primary-navigation"
              onClick={() => setMobileOpen(!mobileOpen)}
            >
              <Icon name="menu" size={21} />
            </button>
            <div className="breadcrumb" aria-label="Current page">
              <span>{breadcrumbGroup}</span>
              <Icon name="chevron" size={14} />
              <strong>{breadcrumbLabel}</strong>
            </div>
          </div>
          <div className="topbar__trailing">
            {(currentUser?.is_super_admin ||
              currentUser?.permissions.includes('devices:view')) && (
              <GlobalSearch compact />
            )}
            <button
              className="icon-button theme-toggle"
              type="button"
              onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
            >
              {theme === 'light' ? '☾' : '☀'}
            </button>
          </div>
        </header>
        <main className="page product-page" id="main-content" tabIndex={-1}>
          {serviceState === 'loading' && (
            <div className="integration-state">
              <Skeleton lines={2} />
            </div>
          )}
          {serviceState === 'error' && (
            <div
              className="integration-state integration-state--error"
              role="alert"
            >
              {serviceMessage}
              <button
                type="button"
                className="ops-primary"
                onClick={() => window.location.reload()}
              >
                Retry connection
              </button>
            </div>
          )}
          {serviceState === 'online' &&
          currentUser &&
          !canViewPage(page, currentUser) ? (
            <section className="ops-panel" role="alert">
              <h2>Access restricted</h2>
              <p>Your role does not include this page.</p>
            </section>
          ) : serviceState === 'online' && currentUser ? (
            <Suspense
              fallback={
                <section className="ops-panel" aria-label="Loading page">
                  <Skeleton lines={6} />
                </section>
              }
            >
              {page === 'dashboard' ? (
                <Dashboard
                  key={integrationRevision}
                  headingRef={headingRef}
                  canSearch={
                    currentUser.is_super_admin ||
                    currentUser.permissions.includes('devices:view')
                  }
                  canNavigate={(destination) =>
                    canViewPage(destination, currentUser)
                  }
                />
              ) : page === 'departments' ? (
                <Departments
                  key={integrationRevision}
                  headingRef={headingRef}
                  can={(permission) => canPerform(currentUser, permission)}
                />
              ) : page === 'employees' && activeEmployeeId ? (
                <EmployeeDetail
                  key={`employee-${activeEmployeeId}`}
                  employeeId={activeEmployeeId}
                  currentUser={currentUser}
                  headingRef={headingRef}
                  initialTab={activeEmployeeTab}
                />
              ) : page === 'employees' ? (
                <Employees
                  key={integrationRevision}
                  headingRef={headingRef}
                  isSuperAdmin={currentUser.is_super_admin}
                  can={(permission) =>
                    permission === 'devices:edit'
                      ? currentUser.is_super_admin
                      : canPerform(currentUser, permission)
                  }
                />
              ) : page === 'devices' ? (
                <Devices
                  key={integrationRevision}
                  headingRef={headingRef}
                  can={(permission) =>
                    permission === 'devices:edit'
                      ? currentUser.is_super_admin
                      : canPerform(currentUser, permission)
                  }
                />
              ) : page === 'productivity' ? (
                <Productivity
                  key={integrationRevision}
                  headingRef={headingRef}
                  can={(permission) => canPerform(currentUser, permission)}
                  isSuperAdmin={currentUser.is_super_admin}
                />
              ) : page === 'policies' ? (
                <Policies
                  headingRef={headingRef}
                  can={(permission) => canPerform(currentUser, permission)}
                  isSuperAdmin={currentUser.is_super_admin}
                />
              ) : page === 'settings' ? (
                <Settings
                  headingRef={headingRef}
                  currentUser={currentUser}
                  logo={logo}
                  onLogoChange={setLogo}
                  onOrganizationNameChange={setOrganizationName}
                  theme={theme}
                  onThemeChange={setTheme}
                />
              ) : [
                  'user-management',
                  'roles-permissions',
                  'agent-management',
                  'audit-logs',
                  'account',
                ].includes(page) ? (
                <AdministrationPage
                  key={routeKey}
                  page={page}
                  currentUser={currentUser}
                  headingRef={headingRef}
                />
              ) : (
                <MonitoringPage
                  key={routeKey}
                  page={page}
                  headingRef={headingRef}
                />
              )}
            </Suspense>
          ) : null}
        </main>
      </div>
    </div>
  );
}
