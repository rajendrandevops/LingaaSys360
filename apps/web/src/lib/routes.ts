/** A malformed bookmarked URL must not crash the application shell. */
export function decodeRouteSegment(value: string | undefined): string | null {
  if (!value) return null;
  try {
    return decodeURIComponent(value);
  } catch {
    return null;
  }
}

export function employeeRoute(hash: string) {
  const [path, search = ''] = hash.replace(/^#\/?/, '').split('?');
  const segments = path.split('/');
  if (segments[0] !== 'employees')
    return { id: null, tab: undefined, department: null };
  const query = new URLSearchParams(search);
  return {
    id:
      segments.length > 1
        ? decodeRouteSegment(segments[1])
        : query.get('employee'),
    tab:
      segments.length > 2
        ? (decodeRouteSegment(segments[2]) ?? undefined)
        : undefined,
    department: query.get('department'),
  };
}

export function employeeDetailHash(
  employeeId: string,
  tab: string | null,
  departmentId: string | null = null,
  deviceId: string | null = null,
) {
  const params = new URLSearchParams();
  if (departmentId) params.set('department', departmentId);
  if (deviceId) params.set('device', deviceId);
  const query = params.size ? `?${params}` : '';
  if (tab)
    return `#/employees/${encodeURIComponent(employeeId)}/${encodeURIComponent(tab)}${query}`;
  return `#/employees/${encodeURIComponent(employeeId)}${query}`;
}

/** Carry the selected employee into a global module; never use a display name as identity. */
export function employeeModuleHash(
  module: string,
  employeeId: string,
  deviceId?: string,
) {
  const params = new URLSearchParams({ employee: employeeId });
  if (deviceId) params.set('device', deviceId);
  return `#/${encodeURIComponent(module)}?${params.toString()}`;
}

/** Employee profile tabs belong to the global Employees navigation item. */
export function primaryNavPage(hash: string): string {
  const path = hash.replace(/^#\/?/, '').split('?')[0];
  return path.split('/')[0] || 'dashboard';
}

/** A remembered route may be restored only within the newly signed-in user's scope. */
export function canRestoreAuthorizedRoute(
  hash: string,
  user: { is_super_admin: boolean; permissions: string[] },
  canAccessPage: (page: string) => boolean,
) {
  const page = primaryNavPage(hash);
  if (!canAccessPage(page)) return false;
  if (page !== 'employees') return true;
  const tab = employeeRoute(hash).tab;
  const tabPermissions: Record<string, string> = {
    'live-view': 'devices:view',
    screenshots: 'screenshots:view',
    activity: 'activity:view',
    'apps-urls': 'apps_urls:view',
    attendance: 'attendance:view',
    alerts: 'alerts:view',
    agent: 'agents:view',
    history: 'devices:view',
    productivity: 'productivity:view',
  };
  if (!tab || tab === 'overview') return true;
  if (tab === 'usb-events') return user.is_super_admin;
  const permission = tabPermissions[tab];
  return Boolean(
    permission &&
    (user.is_super_admin || user.permissions.includes(permission)),
  );
}

/** Legacy department Settings links become Overview without losing context. */
export function canonicalDepartmentHash(hash: string): string {
  const [path, search = ''] = hash.split('?');
  if (path !== '#/departments') return hash;
  const params = new URLSearchParams(search);
  const employee = params.get('employee');
  if (params.get('section') === 'employees' && employee) {
    return employeeDetailHash(employee, null, params.get('department'));
  }
  if (params.get('section') !== 'settings') return hash;
  params.set('section', 'overview');
  return `#/departments?${params.toString()}`;
}

// Store only a local route, never authentication material.
export function rememberRoute(
  hash: string,
  reason: 'deep-link' | 'expired' = 'expired',
) {
  if (
    /^#\/(?!login(?:[?/]|$)|verify(?:[?/]|$))[a-z][a-z0-9-]*(?:[/?].*)?$/.test(
      hash,
    )
  ) {
    window.sessionStorage.setItem('lingaasys-return-route', hash);
    window.sessionStorage.setItem(
      'lingaasys-return-intent',
      JSON.stringify({ route: hash, reason, createdAt: Date.now() }),
    );
  }
}
export function clearReturnRoute() {
  window.sessionStorage.removeItem('lingaasys-return-route');
  window.sessionStorage.removeItem('lingaasys-return-intent');
}
export function restoredRoute(
  canRestore: (route: string) => boolean = () => true,
) {
  const route = window.sessionStorage.getItem('lingaasys-return-route');
  const rawIntent = window.sessionStorage.getItem('lingaasys-return-intent');
  clearReturnRoute();
  let intentional = false;
  try {
    const intent: unknown = JSON.parse(rawIntent ?? 'null');
    if (
      intent &&
      typeof intent === 'object' &&
      'route' in intent &&
      'reason' in intent &&
      'createdAt' in intent
    ) {
      intentional =
        intent.route === route &&
        ['deep-link', 'expired'].includes(String(intent.reason)) &&
        typeof intent.createdAt === 'number' &&
        Date.now() >= intent.createdAt &&
        Date.now() - intent.createdAt <= 15 * 60 * 1000;
    }
  } catch {
    /* Invalid navigation metadata is never a login destination. */
  }
  return route &&
    intentional &&
    /^#\/(?!login(?:[?/]|$)|verify(?:[?/]|$))[a-z][a-z0-9-]*(?:[/?].*)?$/.test(
      route,
    ) &&
    canRestore(route)
    ? route
    : '#/dashboard';
}
export type AccountSection = 'profile' | 'password' | 'security';
export function accountSection(hash: string): AccountSection {
  if (hash.split('?')[0] !== '#/account') return 'profile';
  const section = new URLSearchParams(hash.split('?')[1] ?? '').get('section');
  return section === 'password' || section === 'security' ? section : 'profile';
}
