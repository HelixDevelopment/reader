package httpapi

import (
	"bytes"
	"crypto/sha256"
	"crypto/tls"
	"encoding/hex"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"sort"
	"testing"

	"github.com/gin-gonic/gin"
	"github.com/helixreader/helix/server/internal/covers"
	"github.com/helixreader/helix/server/internal/kosync"
)

// HRD-056 header oracle. One table covers every registered route (success and error responses); the route
// classification table in security_headers.go must name every registered route, and this file must exercise it.

const (
	hdrUser    = "reader"
	hdrPass    = "hdr-pass"
	hdrAdmin   = "secret" // testServer's admin token
	hdrCover   = "private, max-age=86400"
	wantEtag   = `"sha256-` + testSHA256 + `"`
	hdrHSTSOne = "max-age=31536000"
)

// headerServer is a fully fixtured server: Basic-protected read API, admin token, cover, comic archive, KOSync.
func headerServer(t *testing.T, mutate func(*Server)) *Server {
	t.Helper()
	s, repo, root := testServer(t)
	t.Cleanup(func() { s.Close() })
	s.Config.OPDSUsername, s.Config.OPDSPassword = hdrUser, hdrPass
	s.Config.HSTSMaxAge = 31536000
	s.Config.ExternalURL = "https://helix.example"
	writeArchive(t, root, repo, "comic", "comic.cbz", pngPage, append(append([]byte{}, pngPage...), '2'))
	coverDir := t.TempDir()
	s.Covers = covers.New(coverDir)
	const coverURL = "https://covers.example/c.png"
	key := sha256.Sum256([]byte("e1\x00" + coverURL))
	if err := os.WriteFile(filepath.Join(coverDir, hex.EncodeToString(key[:])+".png"), []byte("\x89PNG\r\n\x1a\n-cover"), 0o640); err != nil {
		t.Fatal(err)
	}
	w, err := repo.GetWork(t.Context(), "w1")
	if err != nil {
		t.Fatal(err)
	}
	w.Editions[0].CoverHREF = coverURL
	if err := repo.UpsertWork(t.Context(), w); err != nil {
		t.Fatal(err)
	}
	s.KOSync = kosync.NewService(kosync.NewMemory(), true)
	if mutate != nil {
		mutate(s)
	}
	return s
}

type hdrCase struct {
	route  string // registered route key "METHOD /pattern"; the case exercises it
	method string
	path   string
	auth   string // none | basic | badbasic | admin | badadmin
	body   string
	hdr    map[string]string
	status int
	cache  string // expected Cache-Control
}

