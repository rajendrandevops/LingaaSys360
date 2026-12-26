import { useEffect, useState, type Ref } from 'react';
import { type AdminUser } from '../lib/api/client';
import {
  MonitoringClient,
  moduleForPage,
  type Capabilities,
  type MonitoringPageId,
} from '../lib/api/monitoring';
import { monitoringError, monitoringPermission } from '../lib/monitoring';
import { pages } from '../navigation';
import MonitoringDirectory from './monitoring/MonitoringDirectory';
import LiveView from './monitoring/LiveView';
import { AvailabilityState } from './ui';
import './operations.css';
import './monitoring/monitoring.css';

export default function MonitoringPage({
  page,
  headingRef,
  currentUser,
}: {
  page: MonitoringPageId;
  headingRef: Ref<HTMLHeadingElement>;
  currentUser: AdminUser;
}) {
  const [client, setClient] = useState<MonitoringClient | null>(null);
  const [capabilities, setCapabilities] = useState<Capabilities | null>(null);
  const [error, setError] = useState('');
  const [refresh, setRefresh] = useState(0);
  const allowed =
    page === 'usb-events'
      ? currentUser.is_super_admin
      : currentUser.is_super_admin ||
        currentUser.permissions.includes(monitoringPermission(page));
  useEffect(() => {
    const service = new MonitoringClient();
    const controller = new AbortController();
    let active = true;
    setClient(service);
    setCapabilities(null);
    setError('');
    const timer = window.setTimeout(() => {
      if (!allowed) return;
      service
        .capabilities(controller.signal)
        .then((value) => {
          if (active) setCapabilities(value);
        })
        .catch((reason) => {
          if (active) setError(monitoringError(reason));
        });
    }, 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
      controller.abort();
      service.dispose();
    };
  }, [allowed, currentUser.id, page, refresh]);
  const module = moduleForPage(page);
  const permissionDenied =
    !allowed ||
    (capabilities && page !== 'live-view' && !capabilities.modules[module]);
  const enabled =
    capabilities &&
    (page === 'live-view'
      ? capabilities.live_view.control_status === 'available'
      : capabilities.modules[module]?.read_status === 'available');
  return (
    <div className="ops monitoring-page">
      <div className="ops__heading">
        <div>
          <p className="page__eyebrow">
            {pages[page].group.toUpperCase()} /{' '}
            {pages[page].label.toUpperCase()}
          </p>
          <h1 ref={headingRef} tabIndex={-1}>
            {pages[page].label}
          </h1>
          <p className="page__description">
            {page === 'attendance'
              ? 'Recorded manual attendance and auditable corrections.'
              : page === 'live-view'
                ? 'Authorized session requests. Streaming and endpoint consent transport are unavailable.'
                : 'Authorized stored observations. Agent collection is not implemented.'}
          </p>
        </div>
        <div className="ops-actions">
          <button onClick={() => setRefresh((v) => v + 1)}>
            Check availability
          </button>
        </div>
      </div>
      {permissionDenied ? (
        <AvailabilityState title="Permission denied" icon="lock">
          <p>This monitoring module is restricted to authorized accounts.</p>
        </AvailabilityState>
      ) : error ? (
        <AvailabilityState
          title={`${pages[page].label} availability could not be confirmed`}
          icon={pages[page].icon}
        >
          <p role="alert" className="ops-error">
            {error}
          </p>
          <p>
            No monitoring records have been loaded. Use Check availability to
            retry.
          </p>
        </AvailabilityState>
      ) : !capabilities || !client ? (
        <AvailabilityState
          title="Checking availability"
          icon={pages[page].icon}
          busy
        >
          <p role="status">Checking monitoring availability…</p>
        </AvailabilityState>
      ) : !enabled ? (
        <AvailabilityState
          title="Monitoring foundation disabled"
          icon={pages[page].icon}
        >
          <p className="ops-kicker">{pages[page].label} · FEATURE DISABLED</p>
          <p>
            This environment requires separately approved migration and feature
            activation. No monitoring data read or mutation has been requested.
            This is not an empty collected dataset.
          </p>
          <p>
            {page === 'attendance'
              ? 'Authorized manual records and corrections require the attendance foundation. Device heartbeats never imply attendance.'
              : page === 'live-view'
                ? 'Only approved session contracts are supported. Streaming, remote control and endpoint consent transport are unavailable.'
                : page === 'screenshots'
                  ? 'Private image access requires authorization and auditing. This console does not capture screens.'
                  : page === 'productivity'
                    ? 'Aggregates require validated observations. Missing data is not an employee productivity score.'
                    : page === 'apps-urls'
                      ? 'Application and domain summaries require approved stored observations. Browser history collection is unavailable.'
                      : page === 'usb-events'
                        ? 'Only authorized, masked USB observations can be displayed. Device-side collection is unavailable.'
                        : 'Timelines require validated stored observations. Active and idle collection is unavailable.'}
          </p>
          <p className="ops-hint">
            Ask your administrator to review availability. Opening this page
            does not activate monitoring.
          </p>
        </AvailabilityState>
      ) : page === 'live-view' ? (
        <LiveView
          client={client}
          canRequest={
            capabilities.live_view.can_request && currentUser.is_super_admin
          }
        />
      ) : (
        <>
          <section
            className="product-callout monitoring-notice"
            aria-label="Data availability"
          >
            <strong>
              {page === 'attendance'
                ? 'Manual source only'
                : 'Stored observations only'}
            </strong>
            <p>
              {page === 'attendance'
                ? 'Attendance is entered explicitly by authorized operators. Device heartbeats never imply attendance.'
                : 'Records are stored operator imports or device submissions. Native endpoint collection is not qualified. Missing data is not inactivity or poor performance.'}
            </p>
            <p>
              {module === 'attendance'
                ? 'Attendance and correction retention awaits an approved business policy.'
                : 'Stored expiry is enforced on reads; purge is an authorized manual backend operation. No automatic retention job is installed.'}
            </p>
          </section>
          <MonitoringDirectory
            key={`${page}-${refresh}`}
            page={page}
            module={module}
            client={client}
            currentUser={currentUser}
          />
        </>
      )}
    </div>
  );
}
