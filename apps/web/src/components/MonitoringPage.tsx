import { useEffect, useState, type Ref } from 'react';
import {
  getManagedDevices,
  getOperationalDepartments,
  getOperationalEmployees,
} from '../data/operational';
import { pages, type PageId } from '../navigation';
import GlobalSearch from './GlobalSearch';
import './operations.css';
const emptyMessages: Partial<Record<PageId, string>> = {
  'live-view':
    'No live session is available. A connected LingaaSys360 Agent and secure streaming service are required.',
  activity: 'No activity has been received from managed devices.',
  screenshots: 'No screenshots captured.',
  'apps-urls': 'No application or website activity available.',
  'usb-events': 'No USB events recorded.',
  attendance: 'No attendance records available.',
  productivity: 'No activity data available for analysis.',
  alerts: 'No alerts.',
  reports: 'No report data available.',
};
function queryValue(name: string, fallback = 'all') {
  return (
    new URLSearchParams(window.location.hash.split('?')[1] ?? '').get(name) ??
    fallback
  );
}

function requestedStatus() {
  return queryValue('status', queryValue('state', 'all')).toLowerCase();
}

const columns: Partial<Record<PageId, string[]>> = {
  activity: ['Time', 'Employee', 'Device', 'Session', 'State', 'Duration'],
  screenshots: [
    'Captured Time',
    'Employee',
    'Device',
    'User Session',
    'Policy',
  ],
  'apps-urls': [
    'Employee',
    'Employee ID',
    'Hostname',
    'Application',
    'Domain',
    'Category',
    'First Seen',
    'Last Seen',
    'Duration',
    'Policy Status',
  ],
  'usb-events': [
    'Timestamp',
    'Event',
    'Device Name',
    'Manufacturer',
    'Serial Number',
    'Drive Letter',
    'Hostname',
    'User Session',
  ],
  attendance: [
    'Date',
    'Employee',
    'Department',
    'Clock In',
    'Clock Out',
    'Status',
  ],
  alerts: [
    'Timestamp',
    'Severity',
    'Employee',
    'Employee ID',
    'Device',
    'IP',
    'Department',
    'Rule',
    'Event',
    'Status',
  ],
  reports: ['Report', 'Period', 'Department', 'Records', 'Status'],
};
export default function MonitoringPage({
  page,
  headingRef,
}: {
  page: PageId;
  headingRef: Ref<HTMLHeadingElement>;
}) {
  const [department, setDepartment] = useState('all');
  const [employee, setEmployee] = useState('all');
  const [device, setDevice] = useState('all');
  const [application, setApplication] = useState('');
  const [domain, setDomain] = useState('');
  const [category, setCategory] = useState('all');
  const [date, setDate] = useState('');
  const [status, setStatus] = useState(requestedStatus);
  const [severity, setSeverity] = useState(() =>
    queryValue('severity', 'all').toLowerCase(),
  );
  const departments = getOperationalDepartments();
  const employees = getOperationalEmployees();
  const devices = getManagedDevices();
  const detail = pages[page];
  useEffect(() => {
    const onHash = () => {
      setStatus(requestedStatus());
      setSeverity(queryValue('severity', 'all').toLowerCase());
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);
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
      {page === 'live-view' ? (
        <>
          <GlobalSearch />
          <section className="ops-empty">
            <span className="ops-empty__icon">◉</span>
            <h2>Live View</h2>
            <p>{emptyMessages[page]}</p>
            <p className="ops-hint">
              Search by Employee ID, hostname, IP address, or device ID to
              resolve a future managed device.
            </p>
          </section>
        </>
      ) : (
        <>
          <section className="ops-panel">
            <div className="ops-filters">
              <label>
                Date
                <input
                  type="date"
                  value={date}
                  onChange={(event) => setDate(event.target.value)}
                />
              </label>
              <label>
                Department
                <select
                  value={department}
                  onChange={(event) => setDepartment(event.target.value)}
                >
                  <option value="all">All departments</option>
                  {departments.map((item) => (
                    <option value={item.id} key={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Employee
                <select
                  value={employee}
                  onChange={(event) => setEmployee(event.target.value)}
                >
                  <option value="all">All employees</option>
                  {employees.map((item) => (
                    <option value={item.id} key={item.id}>
                      {item.name}
                    </option>
                  ))}
                </select>
              </label>
              {[
                'apps-urls',
                'screenshots',
                'usb-events',
                'activity',
                'alerts',
              ].includes(page) && (
                <label>
                  Device
                  <select
                    value={device}
                    onChange={(event) => setDevice(event.target.value)}
                  >
                    <option value="all">All devices</option>
                    {devices.map((item) => (
                      <option value={item.id} key={item.id}>
                        {item.hostname || item.id}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              {page === 'apps-urls' && (
                <>
                  <label>
                    Application
                    <input
                      value={application}
                      onChange={(event) => setApplication(event.target.value)}
                      placeholder="Application name"
                    />
                  </label>
                  <label>
                    Domain
                    <input
                      value={domain}
                      onChange={(event) => setDomain(event.target.value)}
                      placeholder="Domain only"
                    />
                  </label>
                  <label>
                    Category
                    <select
                      value={category}
                      onChange={(event) => setCategory(event.target.value)}
                    >
                      <option value="all">All categories</option>
                      <option>Unclassified</option>
                      <option>Work-related</option>
                      <option>Watched</option>
                      <option>Blocked policy</option>
                    </select>
                  </label>
                </>
              )}
              {page === 'activity' && (
                <label>
                  State
                  <select
                    value={status}
                    onChange={(event) => setStatus(event.target.value)}
                  >
                    <option value="all">All states</option>
                    <option value="active">Active</option>
                    <option value="idle">Idle</option>
                    <option value="offline">Offline</option>
                  </select>
                </label>
              )}
              {page === 'alerts' && (
                <>
                  <label>
                    Severity
                    <select
                      value={severity}
                      onChange={(event) => setSeverity(event.target.value)}
                    >
                      <option value="all">All severities</option>
                      <option value="low">Low</option>
                      <option value="medium">Medium</option>
                      <option value="high">High</option>
                      <option value="critical">Critical</option>
                    </select>
                  </label>
                  <label>
                    Status
                    <select
                      value={status}
                      onChange={(event) => setStatus(event.target.value)}
                    >
                      <option value="all">All statuses</option>
                      <option value="open">Open</option>
                      <option value="acknowledged">Acknowledged</option>
                      <option value="resolved">Resolved</option>
                    </select>
                  </label>
                </>
              )}
            </div>
            {columns[page] && (
              <div className="ops-table">
                <table>
                  <thead>
                    <tr>
                      {columns[page]?.map((column) => (
                        <th key={column}>{column}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody></tbody>
                </table>
              </div>
            )}
            <div className="ops-empty ops-empty--flat">
              <span className="ops-empty__icon">◇</span>
              <h2>{emptyMessages[page]}</h2>
              {page === 'alerts' ? (
                <p>
                  Future events include domain rules, application policies, USB
                  connections, device or agent status, authentication failures,
                  and attendance conditions.
                </p>
              ) : page === 'apps-urls' ? (
                <p>
                  Domain-level monitoring is the default. Page content and full
                  browsing URLs are not shown here.
                </p>
              ) : page === 'productivity' ? (
                <p>
                  Activity time alone is not an objective measure of employee
                  performance.
                </p>
              ) : page === 'reports' ? (
                <p>
                  Reports will use authorized operational records and respect
                  role permissions and retention settings.
                </p>
              ) : null}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
