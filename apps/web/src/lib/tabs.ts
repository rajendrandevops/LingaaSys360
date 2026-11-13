import {
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent,
  type MouseEvent,
} from 'react';

export type TabOption<T extends string> = {
  value: T;
  disabled?: boolean;
  hidden?: boolean;
};

export function nextTab<T extends string>(
  options: readonly TabOption<T>[],
  current: T,
  key: string,
  orientation: 'horizontal' | 'vertical' = 'horizontal',
): T | null {
  const enabled = options.filter((item) => !item.disabled && !item.hidden);
  if (!enabled.length) return null;
  if (key === 'Home') return enabled[0].value;
  if (key === 'End') return enabled[enabled.length - 1].value;
  const forward = orientation === 'vertical' ? 'ArrowDown' : 'ArrowRight';
  const backward = orientation === 'vertical' ? 'ArrowUp' : 'ArrowLeft';
  if (key !== forward && key !== backward) return null;
  const index = enabled.findIndex((item) => item.value === current);
  return enabled[
    index < 0
      ? key === forward
        ? 0
        : enabled.length - 1
      : (index + (key === forward ? 1 : -1) + enabled.length) % enabled.length
  ].value;
}

// A short-lived UI-only handoff preserves focus when a route intentionally
// remounts its form. It does not retain form, authentication or session state.
const pendingFocus = new WeakMap<
  Document,
  { group: string; value: string; expires: number }
>();

export function useTabs<T extends string>(
  selected: T,
  options: readonly TabOption<T>[],
  onSelect: (value: T) => void,
  {
    orientation = 'horizontal',
    automatic = false,
    restoreFocusKey,
  }: {
    orientation?: 'horizontal' | 'vertical';
    automatic?: boolean;
    restoreFocusKey?: string;
  } = {},
) {
  const prefix = useId();
  const list = useRef<HTMLDivElement>(null);
  const buttons = useRef(new Map<T, HTMLButtonElement>());
  const lastFocused = useRef<HTMLButtonElement | null>(null);
  const previous = useRef(selected);
  const select = useRef(onSelect);
  select.current = onSelect;
  const enabled = options.filter((item) => !item.disabled && !item.hidden);
  const active =
    enabled.find((item) => item.value === selected)?.value ?? enabled[0]?.value;
  const [focused, setFocused] = useState(active);
  const tabId = (value: T) => `${prefix}-tab-${encodeURIComponent(value)}`;
  const focusTab = (value: T) => {
    const button = buttons.current.get(value);
    button?.focus();
    button?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };

  useLayoutEffect(() => {
    const node = list.current;
    if (!node) return;
    const document = node.ownerDocument;
    const pending = pendingFocus.get(document);
    const restore =
      pending &&
      pending.group === restoreFocusKey &&
      pending.value === selected &&
      pending.expires >= Date.now();
    if (pending && (restore || pending.expires < Date.now()))
      pendingFocus.delete(document);
    const inside = node.contains(document.activeElement);
    const removed = lastFocused.current && !lastFocused.current.isConnected;
    const unavailable = !enabled.some((item) => item.value === focused);
    if (restore || previous.current !== selected || unavailable || removed) {
      setFocused(active);
      if (active && (restore || inside || removed)) focusTab(active);
    }
    previous.current = selected;
    if (active && active !== selected) select.current(active);
  });

  return {
    listProps: {
      ref: list,
      role: 'tablist' as const,
      'aria-orientation': orientation,
      onBlur: (event: FocusEvent<HTMLDivElement>) => {
        if (!event.currentTarget.contains(event.relatedTarget)) {
          lastFocused.current = null;
          setFocused(active);
        }
      },
    },
    getTabProps(value: T) {
      const option = options.find((item) => item.value === value);
      const available = Boolean(option && !option.disabled && !option.hidden);
      return {
        ref: (node: HTMLButtonElement | null) => {
          if (node) buttons.current.set(value, node);
          else buttons.current.delete(value);
        },
        type: 'button' as const,
        role: 'tab' as const,
        id: tabId(value),
        'aria-controls': `${prefix}-panel`,
        'aria-selected': selected === value,
        tabIndex: available && value === (focused ?? active) ? 0 : -1,
        disabled: Boolean(option?.disabled),
        hidden: Boolean(option?.hidden),
        onFocus: (event: FocusEvent<HTMLButtonElement>) => {
          lastFocused.current = event.currentTarget;
          setFocused(value);
        },
        onClick: (event: MouseEvent<HTMLButtonElement>) => {
          if (!available) {
            event.preventDefault();
            return;
          }
          setFocused(value);
          if (restoreFocusKey && value !== selected) {
            pendingFocus.set(event.currentTarget.ownerDocument, {
              group: restoreFocusKey,
              value,
              expires: Date.now() + 1000,
            });
          }
          select.current(value);
        },
        onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => {
          if (!available) {
            event.preventDefault();
            return;
          }
          const next = nextTab(options, value, event.key, orientation);
          if (!next) return; // Enter and Space use the native button click.
          event.preventDefault();
          setFocused(next);
          focusTab(next);
          if (automatic) select.current(next);
        },
      };
    },
    panelProps: {
      id: `${prefix}-panel`,
      role: 'tabpanel' as const,
      'aria-labelledby': active ? tabId(active) : undefined,
      tabIndex: active ? 0 : -1,
    },
  };
}
