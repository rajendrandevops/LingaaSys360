import { useEffect, useRef, useState, type FormEvent } from 'react';
import {
  api,
  apiErrorMessage,
  assetUrl,
  type OrganizationProfile,
} from '../lib/api/client';
import './organization-logo.css';

const MAX_BYTES = 5 * 1024 * 1024;
const MIME_TYPES = new Set(['image/png', 'image/jpeg', 'image/webp']);

export default function OrganizationLogoForm({
  profile,
  canUpload,
  onSaved,
}: {
  profile: OrganizationProfile | null;
  canUpload: boolean;
  onSaved: (profile: OrganizationProfile) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  const [previewFailed, setPreviewFailed] = useState(false);
  const [revision, setRevision] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const inFlight = useRef(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => setPreviewFailed(false), [profile?.updated_at, revision]);
  const preview = profile?.logo_url
    ? `${assetUrl(profile.logo_url)}?v=${encodeURIComponent(profile.updated_at)}&preview=${revision}`
    : null;

  function choose(selected: File | null) {
    setError('');
    setSuccess('');
    setFile(null);
    if (!selected) return;
    if (!MIME_TYPES.has(selected.type)) {
      setError('Choose a PNG, JPEG or WebP file.');
    } else if (!selected.size || selected.size > MAX_BYTES) {
      setError('Choose a non-empty image no larger than 5 MiB.');
    } else {
      setFile(selected);
      return;
    }
    if (input.current) input.current.value = '';
  }

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!canUpload || !file || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError('');
    setSuccess('');
    try {
      const saved = await api.uploadLogo(file);
      if (!mounted.current) return;
      onSaved(saved);
      setRevision((value) => value + 1);
      setSuccess('Logo uploaded and validated.');
      setFile(null);
      if (input.current) input.current.value = '';
    } catch (reason) {
      if (mounted.current) setError(apiErrorMessage(reason));
    } finally {
      inFlight.current = false;
      if (mounted.current) setBusy(false);
    }
  }

  return (
    <form
      className="product-form organization-logo-form"
      onSubmit={(event) => void upload(event)}
      aria-label="Organization logo"
      aria-busy={busy}
    >
      <h2>Organization logo</h2>
      {preview ? (
        <div className="organization-logo-preview">
          <img
            src={preview}
            alt="Current saved organization logo"
            onError={() => setPreviewFailed(true)}
            onLoad={() => setPreviewFailed(false)}
          />
          {previewFailed && (
            <div role="status">
              <p>The saved logo preview could not be loaded.</p>
              <button
                type="button"
                onClick={() => setRevision((value) => value + 1)}
              >
                Retry preview
              </button>
            </div>
          )}
        </div>
      ) : (
        <p>
          No organization override. Approved LingaaSys∞ branding remains in use.
        </p>
      )}
      <p id="organization-logo-help" className="ops-hint">
        Static PNG, JPEG or WebP, up to 5 MiB, 4096 pixels per side and four
        million pixels total. Images are stored as PNG with metadata removed.
      </p>
      {canUpload ? (
        <>
          <label>
            Logo file
            <input
              ref={input}
              type="file"
              accept="image/png,image/jpeg,image/webp"
              aria-describedby="organization-logo-help"
              disabled={busy}
              onChange={(event) => choose(event.target.files?.[0] ?? null)}
            />
          </label>
          <button
            type="submit"
            className="ops-primary"
            disabled={busy || !file}
          >
            {busy ? 'Uploading and validating…' : 'Upload logo'}
          </button>
        </>
      ) : (
        <p>Only the Super Admin can upload an organization logo.</p>
      )}
      {busy && (
        <p role="status" aria-live="polite">
          Uploading and validating…
        </p>
      )}
      {error && (
        <p className="ops-error" role="alert">
          {error}
        </p>
      )}
      {success && (
        <p role="status" aria-live="polite">
          {success}
        </p>
      )}
    </form>
  );
}