func hdrCases() []hdrCase {
	ct := map[string]string{"Content-Type": "application/json"}
	return []hdrCase{
		{"GET /healthz", "GET", "/healthz", "none", "", nil, 200, "no-store"},
		{"GET /readyz", "GET", "/readyz", "none", "", nil, 200, "no-store"},
		{"GET /v1/formats", "GET", "/v1/formats", "none", "", nil, 200, "public, max-age=300"},
		{"GET /v1/protocols", "GET", "/v1/protocols", "none", "", nil, 200, "public, max-age=300"},
		{"GET /v1/works", "GET", "/v1/works", "basic", "", nil, 200, "no-store"},
		{"GET /v1/works", "GET", "/v1/works", "none", "", nil, 401, "no-store"},
		{"GET /v1/works", "GET", "/v1/works", "badbasic", "", nil, 401, "no-store"},
		{"GET /v1/works", "GET", "/v1/works?after=%zz", "basic", "", nil, 400, "no-store"},
		{"GET /v1/works/:id", "GET", "/v1/works/w1", "basic", "", nil, 200, "no-store"},
		{"GET /v1/works/:id", "GET", "/v1/works/nope", "basic", "", nil, 404, "no-store"},
		{"GET /v1/editions/:id", "GET", "/v1/editions/e1", "basic", "", nil, 200, "no-store"},
		{"GET /v1/editions/:id", "GET", "/v1/editions/nope", "basic", "", nil, 404, "no-store"},
		{"GET /v1/covers/:id", "GET", "/v1/covers/e1", "basic", "", nil, 200, hdrCover},
		{"HEAD /v1/covers/:id", "HEAD", "/v1/covers/e1", "basic", "", nil, 200, hdrCover},
		{"GET /v1/covers/:id", "GET", "/v1/covers/nope", "basic", "", nil, 404, "no-store"},
		{"GET /v1/covers/:id", "GET", "/v1/covers/e1", "none", "", nil, 401, "no-store"},
		{"GET /v1/files/:id/content", "GET", "/v1/files/f1/content", "basic", "", nil, 200, "private, no-cache"},
		{"GET /v1/files/:id/content", "GET", "/v1/files/f1/content", "basic", "", map[string]string{"Range": "bytes=2-5"}, 206, "private, no-cache"},
		{"GET /v1/files/:id/content", "GET", "/v1/files/f1/content", "basic", "", map[string]string{"If-None-Match": wantEtag}, 200, "private, no-cache"},
		{"HEAD /v1/files/:id/content", "HEAD", "/v1/files/f1/content", "basic", "", nil, 200, "private, no-cache"},
		{"GET /v1/files/:id/content", "GET", "/v1/files/nope/content", "basic", "", nil, 404, "private, no-cache"},
		{"GET /v1/files/:id/content", "GET", "/v1/files/f1/content", "none", "", nil, 401, "private, no-cache"},
		{"GET /v1/files/:id/license", "GET", "/v1/files/f1/license", "basic", "", nil, 404, "private, no-cache"},
		{"HEAD /v1/files/:id/license", "HEAD", "/v1/files/f1/license", "basic", "", nil, 404, "private, no-cache"},
		{"GET /opds/1.2", "GET", "/opds/1.2", "basic", "", nil, 200, "no-store"},
		{"GET /opds/1.2", "GET", "/opds/1.2", "none", "", nil, 401, "no-store"},
		{"GET /opds/1.2/opensearch.xml", "GET", "/opds/1.2/opensearch.xml", "basic", "", nil, 200, "no-store"},
		{"GET /opds/1.2/publications", "GET", "/opds/1.2/publications", "basic", "", nil, 200, "no-store"},
		{"GET /opds/1.2/publications", "GET", "/opds/1.2/publications?limit=1", "basic", "", map[string]string{"Accept-Encoding": "br"}, 200, "no-store"},
		{"GET /opds/2.0", "GET", "/opds/2.0", "basic", "", nil, 200, "no-store"},
		{"GET /opds/2.0/publications", "GET", "/opds/2.0/publications", "basic", "", nil, 200, "no-store"},
		{"GET /opds/1.2/editions/:id", "GET", "/opds/1.2/editions/e1", "basic", "", nil, 200, "no-store"},
		{"GET /opds/1.2/editions/:id", "GET", "/opds/1.2/editions/nope", "basic", "", nil, 404, "no-store"},
		{"GET /opds/2.0/editions/:id", "GET", "/opds/2.0/editions/e1", "basic", "", nil, 200, "no-store"},
		{"GET /opds-pse/stream/:file/:page", "GET", "/opds-pse/stream/comic/0", "basic", "", nil, 200, hdrCover},
		{"GET /opds-pse/stream/:file/:page", "GET", "/opds-pse/stream/comic/9", "basic", "", nil, 404, "no-store"},
		{"GET /opds-pse/stream/:file/:page", "GET", "/opds-pse/stream/comic/0", "none", "", nil, 401, "no-store"},
		{"POST /users/create", "POST", "/users/create", "none", `{"username":"reader","password":"0123456789abcdef0123456789abcdef"}`, ct, 201, "no-store"},
		{"POST /users/create", "POST", "/users/create", "none", `{`, ct, 400, "no-store"},
		{"GET /users/auth", "GET", "/users/auth", "none", "", nil, 401, "no-store"},
		{"PUT /syncs/progress", "PUT", "/syncs/progress", "none", `{}`, ct, 401, "no-store"},
		{"GET /syncs/progress/:document", "GET", "/syncs/progress/doc", "none", "", nil, 401, "no-store"},
		{"POST /v1/sources", "POST", "/v1/sources", "admin", `{`, ct, 400, "no-store"},
		{"POST /v1/sources", "POST", "/v1/sources", "badadmin", `{}`, ct, 401, "no-store"},
		{"DELETE /v1/sources/:id", "DELETE", "/v1/sources/nope", "admin", "", nil, 404, "no-store"},
		{"POST /v1/scans", "POST", "/v1/scans", "admin", `{"source_id":"nope"}`, ct, 404, "no-store"},
		{"GET /v1/scans", "GET", "/v1/scans", "admin", "", nil, 200, "no-store"},
		{"GET /v1/scans/:id", "GET", "/v1/scans/nope", "admin", "", nil, 404, "no-store"},
		{"DELETE /v1/scans/:id", "DELETE", "/v1/scans/nope", "admin", "", nil, 404, "no-store"},
		{"DELETE /v1/works/:id", "DELETE", "/v1/works/nope", "admin", "", nil, 404, "no-store"},
		{"PUT /v1/ai/memories", "PUT", "/v1/ai/memories", "admin", `{}`, ct, 503, "no-store"},
		{"POST /v1/ai/memories/search", "POST", "/v1/ai/memories/search", "admin", `{}`, ct, 503, "no-store"},
		{"DELETE /v1/ai/memories/:scope/:id", "DELETE", "/v1/ai/memories/s/i", "admin", "", nil, 503, "no-store"},
		{"GET /v1/sync/progress/:user/:book", "GET", "/v1/sync/progress/u/b", "admin", "", nil, 503, "no-store"},
		{"PUT /v1/sync/progress/:user/:book", "PUT", "/v1/sync/progress/u/b", "admin", `{}`, ct, 503, "no-store"},
		{"DELETE /v1/sync/progress/:user/:book", "DELETE", "/v1/sync/progress/u/b", "admin", "", nil, 503, "no-store"},
		{"", "GET", "/no-such-route", "none", "", nil, 404, "no-store"},
		{"", "POST", "/healthz", "none", "", nil, 404, "no-store"}, // gin answers 404, not 405, for a wrong method (HandleMethodNotAllowed is off); asserted as measured
	}
}

