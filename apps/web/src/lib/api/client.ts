export type ApiDepartment = {
  id: string;
  name: string;
  code: string | null;
  description: string;
  manager_name: string;
  status: 'active' | 'inactive';
  employee_count: number;
};

export type ApiDevice = {
  id: string;
  device_uid: string;
  hostname: string;
  ip_address: string | null;
  operating_system: string | null;
  agent_version: string | null;
  enrollment_status: 'unassigned' | 'assigned';
  connection_status: 'online' | 'offline' | 'idle';
  first_seen_at: string;
  last_seen_at: string | null;
  employee_id: string | null;
  employee_code: string | null;
  employee_name: string | null;
  department_id: string | null;
};

export type AgentEnrollmentToken = {
  enrollment_token: string;
  expires_at: string;
  warning: string;
};

export type AgentArtifact = {
  id: string;
  platform: 'windows';
  architecture: 'x64' | 'arm64';
  version: string;
  filename: string;
  size: number;
  sha256: string;
  status: 'published';
  created_at: string | null;
  published_at: string | null;
};

export type ApiCategory = {
  id: string;
  key: string;
  label: string;
  description: string;
  is_active: boolean;
};

export type ApiRule = {
  id: string;
  category_id: string;
  category_key: string;
  category_label: string;
  department_id: string | null;
  department_name: string | null;
  classification: 'productive' | 'neutral' | 'unproductive';
};

export type AuthState =
  | 'authenticated'
  | 'password_change_required'
  | 'second_factor_required'
  | 'two_factor_enrollment_required';

export type AuthResult = {
  access_token: string | null;
  authentication_state: AuthState;
  requires_second_factor: boolean;
  pending_token: string | null;
  method: 'totp' | null;
  expires_in_seconds: number;
  recovery_codes?: string[];
};

export type TotpStatus = {
  status: 'not_configured' | 'verification_required' | 'enabled';
  verified_at: string | null;
};

export type TotpCancel = {
  status: 'not_configured' | 'enabled';
};

export type TotpStart = {
  status: 'verification_required';
  issuer: string;
  account_name: string;
  otpauth_uri: string;
};

export type TotpVerify = {
  status: 'enabled';
  recovery_codes: string[];
};

export type TotpDisable = {
  status: 'disabled';
  method: null;
  two_factor_required: false;
};

export type OrganizationProfile = {
  id: string;
  name: string;
  contact_email: string | null;
  timezone: string;
  logo_url: string | null;
  logo_content_type: string | null;
  updated_at: string;
};

export type EmailConfiguration = {
  configured: boolean;
  source: 'server' | 'database';
  host: string;
  port: number;
  security_mode: 'starttls' | 'tls' | 'none';
  sender_address: string;
  sender_display_name: string;
  authentication_configured: boolean;
  password_configured: boolean;
  test_recipient: string | null;
  timeout_seconds: number;
  is_enabled: boolean;
  test_status: 'not_tested' | 'passed' | 'failed';
  last_tested_at: string | null;
};

export type AdminRole = {
  id: string;
  name: string;
  description: string;
  permission_keys: string[];
  user_count: number;
};

export type AdminUser = {
  id: string;
  username: string;
  display_name: string;
  email: string | null;
  email_verified_at: string | null;
  is_super_admin: boolean;
  roles: string[];
  permissions: string[];
  account_status:
    | 'active'
    | 'disabled'
    | 'locked'
    | 'password_change_required'
    | '2fa_enrollment_required';
  last_login_at?: string | null;
  password_change_required: boolean;
  two_factor_required: boolean;
  two_factor_method: 'totp' | null;
};

export type UserActivity = {
  user: AdminUser;
  summary: {
    last_successful_login_at: string | null;
    last_logout_at: string | null;
    active_session_count: number;
    two_factor_method: 'totp' | null;
    two_factor_required: boolean;
    email_verified_at: string | null;
    account_status: AdminUser['account_status'];
  };
  sessions: Array<{
    id: string;
    created_at: string;
    last_activity_at: string;
    expires_at: string;
    revoked_at: string | null;
    status: 'active' | 'expired' | 'revoked';
    source_ip: string | null;
  }>;
  events: Array<Record<string, unknown>>;
};

