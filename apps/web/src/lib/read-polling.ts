/** One visible workspace owns one read. No transport retries or cross-user cache. */
export function pollRead<T>({
  load,
  onStart,
  onValue,
  onError,
  onSettled,
  initialDelay = 0,
  interval = 30000,
  enabled = true,
}: {
  load: (signal: AbortSignal) => Promise<T>;
  onStart: () => void;
  onValue: (value: T) => void;
  onError: (reason: unknown) => boolean;
  onSettled: () => void;
  initialDelay?: number;
  interval?: number;
  enabled?: boolean;
}) {
  let active = true;
  let running = false;
  let blocked = false;
  let resume = false;
  let timer = 0;
  let controller: AbortController | null = null;
  const visible = () => document.visibilityState === 'visible';
  const schedule = (delay: number) => {
    window.clearTimeout(timer);
    if (active && enabled && !blocked && visible())
      timer = window.setTimeout(() => void run(), delay);
  };
  async function run() {
    if (!active || !enabled || blocked || !visible() || running) return;
    running = true;
    resume = false;
    const owner = new AbortController();
    controller = owner;
    onStart();
    try {
      const value = await load(owner.signal);
      if (active && !owner.signal.aborted) onValue(value);
    } catch (reason) {
      if (active && !owner.signal.aborted) blocked = !onError(reason);
    } finally {
      running = false;
      controller = null;
      if (active) {
        onSettled();
        schedule(resume ? 0 : interval);
      }
    }
  }
  const visibility = () => {
    window.clearTimeout(timer);
    if (!visible()) controller?.abort();
    else {
      resume = true;
      if (!running) schedule(0);
    }
  };
  document.addEventListener('visibilitychange', visibility);
  schedule(initialDelay);
  return () => {
    active = false;
    window.clearTimeout(timer);
    document.removeEventListener('visibilitychange', visibility);
    controller?.abort();
  };
}
