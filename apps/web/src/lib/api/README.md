# Browser API boundary

`client.ts` is the only browser-to-FastAPI transport layer. It uses
`VITE_API_BASE_URL` (default `http://127.0.0.1:8000/api/v1`) and normalizes the
backend data/error envelopes.

The bearer session token is held in module memory and is cleared on sign-out or
page reload. It is never written to localStorage. A future production release
should replace bearer delivery with an approved hardened session design.

There is no fallback to sample operational data. Network, authentication, and
validation failures remain visible to the user.
