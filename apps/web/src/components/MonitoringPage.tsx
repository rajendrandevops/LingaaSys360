import { useEffect, useState, type Ref } from 'react';
import {
  api,
  apiErrorMessage,
  type ApiDevice,
  type EmployeeDetail,
} from '../lib/api/client';
import { pages, type PageId } from '../navigation';
import './operations.css';

const availability: Partial<Record<PageId, string>> = {
  'live-view':
    'Live View is not implemented. It will require an enrolled online agent, explicit authorization, visible user notification, audit logging, and a way to end the session.',
  activity:
    'No live activity collection is implemented. Missing observations are not idle time.',
  screenshots: 'Screenshot collection is not implemented.',
  'apps-urls': 'Application and domain collection is not implemented.',
  'usb-events': 'USB event collection is not implemented.',
  attendance: 'No approved attendance source is connected.',
  productivity: 'No collected activity is available for analysis.',
  alerts: 'No collected endpoint alerts are available.',
  reports: 'No monitoring records are available for a report.',
};

function contextFromHash() {
  const query = new URLSearchParams(window.location.hash.split('?')[1] ?? '');
  return { employeeId: query.get('employee'), deviceId: query.get('device') };
}

export default function MonitoringPage({
  page,
  headingRef,
}: {
  page: PageId;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const [context, setContext] = useState(contextFromHash);
  const [employee, setEmployee] = useState<EmployeeDetail | null>(null);
  const [device, setDevice] = useState<ApiDevice | null>(null);
  const [inventoryCount, setInventoryCount] = useState<number | null>(null);
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [error, setError] = useState('');
  const detail = pages[page];

  useEffect(() => {
    const onHash = () => setContext(contextFromHash());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    let current = true;
    setState('loading');
    setError('');
    Promise.all([
      context.employeeId
        ? api.getEmployeeById(context.employeeId)
        : Promise.resolve(null),
      page === 'live-view' || context.deviceId
        ? api.devices()
        : Promise.resolve([]),
    ])
      .then(([employeeRecord, inventory]) => {
        if (!current) return;
        setEmployee(employeeRecord);
        setDevice(
          inventory.find((item) => item.id === context.deviceId) ?? null,
        );
        setInventoryCount(inventory.length);
        setState('ready');
      })
      .catch((requestError) => {
        if (!current) return;
        setEmployee(null);
        setDevice(null);
        setInventoryCount(null);
        setError(apiErrorMessage(requestError));
        setState('error');
      });
    return () => {
      current = false;
    };
  }, [context.employeeId, context.deviceId, page]);

  const unavailableContext = Boolean(
    (context.employeeId && !employee) || (context.deviceId && !device),
  );
  const mismatch = Boolean(
    employee && device && device.employee_id !== employee.id,
  );
  return (
    <div className="ops">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">
            {detail.group.toUpperCase()} / {detail.label.toUpperCase()}
          </p>
          <h1 ref={headingRef} tabIndex={-1}>
            {detail.label}
          </h1>
          <p className="page__description">{detail.description}</p>
        </div>
      </div>
      <section className="ops-panel" aria-busy={state === 'loading'}>
        <h2>Selected context</h2>
        {state === 'loading' ? (
          <p>Checking authorized employee and device records…</p>
        ) : null}
        {state === 'error' ? (
          <p role="alert">
            Permission denied or selected context unavailable: {error}
          </p>
        ) : null}
        {state === 'ready' ? (
          <>
            <p>
              Employee:{' '}
              {employee
                ? `${employee.display_name} · ${employee.employee_code}`
                : context.employeeId
                  ? 'Unavailable'
                  : 'All authorized employees'}
            </p>
            <p>
              Device:{' '}
              {device
                ? `${device.hostname} · ${device.device_uid}`
                : context.deviceId
                  ? 'Unavailable'
                  : 'No device selected'}
            </p>
            {unavailableContext ? (
              <p role="alert">
                Selected context is unavailable. No monitoring data is shown.
              </p>
            ) : null}
            {mismatch ? (
              <p role="alert">
                This device is not assigned to the selected employee. No
                monitoring data is shown.
              </p>
            ) : null}
          </>
        ) : null}
      </section>
      {state === 'ready' && !mismatch && !unavailableContext ? (
        <section className="ops-empty">
          <span className="ops-empty__icon" aria-hidden="true">
            ◇
          </span>
          <h2>
            {page === 'live-view' &&
            (inventoryCount === 0 || (employee && !employee.devices.length))
              ? 'No enrolled device assigned'
              : page === 'live-view' && device?.connection_status === 'offline'
                ? 'Device offline'
                : 'Feature unavailable'}
          </h2>
          <p>
            {availability[page] ??
              'This monitoring feature is not implemented.'}
          </p>
          {employee ? (
            <a href={`#/employees/${encodeURIComponent(employee.id)}/overview`}>
              Back to employee profile
            </a>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
