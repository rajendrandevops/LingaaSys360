import { useEffect, useState } from 'react';
import { addAuthExpiredListener } from '../../lib/api/client';
import type {
  MonitoringClient,
  StoredScreenshot,
} from '../../lib/api/monitoring';
import { monitoringError, timestamp } from '../../lib/monitoring';
import { Dialog } from './shared';

export default function MediaViewer({
  row,
  client,
  onClose,
}: {
  row: StoredScreenshot;
  client: MonitoringClient;
  onClose: () => void;
}) {
  const [url, setUrl] = useState('');
  const [error, setError] = useState('');
  const [expires, setExpires] = useState<number | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    let objectUrl = '';
    let timer = 0;
    const clear = () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      objectUrl = '';
      setUrl('');
    };
    const unsubscribe = addAuthExpiredListener(() => {
      active = false;
      controller.abort();
      clear();
      setError('Session ended. Image access closed.');
    });
    const logout = (event: Event) => {
      if ((event as CustomEvent<string>).detail === 'logout') {
        active = false;
        controller.abort();
        clear();
        setError('Signed out. Image access closed.');
      }
    };
    window.addEventListener('lingaasys-session-change', logout);
    const start = window.setTimeout(
      () =>
        client
          .image(row, controller.signal)
          .then((value) => {
            if (!active) return;
            objectUrl = URL.createObjectURL(value.blob);
            setUrl(objectUrl);
            setExpires(value.expires);
            timer = window.setTimeout(
              () => {
                clear();
                setError(
                  'Image authorization expired. Close and reopen after verifying your identity.',
                );
              },
              Math.max(0, value.expires - Date.now()),
            );
          })
          .catch((reason) => {
            if (active) setError(monitoringError(reason));
          }),
      0,
    );
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(start);
      window.clearTimeout(timer);
      unsubscribe();
      window.removeEventListener('lingaasys-session-change', logout);
      clear();
    };
  }, [client, row]);
  return (
    <Dialog title="Stored screenshot" onClose={onClose}>
      <p>
        Captured {timestamp(row.captured_at)} · {row.width} × {row.height}.
        Stored content only; capture is unavailable.
      </p>
      {error ? (
        <p role="alert" className="ops-error">
          {error}
        </p>
      ) : url ? (
        <img
          className="monitoring-image"
          src={url}
          alt={`Authorized stored screenshot captured ${timestamp(row.captured_at)}`}
        />
      ) : (
        <p role="status">Authorizing private image access…</p>
      )}
      {expires && !error && (
        <p>
          Image access closes at {timestamp(new Date(expires).toISOString())}.
        </p>
      )}
    </Dialog>
  );
}