export type AuditRecord = {
  id: string;
  actor_user_id: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  occurred_at: string;
  source_ip: string | null;
  metadata: Record<string, unknown>;
};

export type ApiPolicy = {
  id: string;
  name: string;
  description: string;
  policy_type:
    'domain' | 'application' | 'usb' | 'attendance' | 'device_status';
  target: string | null;
  action: 'monitor' | 'alert' | 'block';
  scope_type: 'organization' | 'department';
  department_id: string | null;
  department_name: string | null;
  alert_enabled: boolean;
  notification_enabled: boolean;
  is_active: boolean;
  enforcement_status: 'configuration_only';
  created_at: string;
  updated_at: string;
};

export type SearchResult = {
  id: string;
  kind: 'employee' | 'device';
  title: string;
  subtitle: string;
  href: string;
};

export type EmployeeDetailDevice = {
  id: string;
  device_uid: string;
  hostname: string;
  ip_address: string | null;
  operating_system: string | null;
  agent_version: string | null;
  enrollment_status: string;
  connection_status: string;
  first_seen_at: string;
  last_seen_at: string | null;
  assigned_at: string;
  assignment_status: string;
};

export type EmployeeDetail = {
  id: string;
  employee_code: string;
  display_name: string;
  department_id: string | null;
  department_name: string | null;
  department_status: string | null;
  status: string;
  created_at: string;
  updated_at: string;
  assignment: {
    device_id: string;
    device_hostname: string;
    assigned_at: string;
  } | null;
  devices: EmployeeDetailDevice[];
};

type Envelope<T> = { data: T };
type ErrorEnvelope = {
  error?: { code?: string; message?: string; details?: unknown };
};

const API_ROOT =
  import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000/api/v1';
let accessToken: string | null = null;
let pendingToken: string | null = null;
let pendingState: AuthState | null = null;
let pendingMethod: AuthResult['method'] = null;
let sessionTimeoutMs = 15 * 60 * 1000;

type AuthExpiredReason = 'api_401' | 'inactivity' | 'manual';
type AuthExpiredListener = (event: {
  reason: AuthExpiredReason;
  message: string;
}) => void;
const authExpiredListeners = new Set<AuthExpiredListener>();

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code = 'request_failed',
    readonly details?: unknown,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export function hasAccessToken() {
  return Boolean(accessToken);
}

export function pendingAuthentication() {
  return { token: pendingToken, state: pendingState, method: pendingMethod };
}

export function clearAccessToken() {
  accessToken = null;
  pendingToken = null;
  pendingState = null;
  pendingMethod = null;
}

export function getSessionTimeoutMs() {
  return sessionTimeoutMs;
}

export function addAuthExpiredListener(listener: AuthExpiredListener) {
  authExpiredListeners.add(listener);
  return () => authExpiredListeners.delete(listener);
}

function emitAuthExpired(reason: AuthExpiredReason, message: string) {
  for (const listener of authExpiredListeners) listener({ reason, message });
}

export function assetUrl(path: string | null) {
  if (!path) return null;
  return new URL(path, API_ROOT).toString();
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
  let response: Response;
  try {
    response = await fetch(`${API_ROOT}${path}`, { ...init, headers });
  } catch (requestError) {
    if (import.meta.env.DEV)
      console.warn('LingaaSys360 API request failed', requestError);
    throw new ApiError(
      'Service temporarily unavailable. Please try again shortly.',
      0,
      'service_unavailable',
    );
  }
  if (response.status === 204) return undefined as T;
  const body = (await response.json().catch(() => ({}))) as
    Envelope<T> | ErrorEnvelope;
  if (!response.ok) {
    const error = (body as ErrorEnvelope).error;
    if (response.status === 401 && accessToken) {
      clearAccessToken();
      emitAuthExpired(
        'api_401',
        error?.message ?? 'Session is invalid or expired',
      );
    }
    throw new ApiError(
      error?.message ?? 'The request could not be completed.',
      response.status,
      error?.code,
      error?.details,
    );
  }
  return (body as Envelope<T>).data;
}

