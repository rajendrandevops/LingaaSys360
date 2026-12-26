/** Move focus to a stable heading before a retry removes its focused control. */
export default function DirectoryRetryButton({
  children,
  onRetry,
}: {
  children: string;
  onRetry: () => void;
}) {
  return (
    <button
      type="button"
      onClick={(event) => {
        event.currentTarget
          .closest('main')
          ?.querySelector<HTMLHeadingElement>('h1')
          ?.focus();
        onRetry();
      }}
    >
      {children}
    </button>
  );
}
