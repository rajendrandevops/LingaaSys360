import type { AdminUser } from './api/client';

export function canPerform(user: AdminUser | null, permission: string) {
  return Boolean(
    user?.is_super_admin || user?.permissions.includes(permission),
  );
}

export const SESSION_TIMEOUT_MINUTES = { min: 5, max: 1440 } as const;

export function timeoutSelection(minutes: number) {
  const value = String(minutes);
  return {
    timeout: ['15', '30', '60'].includes(value) ? value : 'custom',
    customTimeout: value,
  };
}

export function validSessionTimeout(value: string) {
  return (
    /^\d+$/.test(value) &&
    Number(value) >= SESSION_TIMEOUT_MINUTES.min &&
    Number(value) <= SESSION_TIMEOUT_MINUTES.max
  );
}