function acceptAuth(result: AuthResult) {
  if (result.authentication_state === 'authenticated' && result.access_token) {
    accessToken = result.access_token;
    sessionTimeoutMs = Math.max(5, result.expires_in_seconds / 60) * 60 * 1000;
    pendingToken = null;
    pendingState = null;
    pendingMethod = null;
  } else {
    accessToken = null;
    sessionTimeoutMs = Math.max(5, result.expires_in_seconds / 60) * 60 * 1000;
    pendingToken = result.pending_token;
    pendingState = result.authentication_state;
    pendingMethod = result.method;
  }
  return result;
}

export const api = {
  bootstrapStatus: () =>
    request<{ bootstrap_required: boolean }>('/bootstrap/status'),
  publicOrganization: () =>
    request<OrganizationProfile>('/public/organization'),
  bootstrap: (payload: {
    username: string;
    display_name: string;
    email: string | null;
    password: string;
    confirm_password: string;
  }) =>
    request('/bootstrap', { method: 'POST', body: JSON.stringify(payload) }),
  login: (payload: { username: string; password: string }) =>
    request<AuthResult>('/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    }).then(acceptAuth),
  verifyChallenge: (code: string) => {
    if (!pendingToken)
      throw new ApiError(
        'Sign in again to continue.',
        401,
        'challenge_missing',
      );
    return request<AuthResult>('/auth/challenge/verify', {
      method: 'POST',
      body: JSON.stringify({ pending_token: pendingToken, code }),
    }).then(acceptAuth);
  },
  resendChallenge: () => {
    if (!pendingToken)
      throw new ApiError(
        'Sign in again to continue.',
        401,
        'challenge_missing',
      );
    return request<{ resent: boolean; cooldown_seconds: number }>(
      '/auth/challenge/resend',
      {
        method: 'POST',
        body: JSON.stringify({ pending_token: pendingToken }),
      },
    );
  },
  pendingPasswordChange: (newPassword: string, confirmPassword: string) => {
    if (!pendingToken)
      throw new ApiError(
        'Sign in again to continue.',
        401,
        'challenge_missing',
      );
    return request<AuthResult>('/auth/challenge/password', {
      method: 'POST',
      body: JSON.stringify({
        pending_token: pendingToken,
        new_password: newPassword,
        confirm_password: confirmPassword,
      }),
    }).then(acceptAuth);
  },
  startChallengeTotp: () => {
    if (!pendingToken)
      throw new ApiError(
        'Sign in again to continue.',
        401,
        'challenge_missing',
      );
    return request<TotpStart>('/auth/challenge/totp/start', {
      method: 'POST',
      body: JSON.stringify({ pending_token: pendingToken }),
    });
  },
  verifyChallengeTotp: (code: string) => {
    if (!pendingToken)
      throw new ApiError(
        'Sign in again to continue.',
        401,
        'challenge_missing',
      );
    return request<AuthResult>('/auth/challenge/totp/verify', {
      method: 'POST',
      body: JSON.stringify({ pending_token: pendingToken, code }),
    }).then(acceptAuth);
  },
  me: () => request<AdminUser>('/auth/me'),
  logout: async () => {
    try {
      if (accessToken) await request<void>('/auth/logout', { method: 'POST' });
    } finally {
      clearAccessToken();
    }
  },
  recordSessionTimeout: async () => {
    try {
      if (accessToken) {
        await request<void>('/auth/session-timeout', { method: 'POST' });
      }
    } finally {
      clearAccessToken();
      emitAuthExpired('inactivity', 'Session expired due to inactivity.');
    }
  },
  totpStatus: () => request<TotpStatus>('/auth/totp/status'),
  startTotp: () => request<TotpStart>('/auth/totp/start', { method: 'POST' }),
  verifyTotp: (code: string) =>
    request<TotpVerify>('/auth/totp/verify', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
  cancelTotp: () =>
    request<TotpCancel>('/auth/totp/cancel', { method: 'POST' }),
  disableTotp: (code: string) =>
    request<TotpDisable>('/auth/totp/disable', {
      method: 'POST',
      body: JSON.stringify({ code }),
    }),
  twoFactorMethods: () =>
    request<{ totp: boolean }>('/auth/two-factor/methods'),

  changePassword: async (payload: {
    current_password: string;
    new_password: string;
    confirm_password: string;
  }) => {
    const result = await request<{ password_changed: boolean }>(
      '/auth/password',
      {
        method: 'POST',
        body: JSON.stringify(payload),
      },
    );
    clearAccessToken();
    return result;
  },
  organization: () => request<OrganizationProfile>('/settings/organization'),
  saveOrganization: (payload: {
    name: string;
    contact_email: string | null;
    timezone: string;
  }) =>
    request<OrganizationProfile>('/settings/organization', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  uploadLogo: (image: File) => {
    const body = new FormData();
    body.set('image', image);
    return request<OrganizationProfile>('/settings/organization/logo', {
      method: 'POST',
      body,
    });
  },
  deleteLogo: () =>
    request<void>('/settings/organization/logo', { method: 'DELETE' }),
  emailConfiguration: () =>
    request<EmailConfiguration>('/settings/notifications/email'),
  saveEmailConfiguration: (payload: Record<string, unknown>) =>
    request<EmailConfiguration>('/settings/notifications/email', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  testEmailConfiguration: (testRecipient?: string | null) =>
    request<EmailConfiguration>('/settings/notifications/email/test', {
      method: 'POST',
      body: JSON.stringify({ test_recipient: testRecipient || null }),
    }),
  securitySettings: () =>
    request<{
      session_timeout_minutes: number;
      password_expiry_days: number;
    }>('/settings/security'),
  saveSecuritySettings: (
    session_timeout_minutes: number,
    password_expiry_days: number,
  ) =>
    request<{
      session_timeout_minutes: number;
      password_expiry_days: number;
    }>('/settings/security', {
      method: 'PUT',
      body: JSON.stringify({
        session_timeout_minutes,
        password_expiry_days,
      }),
    }),
  privacy: () => request<Record<string, boolean | number>>('/settings/privacy'),
  savePrivacy: (payload: Record<string, boolean | number>) =>
    request<Record<string, boolean | number>>('/settings/privacy', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  departments: () => request<ApiDepartment[]>('/departments'),
  createDepartment: (payload: Omit<ApiDepartment, 'id' | 'employee_count'>) =>
    request<ApiDepartment>('/departments', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateDepartment: (
    id: string,
    payload: Partial<Omit<ApiDepartment, 'id' | 'employee_count'>>,
  ) =>
    request<ApiDepartment>(`/departments/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  deleteDepartment: (id: string) =>
    request<void>(`/departments/${id}`, { method: 'DELETE' }),
  devices: () => request<ApiDevice[]>('/devices'),
  createAgentEnrollment: () =>
    request<AgentEnrollmentToken>('/agent-enrollments', { method: 'POST' }),
  agentArtifacts: () => request<AgentArtifact[]>('/agent-artifacts'),
  downloadAgentArtifact: async (id: string) => {
    const headers = new Headers();
    if (accessToken) headers.set('Authorization', `Bearer ${accessToken}`);
    const response = await fetch(
      `${API_ROOT}/agent-artifacts/${encodeURIComponent(id)}/download`,
      { headers },
    );
    if (!response.ok) {
      throw new ApiError(
        'Agent artifact could not be downloaded.',
        response.status,
      );
    }
    const disposition = response.headers.get('content-disposition') ?? '';
    const filename = /filename\*=UTF-8''([^;]+)/.exec(disposition)?.[1];
    return {
      blob: await response.blob(),
      filename: filename
        ? decodeURIComponent(filename)
        : 'LingaaSys360Agent.msi',
    };
  },
  assignDevice: (
    id: string,
    payload: {
      employee_code: string;
      display_name: string;
      department_id: string;
    },
    update = false,
  ) =>
    request<ApiDevice>(`/devices/${id}/assignment`, {
      method: update ? 'PUT' : 'POST',
      body: JSON.stringify(payload),
    }),
  unassignDevice: (id: string) =>
    request<void>(`/devices/${id}/assignment`, { method: 'DELETE' }),
  categories: () => request<ApiCategory[]>('/productivity/categories'),
  rules: (departmentId?: string) =>
    request<ApiRule[]>(
      `/productivity/rules${departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''}`,
    ),
  saveRule: (
    categoryId: string,
    classification: ApiRule['classification'],
    departmentId: string | null,
  ) =>
    request<ApiRule>(`/productivity/rules/${categoryId}`, {
      method: 'PUT',
      body: JSON.stringify({ classification, department_id: departmentId }),
    }),
  deleteRule: (categoryId: string, departmentId: string | null) =>
    request<void>(
      `/productivity/rules/${categoryId}${departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''}`,
      { method: 'DELETE' },
    ),
  policies: () => request<ApiPolicy[]>('/policies'),
  createPolicy: (
    payload: Omit<
      ApiPolicy,
      | 'id'
      | 'department_name'
      | 'enforcement_status'
      | 'created_at'
      | 'updated_at'
    >,
  ) =>
    request<ApiPolicy>('/policies', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updatePolicy: (
    id: string,
    payload: Omit<
      ApiPolicy,
      | 'id'
      | 'department_name'
      | 'enforcement_status'
      | 'created_at'
      | 'updated_at'
    >,
  ) =>
    request<ApiPolicy>(`/policies/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  deletePolicy: (id: string) =>
    request<void>(`/policies/${id}`, { method: 'DELETE' }),
  adminUsers: () => request<AdminUser[]>('/admin/users'),
  adminRoles: () => request<AdminRole[]>('/admin/roles'),
  createAdminUser: (payload: Record<string, unknown>) =>
    request<AdminUser>('/admin/users', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateAdminUser: (id: string, payload: Record<string, unknown>) =>
    request<AdminUser>(`/admin/users/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  resetAdminPassword: (id: string, payload: Record<string, unknown>) =>
    request(`/admin/users/${id}/reset-password`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  resetAdminTotp: (id: string) =>
    request<void>(`/admin/users/${id}/reset-2fa`, { method: 'POST' }),
  disableAdminTotp: (id: string) =>
    request<void>(`/admin/users/${id}/disable-2fa`, { method: 'POST' }),
  forceAdminPasswordChange: (id: string) =>
    request<void>(`/admin/users/${id}/force-password-change`, {
      method: 'POST',
    }),
  deleteAdminUser: (id: string) =>
    request<void>(`/admin/users/${id}`, { method: 'DELETE' }),
  auditLogs: () => request<AuditRecord[]>('/admin/audit'),
  adminUserActivity: (id: string) =>
    request<UserActivity>(`/admin/users/${id}/activity`),
  monitoringSummary: () =>
    request<{
      managed_devices: number;
      online_devices: number;
      offline_devices: number;
      open_alerts: number;
      usage_observations: number;
      telemetry_available: boolean;
      agent_collection: 'not_implemented';
    }>('/monitoring/summary'),
  search: (query: string) =>
    request<SearchResult[]>(`/search?q=${encodeURIComponent(query)}`),
  /** Employee 360 profile keyed by the stable database primary key. */
  getEmployeeById: (employeeId: string) =>
    request<EmployeeDetail>(`/employees/id/${encodeURIComponent(employeeId)}`),
  employeeDevicesById: (employeeId: string) =>
    request<EmployeeDetailDevice[]>(
      `/employees/id/${encodeURIComponent(employeeId)}/devices`,
    ),
};

function validationDetailMessage(details: unknown) {
  if (!Array.isArray(details)) return '';
  const messages = details
    .map((detail) => {
      if (!detail || typeof detail !== 'object') return '';
      const item = detail as { loc?: unknown; msg?: unknown };
      const field = Array.isArray(item.loc)
        ? item.loc
            .filter((part) => part !== 'body')
            .map((part) => String(part).replaceAll('_', ' '))
            .join(' ')
        : '';
      const message = typeof item.msg === 'string' ? item.msg : '';
      if (!message) return '';
      return field ? `${field}: ${message}` : message;
    })
    .filter(Boolean);
  return messages.slice(0, 3).join('. ');
}

export function apiErrorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (
      error.code === 'service_unavailable' ||
      error.status === 0 ||
      error.status === 503
    ) {
      return 'The service is temporarily unavailable. Please try again shortly.';
    }
    if (error.code === 'validation_error') {
      return validationDetailMessage(error.details) || error.message;
    }
    return error.message;
  }
  return 'An unexpected error occurred. Try again.';
}