func (c hdrCase) do(t *testing.T, h http.Handler, tlsOn bool) *httptest.ResponseRecorder {
	t.Helper()
	req := httptest.NewRequest(c.method, c.path, bytes.NewBufferString(c.body))
	switch c.auth {
	case "basic":
		req.SetBasicAuth(hdrUser, hdrPass)
	case "badbasic":
		req.SetBasicAuth(hdrUser, "wrong")
	case "admin":
		req.Header.Set("Authorization", "Bearer "+hdrAdmin)
	case "badadmin":
		req.Header.Set("Authorization", "Bearer wrong")
	}
	for k, v := range c.hdr {
		req.Header.Set(k, v)
	}
	if tlsOn {
		req.TLS = &tls.ConnectionState{}
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, req)
	return w
}

// headerViolations is the oracle: every way a response departs from the policy, empty when it conforms.
func headerViolations(h http.Header, tlsOn bool, wantCache string, hstsOn bool) []string {
	var v []string
	exact := map[string]string{
		"Content-Security-Policy": contentSecurityPolicy,
		"X-Content-Type-Options":  "nosniff",
		"X-Frame-Options":         "DENY",
		"Referrer-Policy":         "no-referrer",
		"Permissions-Policy":      "camera=(), microphone=(), geolocation=()",
		"Cache-Control":           wantCache,
	}
	for k, want := range exact {
		if got := h.Values(k); len(got) != 1 || got[0] != want {
			v = append(v, fmt.Sprintf("%s = %q, want %q", k, got, want))
		}
	}
	got := h.Values("Strict-Transport-Security")
	switch {
	case tlsOn && hstsOn && (len(got) != 1 || got[0] != hdrHSTSOne):
		v = append(v, fmt.Sprintf("Strict-Transport-Security = %q on TLS, want %q", got, hdrHSTSOne))
	case !(tlsOn && hstsOn) && len(got) != 0:
		v = append(v, fmt.Sprintf("Strict-Transport-Security = %q where it is not correct", got))
	}
	return v
}

func TestEveryRegisteredRouteIsClassified(t *testing.T) {
	s := headerServer(t, nil)
	registered := map[string]bool{}
	for _, ri := range s.Router().Routes() {
		key := ri.Method + " " + ri.Path
		registered[key] = true
		if _, ok := routeCacheClass[key]; !ok {
			t.Errorf("route %q has no cache classification: add it to routeCacheClass (unclassified routes fall back to no-store, but the table must say so on purpose)", key)
		}
	}
	for key := range routeCacheClass {
		if !registered[key] {
			t.Errorf("routeCacheClass names %q, which no router registers", key)
		}
	}
	exercised := map[string]bool{}
	for _, c := range hdrCases() {
		if c.route != "" {
			exercised[c.route] = true
		}
	}
	var missing []string
	for key := range registered {
		if !exercised[key] {
			missing = append(missing, key)
		}
	}
	sort.Strings(missing)
	if len(missing) > 0 {
		t.Errorf("header oracle table hdrCases has no case for routes: %v", missing)
	}
}

