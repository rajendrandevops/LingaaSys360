/** Reserved for pending API requests. Empty operational states should not appear to load forever. */
export default function Skeleton({ lines = 3 }: { lines?: number }) {
  return (
    <div role="status" aria-label="Loading" className="skeleton-stack">
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className="skeleton"
          style={{ width: `${100 - index * 13}%` }}
        />
      ))}
    </div>
  );
}
