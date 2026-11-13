import { useEffect, useState } from 'react';
import type {
  Attendance,
  AttendanceRevision,
  MonitoringClient,
  MonitoringResult,
} from '../../lib/api/monitoring';
import { monitoringError, timestamp } from '../../lib/monitoring';
import { Dialog, Pager } from './shared';

export default function AttendanceHistory({
  row,
  client,
  onClose,
}: {
  row: Attendance;
  client: MonitoringClient;
  onClose: () => void;
}) {
  const [data, setData] = useState<MonitoringResult<AttendanceRevision> | null>(
    null,
  );
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setData(null);
    setError('');
    const timer = window.setTimeout(
      () =>
        client
          .history(row.id, page, controller.signal)
          .then((value) => {
            if (active) setData(value);
          })
          .catch((reason) => {
            if (active) setError(monitoringError(reason));
          })
          .finally(() => {
            if (active) setLoading(false);
          }),
      0,
    );
    return () => {
      active = false;
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [client, row.id, page]);
  return (
    <Dialog title="Attendance correction history" onClose={onClose}>
      <p>
        Employee {row.employee_id} · {row.work_date}. Saved revisions are
        immutable.
      </p>
      {error && (
        <p role="alert" className="ops-error">
          {error}
        </p>
      )}
      {loading && <p role="status">Loading history…</p>}
      {data && (
        <>
          <ol className="monitoring-timeline">
            {data.items.map((item) => (
              <li key={item.revision}>
                <h3>
                  Revision {item.revision} · {item.snapshot.status}
                </h3>
                <p>{timestamp(item.created_at)}</p>
                <p>{item.reason}</p>
                <p>
                  Clock-in: {timestamp(item.snapshot.clock_in_at)}
                  <br />
                  Clock-out: {timestamp(item.snapshot.clock_out_at)}
                </p>
                <p>
                  Source: {item.snapshot.source} · Time zone:{' '}
                  {item.snapshot.time_zone}
                </p>
              </li>
            ))}
          </ol>
          {!data.items.length && <p>No revisions available.</p>}
          <Pager
            page={data.page}
            total={data.total}
            size={data.page_size}
            busy={loading}
            setPage={setPage}
            label="Attendance history"
          />
        </>
      )}
    </Dialog>
  );
}
