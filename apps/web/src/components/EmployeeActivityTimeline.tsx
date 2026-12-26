import { useEffect, useState } from 'react';
import { ApiError } from '../lib/api/client';
import { MonitoringClient } from '../lib/api/monitoring';
import { monitoringError } from '../lib/monitoring';
import { formatIstTimestamp } from '../lib/date-time';
import {
  calculateTimeline,
  sampleActivity,
  type ActivityState,
  type EmployeeActivity,
} from '../lib/activity-timeline';

const labels: Record<ActivityState, string> = {
  ACTIVE: 'Active',
  IDLE: 'Idle',
  LOCKED: 'Locked',
  BREAK: 'Break',
  OFFLINE: 'Offline',
  UNKNOWN: 'Unobserved',
};
function clock(value: string | number | null) {
  return formatIstTimestamp(value, 'Not recorded');
}
function duration(milliseconds: number) {
  const minutes = Math.round(milliseconds / 60_000);
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`;
}

export default function EmployeeActivityTimeline({
  employeeId,
}: {
  employeeId: string;
}) {
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [preview, setPreview] = useState(false);
  const [record, setRecord] = useState<EmployeeActivity | null>(null);
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>(
    'loading',
  );
  const [error, setError] = useState('');
  useEffect(() => {
    let current = true;
    const client = new MonitoringClient();
    const controller = new AbortController();
    setStatus('loading');
    setError('');
    setRecord(null);
    const timer = window.setTimeout(() => {
      void client
        .capabilities(controller.signal)
        .then(async (capabilities) => {
          if (!current) return;
          const capability = capabilities.modules.activity;
          if (!capability)
            throw new ApiError(
              'Activity access is restricted.',
              403,
              'forbidden',
            );
          if (capability.read_status !== 'available')
            throw new ApiError(
              'Monitoring is disabled.',
              409,
              'capability_unavailable',
            );
          const result = await client.employeeActivity(
            employeeId,
            date,
            controller.signal,
          );
          if (!current) return;
          // Never render a response for another employee or day.
          if (
            result.employee_id !== employeeId ||
            result.date !== date ||
            result.time_zone !== 'UTC'
          )
            throw new Error(
              'Activity response did not match the selected employee and date.',
            );
          setRecord(result);
          setStatus('ready');
        })
        .catch((requestError) => {
          if (!current) return;
          setStatus('error');
          setError(monitoringError(requestError));
        });
    }, 0);
    return () => {
      current = false;
      window.clearTimeout(timer);
      controller.abort();
      client.dispose();
    };
  }, [employeeId, date]);

  const shown = preview ? sampleActivity(employeeId, date) : record;
  const timeline = shown ? calculateTimeline(shown.intervals, date) : null;
  const span =
    timeline?.first !== null && timeline?.last !== null
      ? (timeline?.last ?? 0) - (timeline?.first ?? 0)
      : 0;
  return (
    <div className="emp360__timeline">
      <div className="emp360__timeline-controls">
        <label htmlFor="employee-activity-date">
          Date (UTC)
          <input
            id="employee-activity-date"
            type="date"
            value={date}
            onChange={(event) => {
              if (/^\d{4}-\d{2}-\d{2}$/.test(event.target.value))
                setDate(event.target.value);
            }}
          />
        </label>
        <p className="emp360__hint">
          The activity API selects a UTC calendar day. Event times are shown in
          IST; an IST day filter is not available yet.
        </p>
        <button
          type="button"
          className="emp360__back"
          aria-pressed={preview}
          onClick={() => setPreview((value) => !value)}
        >
          {preview ? 'Hide sample preview' : 'Show sample preview'}
        </button>
      </div>
      {preview && (
        <p className="emp360__sample" role="status">
          Sample data · Illustration only. No agent telemetry or database
          record.
        </p>
      )}
      {!preview && status === 'loading' && (
        <p role="status">Loading employee activity…</p>
      )}
      {!preview && status === 'error' && (
        <p className="emp360__error" role="alert">
          {error}
        </p>
      )}
      {!preview && status === 'ready' && !record?.intervals.length && (
        <div className="emp360__empty">
          <h3>No activity recorded for this employee</h3>
          <p>
            Endpoint activity collection is not implemented. Missing data is not
            counted as idle or break time.
          </p>
        </div>
      )}
      {shown &&
        timeline &&
        (shown.system_boot_at ||
          shown.session_login_at ||
          shown.first_activity_at ||
          shown.last_activity_at ||
          timeline.first !== null) && (
          <div className="emp360__timeline-moments">
            <div>
              <span>System boot</span>
              <strong>{clock(shown.system_boot_at)}</strong>
            </div>
            <div>
              <span>Session login</span>
              <strong>{clock(shown.session_login_at)}</strong>
            </div>
            <div>
              <span>First activity</span>
              <strong>
                {clock(shown.first_activity_at ?? timeline.first)}
              </strong>
            </div>
            <div>
              <span>Last activity</span>
              <strong>{clock(shown.last_activity_at ?? timeline.last)}</strong>
            </div>
          </div>
        )}
      {shown && timeline && timeline.segments.length > 0 && (
        <>
          <p className="emp360__hint">
            Interval timeline · {clock(timeline.first)} to{' '}
            {clock(timeline.last)}
          </p>
          <div
            className="emp360__timeline-bar"
            aria-label="Activity intervals for the selected UTC day; times shown in IST"
          >
            {timeline.segments.map((segment) => (
              <button
                key={`${segment.start}-${segment.end}`}
                type="button"
                className={`emp360__timeline-segment emp360__timeline-segment--${segment.state.toLowerCase()}`}
                style={{
                  width: `${((segment.end - segment.start) / span) * 100}%`,
                }}
                title={`${labels[segment.state]} · ${clock(segment.start)}–${clock(segment.end)} · ${duration(segment.end - segment.start)}${segment.conflict ? ' · conflicting observations' : ''}`}
                aria-label={`${labels[segment.state]} from ${clock(segment.start)} to ${clock(segment.end)}${segment.conflict ? ', conflicting observations' : ''}`}
              />
            ))}
          </div>
          <div className="emp360__timeline-summary">
            {(
              [
                'ACTIVE',
                'IDLE',
                'LOCKED',
                'BREAK',
                'OFFLINE',
                'UNKNOWN',
              ] as const
            ).map((state) => (
              <div key={state}>
                <span>{labels[state]}</span>
                <strong>{duration(timeline.durationMs[state])}</strong>
              </div>
            ))}
            <div>
              <span>Total observed</span>
              <strong>{duration(timeline.observedMs)}</strong>
            </div>
          </div>
          <ol
            className="emp360__timeline-list"
            aria-label="Activity interval details"
          >
            {timeline.segments.map((segment) => (
              <li key={`${segment.start}-${segment.end}`}>
                <strong>
                  {labels[segment.state]}
                  {segment.conflict ? ' · conflicting observations' : ''}
                </strong>
                <span>
                  {clock(segment.start)} to {clock(segment.end)}
                </span>
                <span>{duration(segment.end - segment.start)}</span>
              </li>
            ))}
          </ol>
          <p className="emp360__hint">
            Observed = active + idle + explicitly recorded break. Offline, gaps
            and conflicting intervals are excluded. System uptime is not active
            work.
          </p>
        </>
      )}
    </div>
  );
}
