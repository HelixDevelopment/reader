# HTTP security headers (HRD-056)

Code: `server/internal/httpapi/security_headers.go`. Oracle: `server/internal/httpapi/security_headers_test.go`.
Live probe: `qa/headers/probe_headers.sh <helix-server binary> <out.txt>`; source mutation run: `qa/headers/mutate.sh <out.tsv>`; evidence in `evidence/hrd056/`.

Two layers carry the headers: `SecurityHandler` wraps the whole router (so responses gin writes before its middleware chain,
that is the trailing-slash redirect, and a panic recovered in a middleware before `SecurityHeaders`, are covered), and the
`SecurityHeaders` middleware sets the route-class `Cache-Control` and installs `cacheGuard` (see below).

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
| no-store | `no-store` | health, works, editions, OPDS feeds, KOSync, every admin route; also the fail-closed default for every unmatched route (404), every redirect, every recovered panic, and every error on a handler-owned route (covers, page streams) |
| revalidate | `private, no-cache` | `/v1/files/:id/content`, `/v1/files/:id/license`. Downloads carry a strong ETag (the license route sets none). Range, If-Range, HEAD keep working; shared caches may not store. Error responses on these two routes (401, 404, 409, 412, 416) carry the same value, not `no-store`: they are equally unstorable by shared caches and the oracle asserts exactly that. |
| public-short | `public, max-age=300` | `/v1/formats`, `/v1/protocols` (unauthenticated, process-constant) |
| handler-owned | default `no-store`, success sets `private, max-age=86400` | `/v1/covers/:id`, `/opds-pse/stream/:file/:page` |

Cover success responses also carry `Vary: Authorization` (the representation depends on the credential, as for page streams). Covers were `public, max-age=86400` although they sit behind Basic auth; they are now `private` (browser caching kept,
shared caches excluded). A new route must be added to `routeCacheClass`, and to `hdrCases` in the test; the oracle fails
otherwise. An unlisted route still falls back to `no-store`.

## Responses that bypass the handler chain

Enumerated, with what was done about each:

| Class | Where it is produced | Status |
|---|---|---|
| Trailing-slash redirect (301 for GET, 307 otherwise) | gin, before any middleware | Fixed at the root: `SecurityHandler` wraps the engine. The redirect itself (status, `Location`) is unchanged, so OPDS/WebDAV/KOSync clients that follow it keep working; `RedirectTrailingSlash=false` was rejected because it would turn those requests into 404s. `RedirectFixedPath` is off in gin by default. |
| Panic recovered in `Recovery`/`RequestID`/`accessLog` (before `SecurityHeaders`) | gin | Covered by `SecurityHandler` (test `TestSecurityHandlerCoversPreMiddlewareResponses`). |
| `http.ServeFile`/`ServeContent` error bodies (416, 412, 404) | net/http inside a handler; it deletes `Cache-Control` | Fixed: `cacheGuard` restores the class value, and on handler-owned routes forces `no-store` for every error. |
| Bad request path (bad `%` escape), header block over `MaxHeaderBytes` (431), malformed request line | the Go HTTP server, before any handler | NOT fixable from a handler. Measured live by `probe_headers.sh` over a raw socket (HTTP and TLS): `GET /%zz` answers 400 and a 160 x 8000-byte header block answers 431, both with none of the headers above. The body is a fixed one-line text, no catalog data. The residual is accepted and tracked as a follow-up: only a listener-level change or a front proxy can add the headers for this class. |

## Honest limits

- Gin answers 404, not 405, for a wrong method (`HandleMethodNotAllowed` is off); the oracle asserts that as measured.
- CSP compatibility with the web client was not run in a browser: UNCONFIRMED. By construction the web client's own
  HTML is served by the static host (vite preview or the desktop `app://` handler, which has its own CSP), not by this server,
  and the CSP here governs only API responses read through `fetch()`.
- HSTS over a real HTTP/3 (QUIC) response was not captured; the handler uses `Request.TLS`, which the http3 server sets. UNCONFIRMED live.
