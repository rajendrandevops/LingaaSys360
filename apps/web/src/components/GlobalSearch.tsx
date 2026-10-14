import { useEffect, useState } from 'react';
import SearchInput from './SearchInput';
import {
  api,
  apiErrorMessage,
  hasAccessToken,
  type SearchResult,
} from '../lib/api/client';

export default function GlobalSearch({
  compact = false,
}: {
  compact?: boolean;
}) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [results, setResults] = useState<SearchResult[]>([]);
  const [state, setState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [message, setMessage] = useState('');

  useEffect(() => {
    const needle = query.trim();
    if (needle.length < 2 || !hasAccessToken()) {
      setResults([]);
      setState('idle');
      return;
    }
    let current = true;
    const timer = window.setTimeout(async () => {
      setState('loading');
      try {
        const records = await api.search(needle);
        if (!current) return;
        setResults(records);
        setState('idle');
        setMessage('');
      } catch (error) {
        if (!current) return;
        setResults([]);
        setState('error');
        setMessage(apiErrorMessage(error));
      }
    }, 220);
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [query]);

  const needle = query.trim();
  return (
    <div
      className={`global-search${compact ? ' global-search--compact' : ''}`}
      onKeyDown={(event) => {
        if (event.key === 'Escape') {
          setOpen(false);
          (event.target as HTMLElement).blur();
        }
      }}
    >
      <SearchInput
        compact={compact}
        label={
          compact
            ? 'Global employee and device search'
            : 'Find a managed device or employee'
        }
        id={compact ? 'top-search' : 'dashboard-search'}
        autoComplete="off"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        placeholder={
          compact
            ? 'Search Employee ID or device'
            : 'Search Employee ID, hostname, IP or device ID'
        }
        aria-controls={
          compact ? 'top-search-results' : 'dashboard-search-results'
        }
        aria-expanded={open && needle.length >= 2}
      />
      {open && needle.length >= 2 && (
        <div
          className="global-search__results"
          id={compact ? 'top-search-results' : 'dashboard-search-results'}
          role="status"
        >
          {!hasAccessToken() ? (
            <p>Sign in to search persisted employee and device records.</p>
          ) : state === 'loading' ? (
            <p>Searching persisted records…</p>
          ) : state === 'error' ? (
            <p>{message}</p>
          ) : results.length ? (
            results.map((result) => (
              <a
                key={`${result.kind}-${result.id}`}
                href={`#${result.href}`}
                onClick={() => {
                  setOpen(false);
                  setQuery('');
                }}
              >
                <strong>{result.title}</strong>
                <span>
                  {result.kind === 'employee' ? 'Employee' : 'Device'} ·{' '}
                  {result.subtitle}
                </span>
              </a>
            ))
          ) : (
            <p>No matching persisted employee or device found.</p>
          )}
        </div>
      )}
    </div>
  );
}
