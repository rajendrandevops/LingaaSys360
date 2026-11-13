import type { ManagedDevice } from '../data/operational';

export const deviceViews = [
  'All Devices',
  'Assigned',
  'Unassigned',
  'Online',
  'Offline',
  'Stale',
  'Never Connected',
  'Needs Attention',
] as const;
export type DeviceView = (typeof deviceViews)[number];
export const dashboardViews = [
  'All Devices',
  'Assigned',
  'Online',
  'Offline',
] as const;

export const deviceViewDescriptions: Record<DeviceView, string> = {
  'All Devices': 'All devices returned in your authorized scope.',
  Assigned: 'Devices with a current employee assignment.',
  Unassigned: 'Devices without a current employee assignment.',
  Online: 'Heartbeat is within the server-defined online window.',
  Offline:
    'Not currently online: includes stale, never connected and unknown devices.',
  Stale: 'Heartbeat is outside the online window but not yet offline.',
  'Never Connected': 'No heartbeat has been received by the server.',
  'Needs Attention':
    'Agent credential revoked or agent or inventory reports a problem. May overlap other categories.',
};

export function deviceMatchesView(device: ManagedDevice, view: DeviceView) {
  switch (view) {
    case 'All Devices':
      return true;
    case 'Assigned':
      return device.assignment !== null;
    case 'Unassigned':
      return device.assignment === null;
    case 'Offline':
      return device.connectionStatus !== 'Online';
    case 'Never Connected':
      return device.connectionStatus === 'Never connected';
    case 'Needs Attention':
      return (
        device.enrollmentStatus === 'Needs Attention' ||
        device.agentHealth === 'degraded' ||
        device.agentHealth === 'error' ||
        device.inventoryStatus === 'error'
      );
    default:
      return device.connectionStatus === view;
  }
}

export function countDeviceViews(devices: ManagedDevice[]) {
  return Object.fromEntries(
    deviceViews.map((view) => [
      view,
      devices.filter((device) => deviceMatchesView(device, view)).length,
    ]),
  ) as Record<DeviceView, number>;
}
