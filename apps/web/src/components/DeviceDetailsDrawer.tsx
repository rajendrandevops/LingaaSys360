import { useEffect, useRef, useState } from 'react';
import { api, apiErrorMessage, type ApiDevice } from '../lib/api/client';
import { mapApiDevice, type ManagedDevice } from '../data/operational';
import { formatIstTimestamp } from '../lib/date-time';
import { Icon } from './ui';
import DeviceCredentialActions from './DeviceCredentialActions';
import { employeeDetailHash } from '../lib/routes';
import { useTabs } from '../lib/tabs';

const sections = ['Overview', 'Security', 'Activity', 'History'] as const;
type Section = (typeof sections)[number];
const time = (value: string | null | undefined) =>
  value ? formatIstTimestamp(value, 'Timestamp unavailable') : 'Not reported';

/** Contextual read-only details. Mutations use the existing confirmed workflows. */
export default function DeviceDetailsDrawer({
  deviceId,
  revision,
  can,
  onClose,
  onAssign,
  onUnassign,
  onChanged,
  initialSection,
  expectedEmployeeId,
  assignmentHref,
}: {
  deviceId: string | null;
  revision: number;
  can: (permission: string) => boolean;
  onClose: () => void;
  onAssign: (device: ManagedDevice) => void;
  onUnassign: (device: ManagedDevice) => void;
  onChanged: () => void;
  initialSection?: Section;
  expectedEmployeeId?: string;
  assignmentHref?: string;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [device, setDevice] = useState<ApiDevice | null>(null);
  const [section, setSection] = useState<Section>('Overview');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (deviceId && !dialog.current?.open) dialog.current?.showModal();
    if (!deviceId && dialog.current?.open) dialog.current.close();
    setSection(
      initialSection ??
        (new URLSearchParams(window.location.hash.split('?')[1]).get(
          'section',
        ) === 'security'
          ? 'Security'
          : 'Overview'),
    );
  }, [deviceId, initialSection]);
  useEffect(() => {
    if (!deviceId) return;
    let current = true;
    setDevice(null);
    setError('');
    setLoading(true);
    api
      .deviceById(deviceId)
      .then((result) => {
        if (!current) return;
        if (expectedEmployeeId && result.employee_id !== expectedEmployeeId) {
          setError(
            'This endpoint is no longer assigned to the selected employee. Refresh the workspace.',
          );
          return;
        }
        setDevice(result);
      })
      .catch((cause) => current && setError(apiErrorMessage(cause)))
      .finally(() => current && setLoading(false));
    return () => {
      current = false;
    };
  }, [deviceId, revision, attempt, expectedEmployeeId]);
  const detailTabs = useTabs(
    section,
    sections.map((value) => ({ value })),
    setSection,
    { automatic: true },
  );
  const facts = (items: [string, string][]) => (
    <dl className="device-drawer-facts">
      {items.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
  return (
    <dialog
      ref={dialog}
      className="device-details-drawer"
      aria-label="Device details"
      aria-modal="true"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <header className="device-drawer-heading">
        <div className="device-drawer-icon">
          <Icon name="devices" size={30} />
        </div>
        <div>
          <p className="page__eyebrow">MANAGED DEVICE</p>
          <h2 id="device-drawer-title">
            {device?.hostname || 'Device details'}
          </h2>
          <p>{device?.operating_system || 'Authorized device inventory'}</p>
        </div>
        <button
          type="button"
          className="device-drawer-close"
          aria-label="Close device details"
          onClick={onClose}
        >
          Close
        </button>
      </header>
      {loading && <p role="status">Loading device details…</p>}
      {error && (
        <div role="alert">
          <p>Device details unavailable: {error}</p>
          <button
            type="button"
            onClick={() => setAttempt((value) => value + 1)}
          >
            Retry details
          </button>
        </div>
      )}
      {device && (
        <>
          <p className="device-drawer-connectivity" role="status">
            <span
              className={`endpoint-badge ${device.connection_status === 'online' ? 'endpoint-badge--online' : device.connection_status === 'offline' ? 'endpoint-badge--offline' : 'endpoint-badge--attention'}`}
            >
              {device.connection_status.replaceAll('_', ' ')}
            </span>
          </p>
          <div
            className="device-drawer-tabs"
            {...detailTabs.listProps}
            aria-label="Device detail sections"
          >
            {sections.map((item) => (
              <button key={item} {...detailTabs.getTabProps(item)}>
                {item}
              </button>
            ))}
          </div>
          <section {...detailTabs.panelProps}>
            {section === 'Overview' && (
              <>
                <h3>Device information</h3>
                {facts([
                  ['Hostname', device.hostname],
                  ['Stable device ID', device.id],
                  ['Agent identity (device UID)', device.device_uid],
                  [
                    'Operating System',
                    device.operating_system || 'Not reported',
                  ],
                  ['OS Version', device.os_version || 'Not reported'],
                  ['Architecture', device.architecture || 'Not reported'],
                  [
                    'Server-observed IP',
                    device.observed_source_ip ||
                      device.ip_address ||
                      'Not reported',
                  ],
                  [
                    'Local IP addresses',
                    device.local_ip_addresses?.join(', ') || 'Not reported',
                  ],
                  ['Agent Version', device.agent_version || 'Not reported'],
                  [
                    'Enrollment status',
                    device.enrollment_status.replaceAll('_', ' '),
                  ],
                  ['Reported Agent health', device.agent_health || 'unknown'],
                  [
                    'Reported service state',
                    device.service_status || 'unknown',
                  ],
                  ['Last heartbeat', time(device.last_seen_at)],
                  ['Inventory updated', time(device.inventory_updated_at)],
                ])}
                <h3>Employee assignment</h3>
                {device.employee_id ? (
                  <>
                    <p>
                      {can('employees:view') ? (
                        <a
                          href={employeeDetailHash(
                            device.employee_id,
                            'overview',
                            device.department_id,
                            device.id,
                          )}
                          onClick={onClose}
                        >
                          {device.employee_name || device.employee_code}
                        </a>
                      ) : (
                        device.employee_name || device.employee_code
                      )}
                    </p>
                    {facts([
                      [
                        'Employee ID / EC',
                        [device.employee_code, device.employee_ec_number]
                          .filter(Boolean)
                          .join(' / '),
                      ],
                      ['Department', device.department_name || 'Not reported'],
                      ['Category', device.employee_category || 'Not reported'],
                    ])}
                  </>
                ) : (
                  <p>
                    Unassigned — review and assign an existing employee.
                    Connectivity does not create an assignment.
                  </p>
                )}
                <div className="ops-actions">
                  {can('devices:edit') && assignmentHref && (
                    <a className="nav-action" href={assignmentHref}>
                      Manage assignment in Devices
                    </a>
                  )}
                  {can('devices:edit') && !assignmentHref && (
                    <button
                      type="button"
                      className="ops-primary"
                      onClick={() => onAssign(mapApiDevice(device))}
                    >
                      {device.employee_id
                        ? 'Manage Assignment'
                        : 'Assign to employee'}
                    </button>
                  )}
                  {device.employee_id &&
                    can('devices:edit') &&
                    !assignmentHref && (
                      <button
                        type="button"
                        onClick={() => onUnassign(mapApiDevice(device))}
                      >
                        Unassign Device
                      </button>
                    )}
                </div>
              </>
            )}
            {section === 'Security' && (
              <>
                <h3>Enrollment and reported diagnostics</h3>
                {facts([
                  ['Enrollment', device.enrollment_status.replaceAll('_', ' ')],
                  ['Reported agent health', device.agent_health || 'unknown'],
                  ['Reported service', device.service_status || 'unknown'],
                  ['Inventory status', device.inventory_status || 'unknown'],
                  ['Policy sync', device.policy_sync_status || 'not supported'],
                  [
                    'Queue depth',
                    device.queue_depth?.toString() ?? 'Not reported',
                  ],
                  [
                    'Diagnostic codes',
                    device.diagnostic_codes?.join(', ') || 'None reported',
                  ],
                ])}
                <p className="ops-hint">
                  Reported diagnostics describe the latest received heartbeat,
                  not a live security assessment. Offline observations may be
                  stale.
                </p>
                <p>
                  Tamper protection, EDR/MDR, remote service control and signed
                  updates are not available.
                </p>
                <DeviceCredentialActions
                  key={device.id}
                  deviceId={device.id}
                  hostname={device.hostname}
                  canManage={can('super-admin')}
                  onChanged={onChanged}
                />
              </>
            )}
            {section === 'Activity' && (
              <>
                <h3>Authorized activity</h3>
                <p>
                  Live endpoint collection is unavailable. Stored observations,
                  when available, are shown only by the scoped monitoring APIs.
                </p>
                <div className="ops-actions">
                  {can('activity:view') && (
                    <a
                      href={`#/activity?device=${encodeURIComponent(device.id)}`}
                    >
                      Browse stored activity →
                    </a>
                  )}
                  {can('devices:view') && (
                    <a
                      href={`#/live-view?device=${encodeURIComponent(device.id)}`}
                    >
                      View consent and session availability →
                    </a>
                  )}
                </div>
                <p className="ops-hint">
                  No screenshot capture, remote control or monitoring is started
                  by opening this drawer.
                </p>
              </>
            )}
            {section === 'History' && (
              <>
                <h3>Assignment history</h3>
                <p className="ops-hint">
                  Only history returned within your authorized scope is shown.
                  Times are Asia/Kolkata (IST).
                </p>
                {device.assignment_history?.length ? (
                  <ol className="device-history">
                    {device.assignment_history.map((item) => (
                      <li key={item.id}>
                        <strong>
                          {item.employee_name || item.employee_code}
                        </strong>
                        <p>
                          {item.employee_code} · {item.department_name}
                        </p>
                        <p>Assigned {time(item.assigned_at)}</p>
                        <small>
                          {item.unassigned_at
                            ? `Ended ${time(item.unassigned_at)}`
                            : 'Current assignment'}
                        </small>
                      </li>
                    ))}
                  </ol>
                ) : (
                  <p>No assignment history returned in this scope.</p>
                )}
                <p>First seen: {time(device.first_seen_at)}</p>
              </>
            )}
          </section>
        </>
      )}
    </dialog>
  );
}
