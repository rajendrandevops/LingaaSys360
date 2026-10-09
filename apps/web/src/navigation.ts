import type { IconName } from './components/ui';
export type PageId =
  | 'dashboard'
  | 'live-view'
  | 'departments'
  | 'employees'
  | 'devices'
  | 'activity'
  | 'screenshots'
  | 'apps-urls'
  | 'usb-events'
  | 'attendance'
  | 'productivity'
  | 'alerts'
  | 'policies'
  | 'reports'
  | 'user-management'
  | 'roles-permissions'
  | 'agent-management'
  | 'settings'
  | 'audit-logs'
  | 'account';
export type PageDefinition = {
  label: string;
  group: string;
  icon: IconName;
  description: string;
};
export const pages: Record<PageId, PageDefinition> = {
  dashboard: {
    label: 'Dashboard',
    group: 'Overview',
    icon: 'dashboard',
    description: 'Operational status and the signals that need attention.',
  },
  'live-view': {
    label: 'Live View',
    group: 'Overview',
    icon: 'devices',
    description:
      'Open a secure session with a managed device when the service is connected.',
  },
  departments: {
    label: 'Departments',
    group: 'Organization',
    icon: 'departments',
    description: 'Manage departments and their device assignments.',
  },
  employees: {
    label: 'Employees',
    group: 'Organization',
    icon: 'people',
    description: 'Employees assigned to enrolled managed devices.',
  },
  devices: {
    label: 'Devices',
    group: 'Organization',
    icon: 'devices',
    description: 'Enrolled devices and their administrative assignments.',
  },
  activity: {
    label: 'Activity',
    group: 'Monitoring',
    icon: 'activity',
    description: 'Activity received from authorized managed devices.',
  },
  screenshots: {
    label: 'Screenshots',
    group: 'Monitoring',
    icon: 'layers',
    description: 'Captured images under an approved screenshot policy.',
  },
  'apps-urls': {
    label: 'Apps & URLs',
    group: 'Monitoring',
    icon: 'globe',
    description: 'Application and domain-level usage.',
  },
  'usb-events': {
    label: 'USB Events',
    group: 'Monitoring',
    icon: 'devices',
    description: 'USB connection and removal events.',
  },
  attendance: {
    label: 'Attendance',
    group: 'Monitoring',
    icon: 'attendance',
    description: 'Attendance records received from approved sources.',
  },
  productivity: {
    label: 'Productivity',
    group: 'Monitoring',
    icon: 'productivity',
    description:
      'Transparent analysis of categorized activity, when available.',
  },
  alerts: {
    label: 'Alerts',
    group: 'Governance',
    icon: 'alerts',
    description: 'Policy and security events requiring review.',
  },
  policies: {
    label: 'Policies',
    group: 'Governance',
    icon: 'policies',
    description: 'Rules for monitoring, alerts, and future enforcement.',
  },
  reports: {
    label: 'Reports',
    group: 'Governance',
    icon: 'reports',
    description: 'Permission-aware reporting from operational data.',
  },
  'user-management': {
    label: 'Users',
    group: 'Administration',
    icon: 'people',
    description: 'Administrative user accounts.',
  },
  'roles-permissions': {
    label: 'Roles & Permissions',
    group: 'Administration',
    icon: 'policies',
    description: 'Role-based access design.',
  },
  'agent-management': {
    label: 'Agent Management',
    group: 'Administration',
    icon: 'devices',
    description: 'Enrollment, deployment, versions, and health.',
  },
  settings: {
    label: 'Settings',
    group: 'Administration',
    icon: 'settings',
    description: 'Organization, security, notifications, and privacy settings.',
  },
  'audit-logs': {
    label: 'Audit Log',
    group: 'Administration',
    icon: 'reports',
    description: 'Administrative and monitoring access history.',
  },
  account: {
    label: 'Account Security',
    group: 'Administration',
    icon: 'settings',
    description: 'Account, password, second factor, and sessions.',
  },
};
export const navigation: { label: string; items: PageId[] }[] = [
  { label: 'Overview', items: ['dashboard', 'live-view'] },
  { label: 'Organization', items: ['departments', 'employees', 'devices'] },
  {
    label: 'Monitoring',
    items: [
      'activity',
      'screenshots',
      'apps-urls',
      'usb-events',
      'attendance',
      'productivity',
    ],
  },
  { label: 'Governance', items: ['alerts', 'policies', 'reports'] },
  {
    label: 'Administration',
    items: [
      'user-management',
      'roles-permissions',
      'audit-logs',
      'agent-management',
      'settings',
    ],
  },
];
