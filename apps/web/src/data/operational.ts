import {
  api,
  type ApiDepartment,
  type ApiDevice,
  type ApiEmployee,
} from '../lib/api/client';
import { formatIstTimestamp } from '../lib/date-time';

/** In-memory cache of persisted API responses; no telemetry is collected here. */
export type OperationalDepartment = {
  id: string;
  name: string;
  code: string;
  description: string;
  manager: string;
  status: 'Active' | 'Inactive';
  employeeCount?: number;
  deviceCount?: number;
};
export type ObservedUserSession = {
  username: string;
  sessionId: string;
  firstSeen: string;
  lastActive: string;
  status: 'Active' | 'Idle' | 'Ended';
};
export type DeviceAssignment = {
  /** Stable database primary key used for Employee 360 routes. */
  employeeId: string;
  /** Human/admin-facing employee code used when assigning devices. */
  employeeCode: string;
  ecNumber: string | null;
  category: string;
  displayName: string;
  departmentId: string;
  departmentName?: string;
};
export type ManagedDevice = {
  id: string;
  deviceUid: string;
  hostname: string;
  ipAddress: string;
  localIpAddresses: string[];
  observedSourceIp: string;
  inventoryUpdatedAt: string;
  inventoryStatus: 'current' | 'partial' | 'error' | 'unknown';
  agentHealth: 'healthy' | 'degraded' | 'error' | 'unknown';
  serviceStatus: string;
  policySyncStatus: string;
  queueDepth: number | null;
  diagnosticCodes: string[];
  os: string;
  osVersion: string;
  architecture: string;
  agentVersion: string;
  firstSeen: string;
  lastSeen: string;
  enrollmentStatus: 'Unassigned' | 'Assigned' | 'Needs Attention';
  connectionStatus:
    'Online' | 'Offline' | 'Stale' | 'Never connected' | 'Unknown';
  assignment: DeviceAssignment | null;
  observedSessions: ObservedUserSession[];
};
export type OperationalEmployee = {
  id: string;
  employeeCode: string;
  ecNumber: string | null;
  category: string;
  name: string;
  displayName: string | null;
  departmentId: string;
  status: string;
  devices: ManagedDevice[];
};
export type DomainPolicy = {
  id: string;
  name: string;
  description: string;
  type:
    'Website / Domain' | 'Application' | 'USB' | 'Attendance' | 'Device Status';
  domain: string;
  action: 'Monitor' | 'Alert' | 'Block';
  scope: 'All Managed Devices' | 'Department' | 'Selected Devices';
  departmentId: string;
  deviceIds: string;
  enableAlert: boolean;
  emailNotification: boolean;
};

let departments: OperationalDepartment[] = [];
let devices: ManagedDevice[] = [];
let employees: ApiEmployee[] = [];
let policies: DomainPolicy[] = [];
let nextPolicyId = 1;
let cacheRevision = 0;

export function getOperationalDepartments() {
  return departments;
}
export function setOperationalDepartments(next: OperationalDepartment[]) {
  departments = next;
}
export function getManagedDevices() {
  return devices;
}
/** Populated only from authorized backend responses. */
export function setManagedDevices(next: ManagedDevice[]) {
  devices = next;
}
export function getOperationalEmployees(): OperationalEmployee[] {
  const byId = new Map<string, OperationalEmployee>();
  for (const employee of employees) {
    byId.set(employee.id, {
      id: employee.id,
      employeeCode: employee.employee_code,
      name: employee.display_name ?? employee.employee_code,
      displayName: employee.display_name,
      ecNumber: employee.ec_number ?? null,
      category: employee.category ?? 'Employee',
      departmentId: employee.department_id,
      status: employee.status ?? 'active',
      devices: [],
    });
  }
  for (const device of devices) {
    const assigned = device.assignment;
    if (!assigned) continue;
    const current = byId.get(assigned.employeeId);
    if (current) current.devices.push(device);
    else
      byId.set(assigned.employeeId, {
        id: assigned.employeeId,
        employeeCode: assigned.employeeCode,
        ecNumber: assigned.ecNumber,
        category: assigned.category,
        name: assigned.displayName,
        displayName:
          assigned.displayName === assigned.employeeCode
            ? null
            : assigned.displayName,
        departmentId: assigned.departmentId,
        status: 'active',
        devices: [device],
      });
  }
  return [...byId.values()];
}
export function setOperationalEmployees(next: ApiEmployee[]) {
  employees = next;
}
export function addOperationalEmployee(employee: ApiEmployee) {
  cacheOperationalEmployee(employee, true);
}
export function cacheOperationalEmployee(
  employee: ApiEmployee,
  created = false,
) {
  const previous = employees.find((item) => item.id === employee.id);
  employees = [
    ...employees.filter((item) => item.id !== employee.id),
    employee,
  ];
  departments = departments.map((department) => ({
    ...department,
    employeeCount:
      department.employeeCount === undefined || (!previous && !created)
        ? department.employeeCount
        : Math.max(
            0,
            department.employeeCount +
              (department.id === employee.department_id &&
              previous?.department_id !== employee.department_id
                ? 1
                : 0) -
              (previous?.department_id === department.id &&
              previous.department_id !== employee.department_id
                ? 1
                : 0),
          ),
  }));
  devices = devices.map((device) =>
    device.assignment?.employeeId === employee.id
      ? {
          ...device,
          assignment: {
            ...device.assignment,
            employeeCode: employee.employee_code,
            displayName: employee.display_name ?? employee.employee_code,
            category: employee.category,
            ecNumber: employee.ec_number,
          },
        }
      : device,
  );
}