func TestSecurityHeadersOnEveryRouteAndError(t *testing.T) {
	for _, tlsOn := range []bool{false, true} {
		s := headerServer(t, nil)
		r := s.Router()
		for _, c := range hdrCases() {
			name := fmt.Sprintf("tls=%v/%s %s auth=%s", tlsOn, c.method, c.path, c.auth)
			w := c.do(t, r, tlsOn)
			want := c.cache
			if w.Code == http.StatusNotModified {
				t.Errorf("%s: unexpected 304", name)
			}
			if w.Code != c.status {
				t.Errorf("%s: status %d, want %d (body %.80q)", name, w.Code, c.status, w.Body.String())
				continue
			}
			for _, vio := range headerViolations(w.Header(), tlsOn, want, true) {
				t.Errorf("%s: %s", name, vio)
			}
		}
	}
}

// Validators and ranges keep working: the headers must not break revalidation (304), Range (206) or HEAD.
func TestHeadersKeepRevalidationAndRangesWorking(t *testing.T) {
	s := headerServer(t, nil)
	r := s.Router()
	c := hdrCase{method: "GET", path: "/v1/files/f1/content", auth: "basic", hdr: map[string]string{"If-None-Match": wantEtag}}
	w := c.do(t, r, true)
	// ServeContent is not used for the connector path, so a matching If-None-Match is a full 200 here (measured
	// behaviour before HRD-056); what matters is that the ETag survives and Cache-Control demands revalidation.
	if w.Header().Get("ETag") != wantEtag || w.Header().Get("Cache-Control") != "private, no-cache" {
		t.Fatalf("etag=%q cache=%q", w.Header().Get("ETag"), w.Header().Get("Cache-Control"))
	}
	c = hdrCase{method: "GET", path: "/v1/files/f1/content", auth: "basic", hdr: map[string]string{"Range": "bytes=2-5"}}
	w = c.do(t, r, true)
	if w.Code != 206 || w.Body.String() != "2345" || w.Header().Get("Content-Range") != "bytes 2-5/10" || w.Header().Get("Accept-Ranges") != "bytes" {
		t.Fatalf("range broken: %d %q %v", w.Code, w.Body.String(), w.Header())
	}
	c = hdrCase{method: "GET", path: "/v1/covers/e1", auth: "basic"}
	if w = c.do(t, r, false); w.Code != 200 || w.Header().Get("Content-Type") != "image/png" {
		t.Fatalf("cover: %d %v", w.Code, w.Header())
	}
}

func TestHSTSOnlyWhereCorrect(t *testing.T) {
	const get = "/healthz"
	mk := func(max int, trust bool) http.Handler {
		s := headerServer(t, func(s *Server) { s.Config.HSTSMaxAge, s.Config.TrustProxyTLS = max, trust })
		return s.Router()
	}
	probe := func(h http.Handler, tlsOn bool, xfp string) string {
		c := hdrCase{method: "GET", path: get, auth: "none"}
		if xfp != "" {
			c.hdr = map[string]string{"X-Forwarded-Proto": xfp}
		}
		return c.do(t, h, tlsOn).Header().Get("Strict-Transport-Security")
	}
	def := mk(31536000, false)
	if got := probe(def, true, ""); got != hdrHSTSOne {
		t.Errorf("TLS: %q", got)
	}
	if got := probe(def, false, ""); got != "" {
		t.Errorf("plain HTTP carried HSTS %q", got)
	}
	if got := probe(def, false, "https"); got != "" {
		t.Errorf("forged X-Forwarded-Proto honoured by default: %q", got)
	}
	trust := mk(31536000, true)
	for xfp, want := range map[string]string{"https": hdrHSTSOne, "HTTPS": hdrHSTSOne, "https, http": hdrHSTSOne, " https ": hdrHSTSOne, "http": "", "http, https": "", "": "", "httpsx": "", "wss": ""} {
		if got := probe(trust, false, xfp); got != want {
			t.Errorf("trusted proxy, X-Forwarded-Proto %q: %q, want %q", xfp, got, want)
		}
	}
	off := mk(0, true)
	if got := probe(off, true, ""); got != "" {
		t.Errorf("HSTSMaxAge=0 still sent %q", got)
	}
	if got := probe(mk(600, false), true, ""); got != "max-age=600" {
		t.Errorf("configured max-age: %q", got)
	}
}

func TestAltSvcStillAdvertisedWithHTTP3(t *testing.T) {
	s := headerServer(t, func(s *Server) {
		s.Config.TLSCertFile, s.Config.TLSKeyFile, s.Config.HTTP3, s.Config.Address = "c", "k", true, "127.0.0.1:8443"
	})
	w := hdrCase{method: "GET", path: "/healthz", auth: "none"}.do(t, s.Router(), true)
	if got := w.Header().Get("Alt-Svc"); got != `h3=":8443"; ma=86400` {
		t.Fatalf("Alt-Svc = %q", got)
	}
}

