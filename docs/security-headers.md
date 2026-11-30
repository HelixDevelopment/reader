# HTTP security headers (HRD-056)

Code: `server/internal/httpapi/security_headers.go`. Oracle: `server/internal/httpapi/security_headers_test.go`.
Live probe: `qa/headers/probe_headers.sh <helix-server binary> <out.txt>`; evidence in `evidence/hrd056/`.

The server answers JSON, OPDS XML, opaque downloads and images. It never serves HTML, so every policy is the strict one.

| Header | Value | Why / where it is NOT sent |
|---|---|---|
| Content-Security-Policy | `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox` | Nothing the server returns may load or run anything; `sandbox` strips script and origin rights if a download were ever rendered inline. `fetch()` is not restricted by a response CSP. |
| X-Content-Type-Options | `nosniff` | The type of a download is the catalog MIME type, never guessed. |
| X-Frame-Options | `DENY` | Old-browser twin of `frame-ancestors`. |
| Referrer-Policy | `no-referrer` | URLs carry edition and file ids. |
| Permissions-Policy | `camera=(), microphone=(), geolocation=()` | Features unused. |
| Strict-Transport-Security | `max-age=<HELIX_HSTS_MAX_AGE>` | Only when the request arrived over TLS (HTTP/1.1, h2 or h3 listener), or with `HELIX_TRUST_PROXY_TLS=true` behind a proxy whose first `X-Forwarded-Proto` is `https`. Never on plain HTTP; a forged `X-Forwarded-Proto` is ignored by default. No `includeSubDomains`/`preload`: they bind hosts this process does not own. |
| Alt-Svc | `h3=":port"; ma=86400` | Unchanged (TLS and `HELIX_HTTP3`). |

Deliberately not set: Cross-Origin-Resource-Policy / COOP / COEP and any CORS header. Native shells and the dev proxy load
these resources from another origin; adding them would break real clients without a stated threat.

## Cache-Control by route class (`routeCacheClass`)

| Class | Value | Routes |
|---|---|---|
| no-store | `no-store` | health, works, editions, OPDS feeds, KOSync, every admin route, every 401/404/error and every unmatched route |
| revalidate | `private, no-cache` | `/v1/files/:id/content`, `/v1/files/:id/license` (ETag, Range, If-Range, HEAD keep working; shared caches may not store) |
| public-short | `public, max-age=300` | `/v1/formats`, `/v1/protocols` (unauthenticated, process-constant) |
| handler-owned | default `no-store`, success sets `private, max-age=86400` | `/v1/covers/:id`, `/opds-pse/stream/:file/:page` |

Covers were `public, max-age=86400` although they sit behind Basic auth; they are now `private` (browser caching kept,
shared caches excluded). A new route must be added to `routeCacheClass`, and to `hdrCases` in the test; the oracle fails
otherwise. An unlisted route still falls back to `no-store`.

## Honest limits

- Gin answers 404, not 405, for a wrong method (`HandleMethodNotAllowed` is off); the oracle asserts that as measured.
- CSP compatibility with the web client was not run in a browser: UNCONFIRMED. By construction the web client's own
  HTML is served by the static host (vite preview or the desktop `app://` handler, which has its own CSP), not by this server,
  and the CSP here governs only API responses read through `fetch()`.
- HSTS over a real HTTP/3 (QUIC) response was not captured; the handler uses `Request.TLS`, which the http3 server sets. UNCONFIRMED live.
