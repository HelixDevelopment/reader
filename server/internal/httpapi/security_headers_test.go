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
	"strings"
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
	// wantCSPLiteral is typed out here on purpose: the oracle must not read the producer's constant (HRD-056 review F1).
	wantCSPLiteral = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox"
	hdrKOKey       = "0123456789abcdef0123456789abcdef"
)

// wantCSPByClass names the expected Content-Security-Policy per Cache-Control class (that is, per route class). The
// server never serves HTML, so every class gets the same locked-down policy; the table keeps the claim per class
// explicit, and a class missing here fails the oracle.
var wantCSPByClass = map[string]string{
	"no-store":            wantCSPLiteral,
	"private, no-cache":   wantCSPLiteral,
	"public, max-age=300": wantCSPLiteral,
	hdrCover:              wantCSPLiteral,
}

// cspDirectives is the independent check on the policy: it parses the header and requires exactly these directives.
var cspDirectives = map[string]string{"default-src": "'none'", "frame-ancestors": "'none'", "base-uri": "'none'", "form-action": "'none'", "sandbox": ""}

func cspViolations(got string) []string {
	var v []string
	seen := map[string]bool{}
	for _, part := range strings.Split(got, ";") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		name, val, _ := strings.Cut(part, " ")
		want, ok := cspDirectives[name]
		switch {
		case !ok:
			v = append(v, "unexpected CSP directive "+name)
		case strings.TrimSpace(val) != want:
			v = append(v, fmt.Sprintf("CSP %s = %q, want %q", name, val, want))
		}
		seen[name] = true
	}
	for name := range cspDirectives {
		if !seen[name] {
			v = append(v, "CSP directive missing: "+name)
		}
	}
	return v
}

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
	koAuth := map[string]string{"x-auth-user": hdrUser, "x-auth-key": hdrKOKey}
	koJSON := map[string]string{"Content-Type": "application/json", "x-auth-user": hdrUser, "x-auth-key": hdrKOKey}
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
		{"GET /v1/covers/:id", "GET", "/v1/covers/e1", "basic", "", map[string]string{"Range": "bytes=9999-"}, 416, "no-store"}, // net/http drops Cache-Control on its own 416; cacheGuard restores it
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
		{"GET /users/auth", "GET", "/users/auth", "none", "", koAuth, 200, "no-store"},
		{"PUT /syncs/progress", "PUT", "/syncs/progress", "none", `{"document":"doc","progress":"5","percentage":0.5,"device":"d","device_id":"d1"}`, koJSON, 200, "no-store"},
		{"GET /syncs/progress/:document", "GET", "/syncs/progress/doc", "none", "", koAuth, 200, "no-store"},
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
		// Responses gin writes before its middleware chain runs (route "-"): trailing-slash redirects. SecurityHandler covers them.
		{"-", "GET", "/v1/works/", "none", "", nil, 301, "no-store"},
		{"-", "GET", "/opds/1.2/", "none", "", nil, 301, "no-store"},
		{"-", "GET", "/healthz/", "none", "", nil, 301, "no-store"},
		{"-", "HEAD", "/v1/files/f1/content/", "none", "", nil, 307, "no-store"},
		{"", "HEAD", "/healthz/", "none", "", nil, 404, "no-store"}, // HEAD is not registered for /healthz: unmatched, not redirected
		{"-", "POST", "/users/create/", "none", `{}`, ct, 307, "no-store"},
		{"-", "PUT", "/v1/ai/memories/", "admin", `{}`, ct, 307, "no-store"},
		{"", "GET", "/no-such-route", "none", "", nil, 404, "no-store"},
		{"", "GET", "/", "none", "", nil, 404, "no-store"},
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
		"X-Content-Type-Options": "nosniff",
		"X-Frame-Options":        "DENY",
		"Referrer-Policy":        "no-referrer",
		"Permissions-Policy":     "camera=(), microphone=(), geolocation=()",
		"Cache-Control":          wantCache,
	}
	for k, want := range exact {
		if got := h.Values(k); len(got) != 1 || got[0] != want {
			v = append(v, fmt.Sprintf("%s = %q, want %q", k, got, want))
		}
	}
	// The CSP is compared with a literal typed in this file and, independently, parsed directive by directive.
	wantCSP, known := wantCSPByClass[wantCache]
	if !known {
		v = append(v, fmt.Sprintf("no expected CSP for class %q: add it to wantCSPByClass", wantCache))
	}
	if got := h.Values("Content-Security-Policy"); len(got) != 1 || got[0] != wantCSP {
		v = append(v, fmt.Sprintf("Content-Security-Policy = %q, want %q", got, wantCSP))
	} else {
		v = append(v, cspViolations(got[0])...)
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
	for _, ri := range s.buildEngine(nil).Routes() {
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
		if c.route != "" && c.route != "-" {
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

const notRun = "<middleware did not run>"

func TestSecurityHeadersOnEveryRouteAndError(t *testing.T) {
	for _, tlsOn := range []bool{false, true} {
		s := headerServer(t, nil)
		// The probe runs right after SecurityHeaders and records the route gin actually matched, so every case's
		// route label is checked against what the request really hit (HRD-056 review F5c).
		seen := notRun
		r := s.buildRouter(func(c *gin.Context) { seen = c.Request.Method + " " + c.FullPath(); c.Next() })
		for _, c := range hdrCases() {
			name := fmt.Sprintf("tls=%v/%s %s auth=%s", tlsOn, c.method, c.path, c.auth)
			seen = notRun
			w := c.do(t, r, tlsOn)
			if w.Code == http.StatusNotModified {
				t.Errorf("%s: unexpected 304", name)
			}
			if w.Code != c.status {
				t.Errorf("%s: status %d, want %d (body %.80q)", name, w.Code, c.status, w.Body.String())
				continue
			}
			wantSeen := c.route
			switch c.route {
			case "-":
				wantSeen = notRun
			case "":
				wantSeen = c.method + " "
			}
			if seen != wantSeen {
				t.Errorf("%s: case is labelled route %q but the request hit %q", name, c.route, seen)
			}
			for _, vio := range headerViolations(w.Header(), tlsOn, c.cache, true) {
				t.Errorf("%s: %s", name, vio)
			}
			if c.status/100 == 3 && w.Header().Get("Location") == "" {
				t.Errorf("%s: redirect lost its Location", name)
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
	r := s.buildEngine(nil)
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

// SecurityHandler answers for everything the gin middleware chain cannot: a panic recovered in a middleware that sits
// before SecurityHeaders, and the trailing-slash redirect for every method.
func TestSecurityHandlerCoversPreMiddlewareResponses(t *testing.T) {
	gin.SetMode(gin.TestMode)
	o := SecurityOptions{HSTSMaxAge: 31536000, HTTP3: true, Address: "127.0.0.1:8443"}
	e := gin.New()
	e.Use(gin.Recovery(), func(c *gin.Context) { panic("before SecurityHeaders") }, SecurityHeaders(o))
	e.GET("/x", func(c *gin.Context) { c.Status(200) })
	h := SecurityHandler(o, e)
	w := hdrCase{method: "GET", path: "/x", auth: "none"}.do(t, h, true)
	if w.Code != 500 {
		t.Fatalf("status %d", w.Code)
	}
	for _, vio := range headerViolations(w.Header(), true, "no-store", true) {
		t.Errorf("panic before SecurityHeaders: %s", vio)
	}
	if w.Header().Get("Alt-Svc") != `h3=":8443"; ma=86400` {
		t.Errorf("Alt-Svc = %q", w.Header().Get("Alt-Svc"))
	}
	// and the redirect itself still points where gin always sent clients
	s := headerServer(t, nil)
	w = hdrCase{method: "GET", path: "/v1/works/?limit=2", auth: "none"}.do(t, s.Router(), true)
	if w.Code != 301 || w.Header().Get("Location") != "/v1/works?limit=2" {
		t.Errorf("redirect changed: %d %q", w.Code, w.Header().Get("Location"))
	}
}

// net/http deletes Cache-Control on its own error responses; cacheGuard must put the class value back, and on
// handler-owned routes an error must never keep the success lifetime the handler set before delegating.
func TestCacheGuardRestoresCacheControlOnNetHTTPErrors(t *testing.T) {
	gin.SetMode(gin.TestMode)
	dir := t.TempDir()
	f := filepath.Join(dir, "a.bin")
	if err := os.WriteFile(f, []byte("0123456789"), 0o600); err != nil {
		t.Fatal(err)
	}
	run := func(class string, handler gin.HandlerFunc, hdr map[string]string) *httptest.ResponseRecorder {
		e := gin.New()
		e.Use(func(c *gin.Context) {
			c.Writer.Header().Set("Cache-Control", class)
			c.Writer = &cacheGuard{ResponseWriter: c.Writer, fallback: class, owned: class == "no-store"}
			c.Next()
		})
		e.GET("/f", handler)
		return hdrCase{method: "GET", path: "/f", auth: "none", hdr: hdr}.do(t, e, false)
	}
	serve := func(c *gin.Context) { c.Header("Cache-Control", "private, max-age=86400"); c.File(f) }
	if w := run("no-store", serve, map[string]string{"Range": "bytes=9999-"}); w.Code != 416 || w.Header().Get("Cache-Control") != "no-store" {
		t.Errorf("owned 416: %d %q", w.Code, w.Header().Get("Cache-Control"))
	}
	if w := run("no-store", serve, nil); w.Code != 200 || w.Header().Get("Cache-Control") != "private, max-age=86400" {
		t.Errorf("owned success must keep the handler value: %d %q", w.Code, w.Header().Get("Cache-Control"))
	}
	// An error written after the handler already set the long lifetime (no net/http stripping involved): an owned
	// route must still answer no-store, a non-owned class keeps whatever the handler chose.
	late := func(c *gin.Context) { c.Header("Cache-Control", "private, max-age=86400"); c.String(404, "late error") }
	if w := run("no-store", late, nil); w.Code != 404 || w.Header().Get("Cache-Control") != "no-store" {
		t.Errorf("owned late error kept the success lifetime: %d %q", w.Code, w.Header().Get("Cache-Control"))
	}
	if w := run("private, no-cache", late, nil); w.Code != 404 || w.Header().Get("Cache-Control") != "private, max-age=86400" {
		t.Errorf("non-owned class must not override the handler: %d %q", w.Code, w.Header().Get("Cache-Control"))
	}
	// Same through the real middleware: a route the table lists as handler-owned (the pattern is what matters).
	e := gin.New()
	e.Use(SecurityHeaders(SecurityOptions{}))
	e.GET("/v1/covers/:id", func(c *gin.Context) {
		if c.Param("id") == "ok" {
			c.Header("Cache-Control", "private, max-age=86400")
			c.String(200, "fine")
			return
		}
		c.Header("Cache-Control", "private, max-age=86400")
		c.String(502, "late error")
	})
	for id, want := range map[string]string{"ok": "private, max-age=86400", "bad": "no-store"} {
		if w := (hdrCase{method: "GET", path: "/v1/covers/" + id, auth: "none"}).do(t, e, false); w.Header().Get("Cache-Control") != want {
			t.Errorf("handler-owned route, id %s: Cache-Control %q, want %q", id, w.Header().Get("Cache-Control"), want)
		}
	}
	missing := func(c *gin.Context) {
		c.Header("Cache-Control", "private, max-age=86400")
		c.File(filepath.Join(dir, "gone"))
	}
	if w := run("no-store", missing, nil); w.Code != 404 || w.Header().Get("Cache-Control") != "no-store" {
		t.Errorf("owned 404: %d %q", w.Code, w.Header().Get("Cache-Control"))
	}
	if w := run("private, no-cache", func(c *gin.Context) { http.ServeFile(c.Writer, c.Request, f) }, map[string]string{"Range": "bytes=9999-"}); w.Code != 416 || w.Header().Get("Cache-Control") != "private, no-cache" {
		t.Errorf("revalidate 416: %d %q", w.Code, w.Header().Get("Cache-Control"))
	}
}

// LCP success paths and net/http error paths, driven through the real fulfilled-artifact rig.
func TestLCPRoutesCarryHeadersOnSuccessAndNetHTTPErrors(t *testing.T) {
	r := newLCPRig(t, false)
	r.srv.Config.HSTSMaxAge = 31536000
	h := r.srv.Router()
	etag := `"sha256-` + r.file.SHA256 + `"`
	cases := []struct {
		method, path string
		hdr          map[string]string
		status       int
	}{
		{"GET", "/v1/files/" + r.file.ID + "/license", nil, 200},
		{"HEAD", "/v1/files/" + r.file.ID + "/license", nil, 200},
		{"GET", "/v1/files/" + r.file.ID + "/content", nil, 200},
		{"HEAD", "/v1/files/" + r.file.ID + "/content", nil, 200},
		{"GET", "/v1/files/" + r.file.ID + "/content", map[string]string{"Range": "bytes=4-9"}, 206},
		{"GET", "/v1/files/" + r.file.ID + "/content", map[string]string{"Range": "bytes=99999999-"}, 416},
		{"GET", "/v1/files/" + r.file.ID + "/content", map[string]string{"If-Match": `"other"`}, 412},
		{"GET", "/v1/files/" + r.file.ID + "/content", map[string]string{"If-None-Match": etag}, 304},
	}
	for _, tlsOn := range []bool{false, true} {
		for _, c := range cases {
			w := hdrCase{method: c.method, path: c.path, auth: "none", hdr: c.hdr}.do(t, h, tlsOn)
			name := fmt.Sprintf("tls=%v %s %s %v", tlsOn, c.method, c.path, c.hdr)
			if w.Code != c.status {
				t.Errorf("%s: status %d, want %d", name, w.Code, c.status)
				continue
			}
			for _, vio := range headerViolations(w.Header(), tlsOn, "private, no-cache", true) {
				t.Errorf("%s: %s", name, vio)
			}
			if strings.HasSuffix(c.path, "/license") && w.Header().Get("ETag") != "" {
				t.Errorf("%s: license route unexpectedly sets an ETag %q", name, w.Header().Get("ETag"))
			}
			if strings.HasSuffix(c.path, "/content") && c.status != 412 && c.status != 416 && w.Header().Get("ETag") != etag {
				t.Errorf("%s: ETag = %q", name, w.Header().Get("ETag"))
			}
		}
	}
}

// Covers are authenticated: the success response is private (never shared-cacheable) and varies by credential.
func TestCoverSuccessIsPrivateAndVariesByAuthorization(t *testing.T) {
	s := headerServer(t, nil)
	w := hdrCase{method: "GET", path: "/v1/covers/e1", auth: "basic"}.do(t, s.Router(), true)
	if w.Code != 200 || w.Header().Get("Cache-Control") != hdrCover {
		t.Fatalf("%d %q", w.Code, w.Header().Get("Cache-Control"))
	}
	ok := false
	for _, v := range w.Header().Values("Vary") {
		for _, tok := range strings.Split(v, ",") {
			ok = ok || strings.EqualFold(strings.TrimSpace(tok), "Authorization")
		}
	}
	if !ok {
		t.Errorf("Vary = %q, want Authorization among it", w.Header().Values("Vary"))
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
		{"csp-unsafe-inline-script", hset("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline' *")},
		{"csp-empty", hset("Content-Security-Policy", "")},
		{"csp-no-sandbox", hset("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")},
		{"csp-frame-ancestors-self", hset("Content-Security-Policy", "default-src 'none'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'; sandbox")},
		{"csp-extra-img-src", hset("Content-Security-Policy", wantCSPLiteral+"; img-src *")},
		{"csp-reordered-but-weaker-form-action", hset("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action *; sandbox")},
		{"csp-doubled", func(c *gin.Context) { c.Writer.Header().Add("Content-Security-Policy", wantCSPLiteral) }},
		{"xfo-sameorigin", hset("X-Frame-Options", "SAMEORIGIN")},
		{"referrer-unsafe-url", hset("Referrer-Policy", "unsafe-url")},
		{"permissions-camera-on", hset("Permissions-Policy", "camera=*, microphone=(), geolocation=()")},
		{"cache-private-max-age-on-error-class", hset("Cache-Control", "private, max-age=3600")},
		{"cache-doubled", func(c *gin.Context) { c.Writer.Header().Add("Cache-Control", "no-store") }},
		{"hsts-include-subdomains", hset("Strict-Transport-Security", hdrHSTSOne+"; includeSubDomains")},
		{"hsts-doubled", func(c *gin.Context) { c.Writer.Header().Add("Strict-Transport-Security", hdrHSTSOne) }},
		{"drop-nosniff", hdel("X-Content-Type-Options")},
		{"wrong-nosniff", hset("X-Content-Type-Options", "sniff")},
		{"drop-xfo", hdel("X-Frame-Options")},
		{"drop-referrer", hdel("Referrer-Policy")},
		{"drop-permissions", hdel("Permissions-Policy")},
		// net/http-style stripping at write time, outside the cacheGuard: the oracle must see the missing directive.
		{"drop-cache-control", func(c *gin.Context) { c.Writer = &stripOnWrite{ResponseWriter: c.Writer, key: "Cache-Control"} }},
		{"drop-cache-control-early", hdel("Cache-Control")}, // the guard restores this one: survives by design, see below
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
				// the bcrypt-backed KOSync success cases are exercised by TestSecurityHeadersOnEveryRouteAndError; under
				// -race they cost seconds each and would be repeated for every mutant
				if c.hdr["x-auth-key"] != "" || (c.path == "/users/create" && c.status == 201) {
					continue
				}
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
		if m.name == "drop-cache-control-early" {
			// Deleting the header BEFORE the response is written is repaired by cacheGuard, so the oracle correctly
			// sees a conforming response: the guard doing its job, not a hole in the oracle.
			if n := run(m.fn); n != 0 {
				t.Errorf("cacheGuard should have repaired an early Cache-Control deletion, %d violations", n)
			}
			continue
		}
		if run(m.fn) == 0 {
			t.Errorf("mutant %s SURVIVED: the oracle did not notice", m.name)
		}
	}
}

// stripOnWrite deletes a header at the moment the response head is committed, as net/http does on its error paths.
type stripOnWrite struct {
	gin.ResponseWriter
	key string
}

func (w *stripOnWrite) WriteHeader(code int) {
	w.Header().Del(w.key)
	w.ResponseWriter.WriteHeader(code)
}
func (w *stripOnWrite) WriteHeaderNow() { w.Header().Del(w.key); w.ResponseWriter.WriteHeaderNow() }
func (w *stripOnWrite) Write(b []byte) (int, error) {
	w.Header().Del(w.key)
	return w.ResponseWriter.Write(b)
}
func (w *stripOnWrite) WriteString(s string) (int, error) {
	w.Header().Del(w.key)
	return w.ResponseWriter.WriteString(s)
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
