import { api, ApiError, clearAccessToken } from './api/client';

/** Server deadlines survive reloads. Polls inspect validity; only gestures renew it. */
export function watchSession(onRemoteLogout: (message: string) => void) {
  const channel =
    typeof BroadcastChannel === 'undefined'
      ? null
      : new BroadcastChannel('lingaasys-session');
  let stopped = false;
  let deadline = 0;
  let expiryTimer = 0;
  let activityTimer = 0;
  let lastSent = 0;
  let sequence = 0;
  let applied = 0;
  let activityInFlight = false;
  let pendingActivity = false;

  async function synchronize(activity = false) {
    const id = ++sequence;
    try {
      const state = await (activity ? api.activity() : api.session());
      if (stopped || id < applied) return;
      applied = id;
      deadline = Date.now() + state.remaining_seconds * 1000;
      window.clearTimeout(expiryTimer);
      expiryTimer = window.setTimeout(
        () => void synchronize(),
        Math.max(50, deadline - Date.now()),
      );
      if (activity) channel?.postMessage('activity');
    } catch (error) {
      if (stopped) return;
      if (error instanceof ApiError && error.status === 401) return;
      if (deadline && Date.now() >= deadline) {
        clearAccessToken();
        onRemoteLogout('Session expired. Reconnect and sign in again.');
      }
      // A transient failure during initialization must not pretend the user logged out.
    }
  }

  async function sendActivity() {
    if (stopped || activityInFlight) return;
    pendingActivity = false;
    activityInFlight = true;
    lastSent = Date.now();
    await synchronize(true);
    activityInFlight = false;
    if (!stopped && pendingActivity) queueActivity();
  }
  function queueActivity() {
    pendingActivity = true;
    if (activityInFlight || activityTimer) return;
    const delay = Math.max(0, 1000 - (Date.now() - lastSent));
    if (!delay) void sendActivity();
    else
      activityTimer = window.setTimeout(() => {
        activityTimer = 0;
        void sendActivity();
      }, delay);
  }
  function activity(event: Event) {
    if (event.isTrusted) queueActivity();
  }
  function changed(event: Event) {
    const kind = (event as CustomEvent<string>).detail;
    channel?.postMessage(kind);
    if (kind !== 'logout') void synchronize();
  }
  if (channel)
    channel.onmessage = (event) => {
      if (event.data === 'logout') {
        clearAccessToken();
        window.sessionStorage.setItem('lingaasys-signed-out', 'true');
        onRemoteLogout('Signed out in another tab.');
      } else if (event.data === 'activity' || event.data === 'policy')
        void synchronize();
    };
  const events = ['pointerdown', 'keydown', 'touchstart', 'wheel'];
  events.forEach((name) =>
    window.addEventListener(name, activity, { passive: true }),
  );
  window.addEventListener('lingaasys-session-change', changed);
  const poll = window.setInterval(() => void synchronize(), 15000);
  void synchronize();
  return () => {
    stopped = true;
    events.forEach((name) => window.removeEventListener(name, activity));
    window.removeEventListener('lingaasys-session-change', changed);
    window.clearTimeout(expiryTimer);
    window.clearTimeout(activityTimer);
    window.clearInterval(poll);
    channel?.close();
  };
}
