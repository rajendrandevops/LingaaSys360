import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import './toast.css';

type Tone = 'success' | 'error';
type ToastMessage = { id: number; message: string; tone: Tone };
type ToastContextValue = { notify: (message: string, tone?: Tone) => void };
const ToastContext = createContext<ToastContextValue | null>(null);
let nextId = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [messages, setMessages] = useState<ToastMessage[]>([]);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const dismiss = useCallback(
    (id: number) =>
      setMessages((items) => items.filter((item) => item.id !== id)),
    [],
  );
  const notify = useCallback((message: string, tone: Tone = 'success') => {
    const id = ++nextId;
    setMessages((items) => [...items.slice(-2), { id, message, tone }]);
  }, []);
  useEffect(() => {
    if (!messages.length) {
      setHovered(false);
      setFocused(false);
      return;
    }
    if (hovered || focused) return;
    const timers = messages.map(({ id }) =>
      window.setTimeout(() => dismiss(id), 4500),
    );
    return () => timers.forEach(window.clearTimeout);
  }, [messages, dismiss, hovered, focused]);
  return (
    <ToastContext.Provider value={{ notify }}>
      {children}
      <div
        className="toast-stack"
        role="region"
        aria-label="Notifications"
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onFocusCapture={() => setFocused(true)}
        onBlurCapture={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null))
            setFocused(false);
        }}
      >
        {messages.map(({ id, message, tone }) => (
          <div
            key={id}
            className={`toast toast--${tone}`}
            role={tone === 'error' ? 'alert' : 'status'}
          >
            <span className="toast__symbol" aria-hidden="true">
              {tone === 'success' ? '✓' : '!'}
            </span>
            <span>{message}</span>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => dismiss(id)}
            >
              ×
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  const context = useContext(ToastContext);
  if (!context) throw new Error('ToastProvider is missing.');
  return context.notify;
}
