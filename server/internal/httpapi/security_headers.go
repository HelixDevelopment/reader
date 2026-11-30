package httpapi

import (
	"net"
	"net/http"
	"strconv"
	"strings"

	"github.com/gin-gonic/gin"
)

// HRD-056: response security headers, chosen per route class.
//
// This server answers JSON, XML (OPDS), opaque downloads and images; it never serves HTML. The headers are therefore
// the strict end of each policy, and each one is justified here:
//
//   - Content-Security-Policy "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox":
//     nothing the server returns may load or run anything. If a downloaded file were ever rendered inline by a
//     browser, `sandbox` strips its origin and script rights. No client embeds these responses in a frame or reads
//     them through a CSP-governed context other than fetch(), which CSP does not restrict.
//   - X-Content-Type-Options nosniff: the Content-Type of a download is the catalog's MIME type, never a guess.
//   - X-Frame-Options DENY: the pre-CSP equivalent of frame-ancestors, kept for old user agents.
//   - Referrer-Policy no-referrer: URLs carry file and edition ids.
//   - Permissions-Policy: camera, microphone and geolocation are off.
//   - Strict-Transport-Security: only on responses that arrived over TLS (see tlsRequest). max-age only, no
//     includeSubDomains and no preload: those widen the commitment to hosts this process does not own.
//   - Cache-Control: by route class (cacheClass below).
//
// Deliberately not set: Cross-Origin-Resource-Policy / COOP / COEP (native shells and the dev proxy load these
// resources from another origin; the server sends no CORS headers anyway) and any Access-Control-* header.
const contentSecurityPolicy = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox"

// cacheClass names how a route may be cached. Every registered route must be classified in routeCacheClass.
type cacheClass string

const (
	// cacheNoStore: per-user, administrative or operational data, plus the fail-closed default for every response no
	// class applies to (unmatched routes, redirects, recovered panics) and for errors on the handler-owned routes.
	// Errors on the cacheRevalidate routes carry that class instead ("private, no-cache"): they are not stored by
	// shared caches either, and the table in docs/security-headers.md says so.
	cacheNoStore cacheClass = "no-store"
	// cacheRevalidate: authenticated bytes (downloads, licenses). Downloads carry a strong ETag (the license route sets
	// none). A browser may keep a copy but must revalidate before every use, so Range, If-Range and If-None-Match keep
	// working; shared caches may not store it. Error responses on these routes carry the same value.
	cacheRevalidate cacheClass = "private, no-cache"
	// cachePublicShort: unauthenticated, process-constant capability lists.
	cachePublicShort cacheClass = "public, max-age=300"
	// cacheHandlerOwned: the default is no-store (errors); the handler sets a longer private lifetime on success.
	cacheHandlerOwned cacheClass = "handler-owned"
)

// routeCacheClass is the classification table: "METHOD /gin/route/pattern" -> class. The header oracle fails when a
// registered route is missing here, and when an entry names no registered route.
var routeCacheClass = map[string]cacheClass{
	"GET /healthz":                         cacheNoStore,
	"GET /readyz":                          cacheNoStore,
	"GET /v1/formats":                      cachePublicShort,
	"GET /v1/protocols":                    cachePublicShort,
	"GET /v1/works":                        cacheNoStore,
	"GET /v1/works/:id":                    cacheNoStore,
	"GET /v1/editions/:id":                 cacheNoStore,
	"GET /v1/covers/:id":                   cacheHandlerOwned,
	"HEAD /v1/covers/:id":                  cacheHandlerOwned,
	"GET /v1/files/:id/content":            cacheRevalidate,
	"HEAD /v1/files/:id/content":           cacheRevalidate,
	"GET /v1/files/:id/license":            cacheRevalidate,
	"HEAD /v1/files/:id/license":           cacheRevalidate,
	"POST /users/create":                   cacheNoStore,
	"GET /users/auth":                      cacheNoStore,
	"PUT /syncs/progress":                  cacheNoStore,
	"GET /syncs/progress/:document":        cacheNoStore,
	"POST /v1/sources":                     cacheNoStore,
	"DELETE /v1/sources/:id":               cacheNoStore,
	"POST /v1/scans":                       cacheNoStore,
	"GET /v1/scans":                        cacheNoStore,
	"GET /v1/scans/:id":                    cacheNoStore,
	"DELETE /v1/scans/:id":                 cacheNoStore,
	"DELETE /v1/works/:id":                 cacheNoStore,
	"PUT /v1/ai/memories":                  cacheNoStore,
	"POST /v1/ai/memories/search":          cacheNoStore,
	"DELETE /v1/ai/memories/:scope/:id":    cacheNoStore,
	"GET /v1/sync/progress/:user/:book":    cacheNoStore,
	"PUT /v1/sync/progress/:user/:book":    cacheNoStore,
	"DELETE /v1/sync/progress/:user/:book": cacheNoStore,
	"GET /opds-pse/stream/:file/:page":     cacheHandlerOwned,
	"GET /opds/1.2":                        cacheNoStore,
	"GET /opds/1.2/opensearch.xml":         cacheNoStore,
	"GET /opds/1.2/publications":           cacheNoStore,
	"GET /opds/2.0":                        cacheNoStore,
	"GET /opds/1.2/editions/:id":           cacheNoStore,
	"GET /opds/2.0/editions/:id":           cacheNoStore,
	"GET /opds/2.0/publications":           cacheNoStore,
}

