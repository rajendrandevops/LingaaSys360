import type { ApiDevice } from './api/client';
import { employeeDetailHash } from './routes';

/** Assignment comes only from an authorized API response, never an IP match. */
export function endpointWorkspaceHash(
  device: Pick<ApiDevice, 'id' | 'employee_id' | 'department_id'>,
  canViewEmployee: boolean,
) {
  if (device.employee_id && canViewEmployee) {
    return employeeDetailHash(
      device.employee_id,
      'overview',
      device.department_id,
      device.id,
    );
  }
  const query = new URLSearchParams({ device: device.id });
  if (!device.employee_id) query.set('status', 'unassigned');
  return `#/devices?${query}`;
}

export function isLoopbackSearch(query: string) {
  const value = query.trim().toLowerCase();
  return (
    value === 'localhost' ||
    value === '::1' ||
    value === '[::1]' ||
    /^127\./.test(value)
  );
}
