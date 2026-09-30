import { useId, type InputHTMLAttributes } from 'react';

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'type'> & {
  label: string;
  compact?: boolean;
};

export default function SearchInput({
  label,
  compact = false,
  id,
  ...input
}: Props) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  return (
    <label
      className={`search-input${compact ? ' search-input--compact' : ''}`}
      htmlFor={inputId}
    >
      <span className={compact ? 'sr-only' : undefined}>{label}</span>
      <span className="search-input__field">
        <span className="search-input__icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" focusable="false">
            <circle cx="11" cy="11" r="6" />
            <path d="m16 16 4 4" />
          </svg>
        </span>
        <input id={inputId} type="search" {...input} />
      </span>
    </label>
  );
}
