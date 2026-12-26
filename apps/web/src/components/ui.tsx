import type { ReactNode } from 'react';
import { PRODUCT_LOGO, PRODUCT_NAME, PRODUCT_TAGLINE } from '../lib/branding';

const paths = {
  live: (
    <>
      <rect x="3" y="4" width="18" height="14" rx="2" />
      <path d="m10 8 5 3-5 3ZM8 22h8M12 18v4" />
    </>
  ),
  usb: (
    <>
      <path d="M12 19V3m-3 3 3-3 3 3M12 14l6-4V7M12 17l-6-4v-3" />
      <circle cx="12" cy="21" r="2" />
      <circle cx="6" cy="8" r="2" />
      <rect x="16" y="3" width="4" height="4" rx="0.5" />
    </>
  ),
  image: (
    <>
      <rect x="3" y="3" width="18" height="18" rx="2" />
      <circle cx="8" cy="8" r="1.5" />
      <path d="m3 17 5-5 4 4 4-6 5 7" />
    </>
  ),
  roles: (
    <>
      <path d="M12 2 4 5v6c0 5 4 9 8 11 4-2 8-6 8-11V5Z" />
      <circle cx="11" cy="10" r="2" />
      <path d="m12.5 11.5 4 4m-2-2 1.5-1.5" />
    </>
  ),
  agent: (
    <>
      <rect x="6" y="6" width="12" height="12" rx="2" />
      <path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
  audit: (
    <>
      <path d="M13 21H5V3h14v9M8 7h8M8 11h5M8 15h2" />
      <circle cx="17" cy="17" r="3" />
      <path d="m19 19 3 3" />
    </>
  ),
  pin: <path d="m8 3 8 0-1 6 4 4v2h-6v7l-2-4v-3H5v-2l4-4Z" />,
  moon: <path d="M20.5 14a9 9 0 0 1-11-11A9 9 0 1 0 20.5 14Z" />,
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M19 5l-1.5 1.5m-11 11L5 19" />
    </>
  ),
  user: (
    <>
      <circle cx="12" cy="8" r="3" />
      <path d="M5 21v-2a7 7 0 0114 0v2Z" />
    </>
  ),
  lock: (
    <>
      <rect x="5" y="10" width="14" height="11" rx="2" />
      <path d="M8 10V7a4 4 0 018 0v3M12 14v3" />
    </>
  ),
  online: (
    <>
      <path d="M3 8a14 14 0 0118 0M6 12a9 9 0 0112 0M9 16a4 4 0 016 0" />
      <circle cx="12" cy="20" r="1" />
    </>
  ),
  offline: (
    <>
      <path d="m3 3 18 18M3 8a14 14 0 012-.9M9 5a14 14 0 0112 3M6 12a9 9 0 012-1M13 10a9 9 0 015 2M9 16a4 4 0 016 0" />
      <circle cx="12" cy="20" r="1" />
    </>
  ),
  dashboard: (
    <>
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </>
  ),
  people: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3 20v-1a6 6 0 0 1 12 0v1H3Z" />
      <path d="M17 5.5a3 3 0 0 1 0 5.8M18 15a5 5 0 0 1 3 4.6V20" />
    </>
  ),
  departments: (
    <>
      <rect x="8" y="2.5" width="8" height="5" rx="1" />
      <rect x="2" y="16.5" width="7" height="5" rx="1" />
      <rect x="15" y="16.5" width="7" height="5" rx="1" />
      <path d="M12 7.5v5M5.5 16.5v-4h13v4" />
    </>
  ),
  devices: (
    <>
      <rect x="3" y="4" width="18" height="13" rx="2" />
      <path d="M8 21h8M12 17v4" />
    </>
  ),
  attendance: (
    <>
      <rect x="3" y="4" width="18" height="17" rx="2" />
      <path d="M7 2v4M17 2v4M3 10h18m-12 5 2 2 4-4" />
    </>
  ),
  activity: <path d="M2 12h4l3-7 5 14 3-7h5" />,
  globe: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" />
    </>
  ),
  productivity: (
    <>
      <path d="M3 20V4M3 20h18M7 15l4-4 3 2 6-7" />
      <path d="M17 6h3v3" />
    </>
  ),
  alerts: (
    <>
      <path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9ZM10 21h4" />
    </>
  ),
  policies: (
    <>
      <path d="M12 2 4 5v6c0 5 3.4 8.6 8 11 4.6-2.4 8-6 8-11V5l-8-3Z" />
      <path d="m9 12 2 2 4-4" />
    </>
  ),
  reports: (
    <>
      <path d="M5 2h10l4 4v16H5a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Z" />
      <path d="M15 2v5h4M7 11h8M7 15h8M7 19h5" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="m9 3 1-1h4l1 3 2 1 3-.5 2 3.5-2 2v2l2 2-2 3.5-3-.5-2 1-1 3h-4l-1-3-2-1-3 .5-2-3.5 2-2v-2l-2-2 2-3.5 3 .5 2-1Z" />
    </>
  ),
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  chevron: <path d="m9 6 6 6-6 6" />,
  layers: (
    <>
      <path d="m12 3 9 5-9 5-9-5 9-5ZM3 12l9 5 9-5M3 16l9 5 9-5" />
    </>
  ),
  spark: (
    <>
      <path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8L12 2ZM19 17l.7 1.3L21 19l-1.3.7L19 21l-.7-1.3L17 19l1.3-.7L19 17Z" />
    </>
  ),
};

export type IconName = keyof typeof paths;

export function AvailabilityState({
  title,
  icon,
  children,
  busy = false,
}: {
  title: string;
  icon: IconName;
  children: ReactNode;
  busy?: boolean;
}) {
  return (
    <section
      className="ops-panel availability-state"
      aria-busy={busy || undefined}
    >
      <span className="availability-state__icon">
        <Icon name={icon} size={26} />
      </span>
      <div>
        <h2>{title}</h2>
        {children}
      </div>
    </section>
  );
}

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {paths[name]}
    </svg>
  );
}

/** Original approved PNG; responsive containment never edits or crops the artwork. */
export function BrandLogo({
  symbol = false,
  src,
  organizationName = PRODUCT_NAME,
}: {
  symbol?: boolean;
  src?: string | null;
  organizationName?: string;
}) {
  return (
    <span
      className={`brand-logo${symbol && !src ? ' brand-logo--symbol' : ''}${src ? ' brand-logo--custom' : ' brand-logo--official'}`}
    >
      <img
        src={src || PRODUCT_LOGO}
        alt={
          src
            ? `${organizationName} logo`
            : `${PRODUCT_NAME} — ${PRODUCT_TAGLINE}`
        }
        width={2172}
        height={724}
        decoding="async"
        fetchPriority="high"
      />
    </span>
  );
}

export function Pill({
  children,
  tone,
}: {
  children: ReactNode;
  tone: 'accent' | 'quiet';
}) {
  return <span className={`pill pill--${tone}`}>{children}</span>;
}

export function Panel({
  title,
  icon,
  children,
}: {
  title: string;
  icon: IconName;
  children: ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel__heading">
        <span className="panel__icon">
          <Icon name={icon} size={18} />
        </span>
        <h2>{title}</h2>
      </div>
      {children}
    </section>
  );
}
