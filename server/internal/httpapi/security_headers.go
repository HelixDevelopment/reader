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
	// cacheNoStore: per-user, administrative or operational data and every error body. Never stored.
	cacheNoStore cacheClass = "no-store"
	// cacheRevalidate: authenticated bytes with a strong ETag (downloads, licenses). A browser may keep a copy but must
	// revalidate before every use, so Range, If-Range and If-None-Match keep working; shared caches may not store it.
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

// SecurityOptions configures SecurityHeaders.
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

// SecurityHeaders sets the headers above before the handler runs, so every response carries them, including 401,
// 404 and recovered 500 responses. Handlers may replace Cache-Control (covers, page streams).
func SecurityHeaders(o SecurityOptions) gin.HandlerFunc {
	_, port, _ := net.SplitHostPort(o.Address)
	hsts := ""
	if o.HSTSMaxAge > 0 {
		hsts = "max-age=" + strconv.Itoa(o.HSTSMaxAge)
	}
	return func(c *gin.Context) {
		h := c.Writer.Header()
		h.Set("Content-Security-Policy", contentSecurityPolicy)
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("Referrer-Policy", "no-referrer")
		h.Set("X-Frame-Options", "DENY")
		h.Set("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
		if hsts != "" && tlsRequest(c.Request, o.TrustProxyTLS) {
			h.Set("Strict-Transport-Security", hsts)
		}
		if o.HTTP3 && port != "" {
			h.Set("Alt-Svc", `h3=":`+port+`"; ma=86400`)
		}
		cc := cacheNoStore // unknown or unmatched routes (404) fail closed
		if class, ok := routeCacheClass[c.Request.Method+" "+c.FullPath()]; ok && class != cacheHandlerOwned {
			cc = class
		}
		h.Set("Cache-Control", string(cc))
		c.Next()
	}
}