// SecurityOptions configures SecurityHeaders and SecurityHandler.
type SecurityOptions struct {
	HTTP3   bool
	Address string
	// HSTSMaxAge in seconds; 0 sends no Strict-Transport-Security.
	HSTSMaxAge int
	// TrustProxyTLS believes X-Forwarded-Proto: https. Only set it when a proxy you operate overwrites that header.
	TrustProxyTLS bool
}

// tlsRequest reports whether the request reached this process over TLS. The HTTP/3 listener also sets Request.TLS.
// X-Forwarded-Proto is honoured only with TrustProxyTLS, and only its first (client-facing) value.
func tlsRequest(r *http.Request, trustProxy bool) bool {
	if r.TLS != nil {
		return true
	}
	if !trustProxy {
		return false
	}
	first, _, _ := strings.Cut(r.Header.Get("X-Forwarded-Proto"), ",")
	return strings.EqualFold(strings.TrimSpace(first), "https")
}

// securityPolicy is SecurityOptions with its per-process values precomputed.
type securityPolicy struct {
	hsts, altSvc string
	trustProxy   bool
}

func newSecurityPolicy(o SecurityOptions) securityPolicy {
	p := securityPolicy{trustProxy: o.TrustProxyTLS}
	if o.HSTSMaxAge > 0 {
		p.hsts = "max-age=" + strconv.Itoa(o.HSTSMaxAge)
	}
	if _, port, _ := net.SplitHostPort(o.Address); o.HTTP3 && port != "" {
		p.altSvc = `h3=":` + port + `"; ma=86400`
	}
	return p
}

// set writes every header that does not depend on the matched route, plus the fail-closed Cache-Control default.
func (p securityPolicy) set(h http.Header, r *http.Request) {
	h.Set("Content-Security-Policy", contentSecurityPolicy)
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("X-Frame-Options", "DENY")
	h.Set("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
	if p.hsts != "" && tlsRequest(r, p.trustProxy) {
		h.Set("Strict-Transport-Security", p.hsts)
	}
	if p.altSvc != "" {
		h.Set("Alt-Svc", p.altSvc)
	}
	h.Set("Cache-Control", string(cacheNoStore))
}

// SecurityHandler wraps the whole router. It exists because three kinds of response are produced before gin's
// middleware chain runs, or by a middleware that sits before SecurityHeaders: gin's trailing-slash redirect (301/307),
// a panic recovered in Recovery/RequestID/accessLog, and any future pre-routing response. Clients that rely on the
// redirect keep getting it (status and Location unchanged); it now carries the headers and no-store. Responses the Go
// HTTP server itself writes before any handler runs (malformed request line, header block over MaxHeaderBytes)
// cannot be reached from a handler; docs/security-headers.md records that limit.
func SecurityHandler(o SecurityOptions, next http.Handler) http.Handler {
	p := newSecurityPolicy(o)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p.set(w.Header(), r)
		next.ServeHTTP(w, r)
	})
}

// cacheGuard keeps Cache-Control fail-closed when a handler delegates to net/http. http.ServeContent and
// http.ServeFile delete Cache-Control (and ETag, Last-Modified) on their own error responses (416, 412, 404), which
// would otherwise leave those responses with no directive. On the first WriteHeader/Write it restores the class value
// when the header is gone, and on handler-owned routes it forces no-store for every error status, so a long private
// lifetime set before c.File can never ride along on an error.
type cacheGuard struct {
	gin.ResponseWriter
	fallback string
	owned    bool
}

// decide runs until the response head is committed; it is idempotent.
func (g *cacheGuard) decide(code int) {
	if g.ResponseWriter.Written() || code < http.StatusOK {
		return
	}
	h := g.ResponseWriter.Header()
	if h.Get("Cache-Control") == "" || (g.owned && code >= http.StatusBadRequest) {
		h.Set("Cache-Control", g.fallback)
	}
}
func (g *cacheGuard) WriteHeader(code int) { g.decide(code); g.ResponseWriter.WriteHeader(code) }
func (g *cacheGuard) WriteHeaderNow() {
	g.decide(g.ResponseWriter.Status())
	g.ResponseWriter.WriteHeaderNow()
}
func (g *cacheGuard) Write(b []byte) (int, error) {
	g.decide(g.ResponseWriter.Status())
	return g.ResponseWriter.Write(b)
}
func (g *cacheGuard) WriteString(s string) (int, error) {
	g.decide(g.ResponseWriter.Status())
	return g.ResponseWriter.WriteString(s)
}

// SecurityHeaders applies the route-class Cache-Control before the handler runs and installs the cacheGuard. The
// route-independent headers are also set here (SecurityHandler normally set them already), so the middleware is
// complete on its own. Handlers may replace Cache-Control (covers, page streams).
func SecurityHeaders(o SecurityOptions) gin.HandlerFunc {
	p := newSecurityPolicy(o)
	return func(c *gin.Context) {
		h := c.Writer.Header()
		p.set(h, c.Request)
		cc, owned := cacheNoStore, false // unknown or unmatched routes (404) fail closed
		if class, ok := routeCacheClass[c.Request.Method+" "+c.FullPath()]; ok {
			if class == cacheHandlerOwned {
				owned = true
			} else {
				cc = class
			}
		}
		h.Set("Cache-Control", string(cc))
		c.Writer = &cacheGuard{ResponseWriter: c.Writer, fallback: string(cc), owned: owned}
		c.Next()
	}
}
