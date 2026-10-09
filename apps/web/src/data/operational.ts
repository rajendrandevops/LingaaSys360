import { api, type ApiDepartment, type ApiDevice } from '../lib/api/client';

/** In-memory cache of persisted API responses; no telemetry is collected here. */
export type OperationalDepartment = {
  id: string;
  name: string;
  code: string;
  description: string;
  manager: string;
  status: 'Active' | 'Inactive';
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
  displayName: string;
  departmentId: string;
};
export type ManagedDevice = {
  id: string;
  hostname: string;
  ipAddress: string;
  os: string;
  agentVersion: string;
  firstSeen: string;
  lastSeen: string;
  enrollmentStatus: 'Unassigned' | 'Assigned' | 'Needs Attention';
  connectionStatus: 'Online' | 'Offline' | 'Idle';
  assignment: DeviceAssignment | null;
  observedSessions: ObservedUserSession[];
};
export type OperationalEmployee = {
  id: string;
  employeeCode: string;
  name: string;
  departmentId: string;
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
let policies: DomainPolicy[] = [];
let nextPolicyId = 1;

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
  for (const device of devices) {
    const assigned = device.assignment;
    if (!assigned) continue;
    const current = byId.get(assigned.employeeId);
    if (current) current.devices.push(device);
    else
      byId.set(assigned.employeeId, {
        id: assigned.employeeId,
        employeeCode: assigned.employeeCode,
        name: assigned.displayName,
        departmentId: assigned.departmentId,
        devices: [device],
      });
  }
  return [...byId.values()];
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
  };
}

function formatTimestamp(value: string | null) {
  return value ? new Date(value).toLocaleString() : '';
}

export function mapApiDevice(item: ApiDevice): ManagedDevice {
  return {
    id: item.id,
    hostname: item.hostname,
    ipAddress: item.ip_address ?? '',
    os: item.operating_system ?? '',
    agentVersion: item.agent_version ?? '',
    firstSeen: formatTimestamp(item.first_seen_at),
    lastSeen: formatTimestamp(item.last_seen_at),
    enrollmentStatus:
      item.enrollment_status === 'assigned' ? 'Assigned' : 'Unassigned',
    connectionStatus:
      item.connection_status === 'online'
        ? 'Online'
        : item.connection_status === 'idle'
          ? 'Idle'
          : 'Offline',
    assignment:
      item.employee_id &&
      item.employee_code &&
      item.employee_name &&
      item.department_id
        ? {
            employeeId: item.employee_id,
            employeeCode: item.employee_code,
            displayName: item.employee_name,
            departmentId: item.department_id,
          }
        : null,
    observedSessions: [],
  };
}

export async function hydrateOperationalData(
  permissions: string[],
  isSuperAdmin: boolean,
) {
  const can = (key: string) => isSuperAdmin || permissions.includes(key);
  const [departmentRecords, deviceRecords] = await Promise.all([
    can('departments:view') ? api.departments() : Promise.resolve([]),
    can('devices:view') ? api.devices() : Promise.resolve([]),
  ]);
  departments = departmentRecords.map(mapApiDepartment);
  devices = deviceRecords.map(mapApiDevice);
  return { departments, devices };
}

export function clearOperationalData() {
  departments = [];
  devices = [];
}
