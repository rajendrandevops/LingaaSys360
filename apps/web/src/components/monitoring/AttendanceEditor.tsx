import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  api,
  type AdminUser,
  type ApiEmployee,
  type DirectoryPage,
} from '../../lib/api/client';
import {
  type Attendance,
  type AttendanceWrite,
  type MonitoringClient,
} from '../../lib/api/monitoring';
import { attendanceValidation, monitoringError } from '../../lib/monitoring';
import { Dialog, Pager, useFocusError } from './shared';

export default function AttendanceEditor({
  row,
  client,
  currentUser,
  onClose,
  onSaved,
}: {
  row: Attendance | null;
  client: MonitoringClient;
  currentUser: AdminUser;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [draft, setDraft] = useState<AttendanceWrite>({
    employee_id: row?.employee_id ?? '',
    work_date: row?.work_date ?? new Date().toISOString().slice(0, 10),
    time_zone:
      row?.time_zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone,
    clock_in_at: row?.clock_in_at ?? null,
    clock_out_at: row?.clock_out_at ?? null,
    status: row?.status ?? 'present',
    correction_reason: '',
    ...(row ? { expected_revision: row.revision } : {}),
  });
  const [search, setSearch] = useState('');
  const [people, setPeople] = useState<DirectoryPage<ApiEmployee> | null>(null);
  const [personPage, setPersonPage] = useState(1);
  const [personBusy, setPersonBusy] = useState(false);
  const [personError, setPersonError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const lock = useRef(false);
  const errorRef = useFocusError(error);
  const canList =
    !row &&
    (currentUser.is_super_admin ||
      currentUser.permissions.includes('employees:view'));
  useEffect(() => {
    if (!canList) return;
    let active = true;
    setPersonBusy(true);
    setPersonError('');
    const timer = window.setTimeout(
      () =>
        api
          .employeeDirectory({ q: search, status: 'active', page: personPage })
          .then((value) => {
            if (active) setPeople(value);
          })
          .catch((reason) => {
            if (active) {
              setPeople(null);
              setPersonError(monitoringError(reason));
            }
          })
          .finally(() => {
            if (active) setPersonBusy(false);
          }),
      200,
    );
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [canList, search, personPage]);
  const field = <K extends keyof AttendanceWrite>(
    key: K,
    value: AttendanceWrite[K],
  ) => setDraft((v) => ({ ...v, [key]: value }));
  async function save(event: FormEvent) {
    event.preventDefault();
    if (lock.current) return;
    const invalid = attendanceValidation(draft);
    if (invalid || !confirmed) {
      setError(invalid || 'Confirm this manual attendance operation.');
      return;
    }
    lock.current = true;
    setBusy(true);
    setError('');
    try {
      await client.saveAttendance(draft, row?.id);
      onSaved();
    } catch (reason) {
      setError(monitoringError(reason));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={row ? 'Correct manual attendance' : 'Add manual attendance'}
      busy={busy}
      onClose={onClose}
    >
      <p>
        This authorized manual record is audited. No device heartbeat or
        automatic attendance inference is used.
      </p>
      <form onSubmit={(event) => void save(event)}>
        {canList && (
          <fieldset disabled={busy}>
            <legend>Find an authorized employee</legend>
            <label>
              Search employee
              <input
                type="search"
                value={search}
                maxLength={120}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPersonPage(1);
                }}
              />
            </label>
            {personBusy ? (
              <p role="status">Searching employees…</p>
            ) : personError ? (
              <p role="alert">{personError}</p>
            ) : (
              <>
                <label>
                  Select employee
                  <select
                    aria-label="Select employee"
                    value={
                      people?.items.some((p) => p.id === draft.employee_id)
                        ? draft.employee_id
                        : ''
                    }
                    onChange={(e) => field('employee_id', e.target.value)}
                  >
                    <option value="">Choose an active employee</option>
                    {people?.items.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.display_name || p.employee_code} · {p.employee_code}{' '}
                        · {p.department_name}
                      </option>
                    ))}
                  </select>
                </label>
                {people && (
                  <Pager
                    page={personPage}
                    total={people.total}
                    setPage={setPersonPage}
                    busy={personBusy}
                    label="Employee selection"
                  />
                )}
              </>
            )}
          </fieldset>
        )}
        <label>
          Employee UUID
          <input
            required
            readOnly={Boolean(row)}
            value={draft.employee_id}
            disabled={busy}
            onChange={(e) => field('employee_id', e.target.value)}
          />
        </label>
        <label>
          Work date
          <input
            type="date"
            required
            readOnly={Boolean(row)}
            value={draft.work_date}
            disabled={busy}
            onChange={(e) => field('work_date', e.target.value)}
          />
        </label>
        <label>
          IANA time zone
          <input
            required
            readOnly={Boolean(row)}
            maxLength={80}
            value={draft.time_zone}
            disabled={busy}
            onChange={(e) => field('time_zone', e.target.value)}
          />
        </label>
        <label>
          Status
          <select
            aria-label="Status"
            value={draft.status}
            disabled={busy}
            onChange={(e) => {
              field('status', e.target.value as AttendanceWrite['status']);
              if (['absent', 'leave'].includes(e.target.value)) {
                field('clock_in_at', null);
                field('clock_out_at', null);
              }
              if (e.target.value === 'incomplete') field('clock_out_at', null);
            }}
          >
            <option value="present">Present</option>
            <option value="incomplete">Incomplete</option>
            <option value="absent">Absent</option>
            <option value="leave">Leave</option>
          </select>
        </label>
        {['present', 'incomplete'].includes(draft.status) && (
          <label>
            Clock-in (ISO date/time with offset)
            <input
              required
              value={draft.clock_in_at ?? ''}
              placeholder="2026-10-16T09:00:00-07:00"
              disabled={busy}
              onChange={(e) => field('clock_in_at', e.target.value || null)}
            />
          </label>
        )}
        {draft.status === 'present' && (
          <label>
            Clock-out (ISO date/time with offset)
            <input
              required
              value={draft.clock_out_at ?? ''}
              placeholder="2026-10-16T17:00:00-07:00"
              disabled={busy}
              onChange={(e) => field('clock_out_at', e.target.value || null)}
            />
          </label>
        )}
        <p className="ops-hint">
          Use an explicit UTC offset or Z. Clock-in must match the local work
          date in the IANA zone. Ordered shifts may span midnight, up to 36
          hours.
        </p>
        <label>
          Reason
          <textarea
            aria-label="Reason"
            required
            minLength={5}
            maxLength={500}
            value={draft.correction_reason}
            disabled={busy}
            onChange={(e) => field('correction_reason', e.target.value)}
          />
        </label>
        {row && (
          <p>
            Correcting revision {row.revision}. Employee, date and time zone are
            preserved.
          </p>
        )}
        <label className="ops-check">
          <input
            type="checkbox"
            checked={confirmed}
            disabled={busy}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          I confirm this manual record is authorized and accurate.
        </label>
        {error && (
          <p ref={errorRef} tabIndex={-1} className="ops-error" role="alert">
            {error}
          </p>
        )}
        <button
          className="ops-primary"
          disabled={busy || !confirmed}
          aria-busy={busy}
        >
          {busy ? 'Saving…' : 'Save manual attendance'}
        </button>
      </form>
    </Dialog>
  );
}