// A handler that panics is recovered to a 500 and still carries the headers; an unregistered route falls back to no-store.
func TestRecoveredPanicAndUnclassifiedRouteFailClosed(t *testing.T) {
	s := headerServer(t, nil)
	r := s.Router()
	r.GET("/__panic", func(*gin.Context) { panic("boom") })
	r.GET("/__unclassified", func(c *gin.Context) { c.String(200, "x") })
	for _, p := range []string{"/__panic", "/__unclassified"} {
		w := hdrCase{method: "GET", path: p, auth: "none"}.do(t, r, true)
		want := 200
		if p == "/__panic" {
			want = 500
		}
		if w.Code != want {
			t.Fatalf("%s: %d", p, w.Code)
		}
		if v := headerViolations(w.Header(), true, "no-store", true); len(v) > 0 {
			t.Errorf("%s: %v", p, v)
		}
	}
}

// Mutation: each mutant damages one header after SecurityHeaders ran. The oracle must flag every mutant; the control
// (no mutation) must stay clean, otherwise "all mutants caught" would only mean the oracle rejects everything.
func TestHeaderOracleKillsMutantsAndControlSurvives(t *testing.T) {
	type mutant struct {
		name string
		fn   func(c *gin.Context)
	}
	hset := func(k, v string) func(c *gin.Context) { return func(c *gin.Context) { c.Writer.Header().Set(k, v) } }
	hdel := func(k string) func(c *gin.Context) { return func(c *gin.Context) { c.Writer.Header().Del(k) } }
	mutants := []mutant{
		{"drop-csp", hdel("Content-Security-Policy")},
		{"weaken-csp", hset("Content-Security-Policy", "default-src *")},
		{"drop-nosniff", hdel("X-Content-Type-Options")},
		{"wrong-nosniff", hset("X-Content-Type-Options", "sniff")},
		{"drop-xfo", hdel("X-Frame-Options")},
		{"drop-referrer", hdel("Referrer-Policy")},
		{"drop-permissions", hdel("Permissions-Policy")},
		{"drop-cache-control", hdel("Cache-Control")},
		{"shared-cacheable", hset("Cache-Control", "public, max-age=86400")},
		{"drop-hsts-on-tls", hdel("Strict-Transport-Security")},
		{"hsts-on-plain", hset("Strict-Transport-Security", hdrHSTSOne)},
		{"hsts-wrong-age", hset("Strict-Transport-Security", "max-age=1")},
	}
	run := func(mut func(c *gin.Context)) int {
		s := headerServer(t, nil)
		var r http.Handler
		if mut == nil {
			r = s.buildRouter(nil)
		} else {
			r = s.buildRouter(func(c *gin.Context) { mut(c); c.Next() })
		}
		n := 0
		for _, tlsOn := range []bool{false, true} {
			for _, c := range hdrCases() {
				w := c.do(t, r, tlsOn)
				if c.hdr["Range"] != "" || w.Code != c.status {
					continue
				}
				if len(headerViolations(w.Header(), tlsOn, c.cache, true)) > 0 {
					n++
				}
			}
		}
		return n
	}
	if n := run(nil); n != 0 {
		t.Fatalf("control (no mutation) produced %d violations: the oracle rejects a conforming server", n)
	}
	for _, m := range mutants {
		if run(m.fn) == 0 {
			t.Errorf("mutant %s SURVIVED: the oracle did not notice", m.name)
		}
	}
}

func BenchmarkSecurityHeadersMiddleware(b *testing.B) {
	gin.SetMode(gin.TestMode)
	mk := func(withHeaders bool) *gin.Engine {
		r := gin.New()
		if withHeaders {
			r.Use(SecurityHeaders(SecurityOptions{HTTP3: true, Address: "127.0.0.1:8443", HSTSMaxAge: 31536000}))
		}
		r.GET("/healthz", func(c *gin.Context) { c.Status(200) })
		return r
	}
	for _, withHeaders := range []bool{false, true} {
		r := mk(withHeaders)
		b.Run(fmt.Sprintf("headers=%v", withHeaders), func(b *testing.B) {
			b.ReportAllocs()
			req := httptest.NewRequest("GET", "/healthz", nil)
			req.TLS = &tls.ConnectionState{}
			for i := 0; i < b.N; i++ {
				r.ServeHTTP(httptest.NewRecorder(), req)
			}
		})
	}
}
