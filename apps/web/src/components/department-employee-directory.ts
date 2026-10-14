import type { OperationalEmployee } from '../data/operational';

export const EMPLOYEE_PAGE_SIZE = 12;
export type DeviceFilter = 'all' | 'assigned' | 'unassigned';

export function filterDepartmentEmployees(
  employees: OperationalEmployee[],
  query: string,
  category: string,
  deviceFilter: DeviceFilter,
): OperationalEmployee[] {
  const search = query.trim().toLowerCase();
  return employees.filter((employee) => {
    if (category !== 'all' && employee.category !== category) return false;
    if (deviceFilter === 'assigned' && employee.devices.length === 0)
      return false;
    if (deviceFilter === 'unassigned' && employee.devices.length > 0)
      return false;
    return [employee.name, employee.employeeCode, employee.category]
      .filter((value): value is string => typeof value === 'string')
      .some((value) => value.toLowerCase().includes(search));
  });
}

export function employeePage<T>(items: T[], requestedPage: number) {
  const pageCount = Math.max(1, Math.ceil(items.length / EMPLOYEE_PAGE_SIZE));
  const page = Math.max(1, Math.min(requestedPage, pageCount));
  const first = (page - 1) * EMPLOYEE_PAGE_SIZE;
  return {
    page,
    pageCount,
    first,
    items: items.slice(first, first + EMPLOYEE_PAGE_SIZE),
  };
}
