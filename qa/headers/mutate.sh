#!/usr/bin/env bash
# qa/headers/mutate.sh [out.tsv] -- HRD-056 source-level mutation run.
# Each mutant edits ONE production file (perl, in place), runs the header/HSTS/config tests and records KILLED
# (a test failed) or SURVIVED. The file is restored from a byte copy after every mutant and on exit/interrupt.
# EQ-marked mutants are expected to survive (proven equivalent, reason in the comment above them); every other
# survivor is a hole in the tests. BUILD-FAILED means the mutant did not compile and proves nothing: fix the mutant.
# MUT_ONLY=<regex> re-runs a subset (appends to the output file).
# Must be run from the repository root; touches only the working tree files it names and restores them.
set -u
OUT=${1:-/dev/stdout}
S=server/internal/httpapi/security_headers.go R=server/internal/httpapi/router.go C=server/internal/config/config.go
TESTS='TestEveryRegisteredRouteIsClassified|TestSecurityHeadersOnEveryRouteAndError|TestHeadersKeep|TestHSTSOnlyWhereCorrect|TestAltSvc|TestRecovered|TestHeaderOracle|TestSecurityHandler|TestCacheGuard|TestLCPRoutesCarry|TestCoverSuccess|TestHSTSAndProxyTrust'
cur=""; trap '[ -n "$cur" ] && [ -f "$cur.mutbak" ] && mv -f "$cur.mutbak" "$cur"' EXIT INT TERM
mutate() { # name file perl-expr [EQ]
  local name=$1 f=$2 expr=$3 eq=${4:-}
  [[ -z ${MUT_ONLY:-} || $name =~ $MUT_ONLY ]] || return 0   # MUT_ONLY=regex re-runs a subset
  cur=$f; cp -p "$f" "$f.mutbak"; perl -0pi -e "$expr" "$f"
  local res
  if cmp -s "$f" "$f.mutbak"; then res=NOT-APPLIED
  else
    local o; o=$(cd server && go test -count=1 -run "$TESTS" ./internal/httpapi/ ./internal/config/ 2>&1)
    if echo "$o" | grep -q '^FAIL\|^--- FAIL'; then
      if echo "$o" | grep -q '\[build failed\]\|build failed'; then res=BUILD-FAILED; else res=KILLED; fi
    else res=SURVIVED; fi
  fi
  mv -f "$f.mutbak" "$f"; cur=""
  printf '%s\t%s\t%s\n' "$name" "$res" "${eq:+expected-equivalent}" >> "$OUT"
}
: > "$OUT"
# --- reviewer round-1 mutants R1..R26 (adapted to the final code) ---
mutate R1-content-no-store $S 's/("GET \/v1\/files\/:id\/content":\s+)cacheRevalidate/$1cacheNoStore/'
mutate R2-formats-no-store $S 's/("GET \/v1\/formats":\s+)cachePublicShort/$1cacheNoStore/'
mutate R3-works-public $S 's/("GET \/v1\/works":\s+)cacheNoStore/$1cachePublicShort/'
mutate R4-trustproxy-ignored $S 's/if !trustProxy \{/if false {/'
mutate R5-no-tls-check $S 's/if r\.TLS != nil \{/if false {/'
mutate R6-whole-xfp $S 's/first, _, _ := strings\.Cut\(r\.Header\.Get\("X-Forwarded-Proto"\), ","\)/first := r.Header.Get("X-Forwarded-Proto")/'
mutate R7-last-xfp $S 's/first, _, _ := strings\.Cut\(r\.Header\.Get\("X-Forwarded-Proto"\), ","\)/first := r.Header.Get("X-Forwarded-Proto"); if i := strings.LastIndex(first, ","); i >= 0 { first = first[i+1:] }/'
mutate R8-unmatched-public $S 's/cc, owned := cacheNoStore, false/cc, owned := cachePublicShort, false/'
mutate R9-owned-literal $S 's/if class == cacheHandlerOwned \{\s*owned = true\s*\} else \{\s*cc = class\s*\}/cc = class/s'
mutate R10-altsvc-dropped $S 's/if p\.altSvc != "" \{/if false {/'
mutate R11-csp-add $S 's/h\.Set\("Content-Security-Policy"/h.Add("Content-Security-Policy"/'
mutate R12-hsts-includesubdomains $S 's/p\.hsts = "max-age=" \+ strconv\.Itoa\(o\.HSTSMaxAge\)/p.hsts = "max-age=" + strconv.Itoa(o.HSTSMaxAge) + "; includeSubDomains"/'
mutate R13-csp-no-sandbox $S 's/; sandbox"\n/"\n/'
mutate R13c-csp-unsafe-inline $S 's/(const contentSecurityPolicy = ")[^"]*"/$1default-src \x27self\x27; script-src \x27unsafe-inline\x27 *"/'
mutate R13d-csp-empty $S 's/(const contentSecurityPolicy = ")[^"]*"/$1"/'
mutate R14-hsts-clamp-loose $C 's/n > 63072000/n > 630720000/'
mutate R15-hsts-clamp-boundary $C 's/n > 63072000/n >= 63072000/'
mutate R16-trust-parse-ignored $C 's/(b, err := strconv\.ParseBool\(v\)\n\t\tif err != nil)/$1 \&\& false/'
mutate R17-hsts-default-off $C 's/HSTSMaxAge: 31536000/HSTSMaxAge: 0/'
mutate R18-cover-public $R 's/"private, max-age=86400"\) \/\/ authenticated/"public, max-age=86400") \/\/ authenticated/'
mutate R19-hsts-on-plain $S 's/if p\.hsts != "" && tlsRequest\(r, p\.trustProxy\)/if p.hsts != ""/'
mutate R20-security-before-recovery $R 's/gin\.Recovery\(\), RequestID\(\), s\.accessLog\(\), SecurityHeaders\(s\.securityOptions\(\)\)/SecurityHeaders(s.securityOptions()), gin.Recovery(), RequestID(), s.accessLog()/' EQ
mutate R21-license-no-store $S 's/("GET \/v1\/files\/:id\/license":\s+)cacheRevalidate/$1cacheNoStore/'
mutate R22-xfp-no-trim $S 's/strings\.EqualFold\(strings\.TrimSpace\(first\), "https"\)/strings.EqualFold(first, "https")/'
mutate R23-revalidate-weak $S 's/cacheRevalidate cacheClass = "private, no-cache"/cacheRevalidate cacheClass = "private, max-age=3600"/'
mutate R24-xfo-sameorigin $S 's/"X-Frame-Options", "DENY"/"X-Frame-Options", "SAMEORIGIN"/'
mutate R25-trustproxy-default-true $R 's/TrustProxyTLS: s\.Config\.TrustProxyTLS/TrustProxyTLS: true/'
mutate R26-route-key-from-path $S 's/c\.Request\.Method\+" "\+c\.FullPath\(\)\]/c.Request.Method+" "+c.Request.URL.Path]/'
# --- new mutants for the round-1 fixes ---
mutate N1-no-outer-wrapper $R 's/return SecurityHandler\(s\.securityOptions\(\), s\.buildEngine\(afterSecurity\)\)/return s.buildEngine(afterSecurity)/'
mutate N2-no-cache-guard $S 's/\n\t\tc\.Writer = &cacheGuard\{[^\n]*\}/\n\t\t_ = owned/'
mutate N3-guard-not-owned $S 's/owned: owned\}/owned: owned \&\& false}/'
mutate N4-cover-no-vary $R 's/\n\tc\.Writer\.Header\(\)\.Add\("Vary", "Authorization"\)[^\n]*//'
mutate N5-wrapper-sets-nothing $S 's/p\.set\(w\.Header\(\), r\)\n\t\tnext/_ = p\n\t\tnext/'
mutate N6-guard-ignores-missing $S 's/h\.Get\("Cache-Control"\) == "" \|\|/false ||/'
mutate N7-guard-owned-error-kept $S 's/code >= http\.StatusBadRequest\) \{/code >= 600) {/'
# EQ: the handler replaces Cache-Control on success and every error is no-store either way, so owned vs no-store is unobservable on this route.
mutate N8-head-cover-no-store $S 's/("HEAD \/v1\/covers\/:id":\s+)cacheHandlerOwned/$1cacheNoStore/' EQ
mutate N9-hsts-halved $S 's/strconv\.Itoa\(o\.HSTSMaxAge\)/strconv.Itoa(o.HSTSMaxAge\/2)/'
mutate N10-permissions-geo-on $S 's/camera=\(\), microphone=\(\), geolocation=\(\)/camera=(), microphone=(), geolocation=*/'
mutate N11-nosniff-dropped $S 's/\n\th\.Set\("X-Content-Type-Options", "nosniff"\)//'
mutate N12-referrer-origin $S 's/"Referrer-Policy", "no-referrer"/"Referrer-Policy", "origin"/'
mutate N13-hsts-negative-ok $C 's/n < 0 \|\| n > 63072000/n < -1 || n > 63072000/'
mutate N14-route-unclassified $S 's/\t"GET \/opds\/2\.0":[^\n]*\n//'
mutate N15-guard-no-write-path $S 's/g\.decide\(g\.ResponseWriter\.Status\(\)\)\n\treturn g\.ResponseWriter\.Write\(b\)/return g.ResponseWriter.Write(b)/'
mutate N16-guard-no-writeheader $S 's/func \(g \*cacheGuard\) WriteHeader\(code int\) \{ g\.decide\(code\);/func (g *cacheGuard) WriteHeader(code int) {/'
mutate N17-csp-per-route-dropped-on-redirect $S 's/h\.Set\("Referrer-Policy", "no-referrer"\)/if r.Method == "GET" { h.Set("Referrer-Policy", "no-referrer") }/'