export async function updateOperationalEmployee(
  employeeId: string,
  updates: Partial<Omit<ApiEmployee, 'id'>>,
): Promise<ApiEmployee> {
  const saved = await api.updateEmployee(employeeId, updates);
  cacheOperationalEmployee(saved);
  return saved;
}

export function getPolicies() {
  return policies;
}
export function setPolicies(next: DomainPolicy[]) {
  policies = next;
}
export function createPolicyId() {
  return `POL-${String(nextPolicyId++).padStart(3, '0')}`;
}

export function mapApiDepartment(item: ApiDepartment): OperationalDepartment {
  return {
    id: item.id,
    name: item.name,
    code: item.code ?? '',
    description: item.description,
    manager: item.manager_name,
    status: item.status === 'active' ? 'Active' : 'Inactive',
    employeeCount: item.employee_count,
    deviceCount: item.device_count,
  };
}

function formatTimestamp(value: string | null) {
  return value ? formatIstTimestamp(value, 'Timestamp unavailable') : '';
}

export function mapApiDevice(item: ApiDevice): ManagedDevice {
  return {
    id: item.id,
    deviceUid: item.device_uid,
    hostname: item.hostname,
    ipAddress: item.ip_address ?? '',
    localIpAddresses: item.local_ip_addresses ?? [],
    observedSourceIp: item.observed_source_ip ?? item.ip_address ?? '',
    inventoryUpdatedAt: formatTimestamp(item.inventory_updated_at ?? null),
    inventoryStatus: item.inventory_status ?? 'unknown',
    agentHealth: item.agent_health ?? 'unknown',
    serviceStatus: item.service_status ?? 'unknown',
    policySyncStatus: item.policy_sync_status ?? 'not_supported',
    queueDepth: item.queue_depth ?? null,
    diagnosticCodes: item.diagnostic_codes ?? [],
    os: item.operating_system ?? '',
    osVersion: item.os_version ?? '',
    architecture: item.architecture ?? '',
    agentVersion: item.agent_version ?? '',
    firstSeen: formatTimestamp(item.first_seen_at),
    lastSeen: formatTimestamp(item.last_seen_at),
    enrollmentStatus:
      item.enrollment_status === 'assigned'
        ? 'Assigned'
        : item.enrollment_status === 'needs_attention'
          ? 'Needs Attention'
          : 'Unassigned',
    connectionStatus:
      item.connection_status === 'online'
        ? 'Online'
        : item.connection_status === 'stale'
          ? 'Stale'
          : item.connection_status === 'never_connected'
            ? 'Never connected'
            : item.connection_status === 'offline'
              ? 'Offline'
              : 'Unknown',
    assignment:
      item.employee_id && item.employee_code && item.department_id
        ? {
            employeeId: item.employee_id,
            employeeCode: item.employee_code,
            ecNumber: item.employee_ec_number ?? null,
            category: item.employee_category ?? 'Employee',
            displayName: item.employee_name ?? item.employee_code,
            departmentId: item.department_id,
            departmentName: item.department_name ?? undefined,
          }
        : null,
    observedSessions: [],
  };
}

export async function hydrateOperationalData(
  permissions: string[],
  isSuperAdmin: boolean,
) {
  const revision = cacheRevision;
  const can = (key: string) => isSuperAdmin || permissions.includes(key);
  const [departmentRecords, deviceRecords, employeeRecords] = await Promise.all(
    [
      can('departments:view') ? api.departments() : Promise.resolve([]),
      can('devices:view') ? api.devices() : Promise.resolve([]),
      can('employees:view') ? api.employees() : Promise.resolve([]),
    ],
  );
  if (revision !== cacheRevision) return { departments, devices };
  departments = departmentRecords.map(mapApiDepartment);
  devices = deviceRecords.map(mapApiDevice);
  employees = employeeRecords;
  return { departments, devices };
}

export function clearOperationalData() {
  cacheRevision += 1;
  departments = [];
  devices = [];
  employees = [];
}
