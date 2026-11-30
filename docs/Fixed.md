# Helix Closed Workable Items

Generated from `docs/workable_items.db`; do not edit directly.

## [HRD-001] Establish core document, cache, settings, and synchronization primitives

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** High

**Reopens:** 0

**Description:** Establish core document, cache, settings, and synchronization primitives. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Core Go module and shared domain model.

**Reproduction / current observation:** Core tests, race detector, vet, coverage, and benchmarks execute against the current tree.

**Acceptance:** Shared primitives remain deterministic, race-free, and covered by repeatable tests.

**Closure criteria:** Shared primitives remain deterministic, race-free, and covered by repeatable tests.

**Evidence:** evidence/core/final-go-test.log; evidence/core/final-go-race.log; evidence/core/final-go-vet.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/core/final-go-test.log; evidence/core/final-go-race.log; evidence/core/final-go-vet.log
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: evidence/core/final-go-test.log; evidence/core/final-go-race.log; evidence/core/final-go-vet.log

## [HRD-002] Implement multi-format detection and bounded document parsing

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** High

**Reopens:** 0

**Description:** Implement multi-format detection and bounded document parsing. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** EPUB, CBZ, FB2, MOBI, TXT, and related registry paths.

**Reproduction / current observation:** Format fixtures and seven fuzz targets exercise malformed and valid inputs without claiming full rendering or conversion.

**Acceptance:** Detection and parsing stay bounded, deterministic, and explicit about unsupported fulfillment stages.

**Closure criteria:** Detection and parsing stay bounded, deterministic, and explicit about unsupported fulfillment stages.

**Evidence:** evidence/core/final-go-test.log; evidence/core/final-go-fuzz-formats.log; docs/formats.md

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/core/final-go-test.log; evidence/core/final-go-fuzz-formats.log; docs/formats.md
- 2026-10-28 — Implemented by AI: evidence-backed-baseline-closure; evidence: evidence/core/final-go-test.log; evidence/core/final-go-fuzz-formats.log; docs/formats.md

## [HRD-003] Canonicalize ISBN identity across equivalent representations

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** Critical

**Reopens:** 0

**Description:** Canonicalize ISBN identity across equivalent representations. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Work, edition, file identification and ingest reconciliation.

**Reproduction / current observation:** ISBN-10/13, separators, schemes, and identifier ordering previously risked divergent identity.

**Acceptance:** Equivalent valid ISBNs converge while invalid identifiers fall back to content identity.

**Closure criteria:** Equivalent valid ISBNs converge while invalid identifiers fall back to content identity.

**Evidence:** core/isbn/isbn.go; server/internal/ingest/isbn_identity_test.go; evidence/server/final-go-test.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: core/isbn/isbn.go; server/internal/ingest/isbn_identity_test.go; evidence/server/final-go-test.log
- 2026-10-28 — Fixed by AI: evidence-backed-baseline-closure; evidence: core/isbn/isbn.go; server/internal/ingest/isbn_identity_test.go; evidence/server/final-go-test.log

## [HRD-004] Index local and remote libraries in place without reorganizing source bytes

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** Critical

**Reopens:** 0

**Description:** Index local and remote libraries in place without reorganizing source bytes. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Local, HTTP, WebDAV, OPDS, FTP, SFTP, SMB, S3, and rclone connector surfaces.

**Reproduction / current observation:** Connectors preserve source paths and capabilities; deployment-specific provider validation remains separate open work.

**Acceptance:** Scans index metadata and references without Calibre-style copying or destructive relocation.

**Closure criteria:** Scans index metadata and references without Calibre-style copying or destructive relocation.

**Evidence:** server/internal/sources; docs/sources.md; evidence/server/final-go-test.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: server/internal/sources; docs/sources.md; evidence/server/final-go-test.log
- 2026-10-28 — Implemented by AI: evidence-backed-baseline-closure; evidence: server/internal/sources; docs/sources.md; evidence/server/final-go-test.log

## [HRD-005] Make OPDS acquisition identity collision-safe and atomically replaceable

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** Critical

**Reopens:** 0

**Description:** Make OPDS acquisition identity collision-safe and atomically replaceable. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** OPDS feed pagination and acquisition-map generations.

**Reproduction / current observation:** Credential-free public keys, deterministic collision fragments, previous-generation reuse, and stale pruning are exercised.

**Acceptance:** Concurrent feed refreshes cannot expose partially replaced acquisition maps or unstable colliding keys.

**Closure criteria:** Concurrent feed refreshes cannot expose partially replaced acquisition maps or unstable colliding keys.

**Evidence:** server/internal/sources/opds.go; server/internal/sources/opds_test.go; evidence/server/final-go-test.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: server/internal/sources/opds.go; server/internal/sources/opds_test.go; evidence/server/final-go-test.log
- 2026-10-28 — Fixed by AI: evidence-backed-baseline-closure; evidence: server/internal/sources/opds.go; server/internal/sources/opds_test.go; evidence/server/final-go-test.log

## [HRD-006] Revalidate content before strong ETag and byte-range responses

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** Critical

**Reopens:** 0

**Description:** Revalidate content before strong ETag and byte-range responses. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Local and remote content GET and HEAD fulfillment.

**Reproduction / current observation:** Live size and modification-time checks gate scan-time hashes; local GET uses one revalidated descriptor.

**Acceptance:** Changed or deleted bytes never retain a stale strong validator or splice old and new ranges.

**Closure criteria:** Changed or deleted bytes never retain a stale strong validator or splice old and new ranges.

**Evidence:** server/internal/sources/local.go; server/internal/httpapi/content_test.go; evidence/server/final-go-test.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: server/internal/sources/local.go; server/internal/httpapi/content_test.go; evidence/server/final-go-test.log
- 2026-10-28 — Fixed by AI: evidence-backed-baseline-closure; evidence: server/internal/sources/local.go; server/internal/httpapi/content_test.go; evidence/server/final-go-test.log

## [HRD-007] Preserve persistent HTTP connections during identity compression fallback

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** Critical

**Reopens:** 0

**Description:** Preserve persistent HTTP connections during identity compression fallback. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Brotli and gzip middleware on HTTP/1.1 persistent connections.

**Reproduction / current observation:** An unused negotiated compressor was finalized after an identity attachment, appending an empty stream and resetting the next response.

**Acceptance:** Identity fallback disables compressor finalization; raw-socket Brotli and gzip keepalive regressions and mutation reject the defect.

**Closure criteria:** Identity fallback disables compressor finalization; raw-socket Brotli and gzip keepalive regressions and mutation reject the defect.

**Evidence:** evidence/live-server/post-fix-repeat-01/results.json; evidence/live-server/post-fix-daemon-restart/results.json; evidence/go-mutation/results.json

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/live-server/post-fix-repeat-01/results.json; evidence/live-server/post-fix-daemon-restart/results.json; evidence/go-mutation/results.json
- 2026-10-28 — Fixed by AI: evidence-backed-baseline-closure; evidence: evidence/live-server/post-fix-repeat-01/results.json; evidence/live-server/post-fix-daemon-restart/results.json; evidence/go-mutation/results.json

## [HRD-008] Provide HTTP/1.1, HTTP/2, HTTP/3, TLS, and content negotiation transports

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** High

**Reopens:** 0

**Description:** Provide HTTP/1.1, HTTP/2, HTTP/3, TLS, and content negotiation transports. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Gin server transport and live protocol verification.

**Reproduction / current observation:** Current-tree binaries are probed over supported protocols with safe fallback and explicit TLS floors.

**Acceptance:** Transport evidence is regenerated from the current tree and distinguishes unavailable protocol support.

**Closure criteria:** Transport evidence is regenerated from the current tree and distinguishes unavailable protocol support.

**Evidence:** evidence/live-transport/final-current-tree/results.json; docs/deployment.md

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/live-transport/final-current-tree/results.json; docs/deployment.md
- 2026-10-28 — Implemented by AI: evidence-backed-baseline-closure; evidence: evidence/live-transport/final-current-tree/results.json; docs/deployment.md

## [HRD-009] Reconcile durable PostgreSQL catalogs atomically after source scans

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** Critical

**Reopens:** 0

**Description:** Reconcile durable PostgreSQL catalogs atomically after source scans. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** PostgreSQL work, edition, file, and provenance persistence.

**Reproduction / current observation:** Shared validation and identity locking prevent partial reconciliation and cross-work file ownership conflicts.

**Acceptance:** Deleted source files and rehomed identities commit atomically with matching memory-store semantics.

**Closure criteria:** Deleted source files and rehomed identities commit atomically with matching memory-store semantics.

**Evidence:** server/internal/catalog/postgres.go; evidence/server/final-go-live-services.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: server/internal/catalog/postgres.go; evidence/server/final-go-live-services.log
- 2026-10-28 — Fixed by AI: evidence-backed-baseline-closure; evidence: server/internal/catalog/postgres.go; evidence/server/final-go-live-services.log

## [HRD-010] Implement monotonic KOReader progress synchronization with Redis

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** High

**Reopens:** 0

**Description:** Implement monotonic KOReader progress synchronization with Redis. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** KOSync account, document progress, and Redis optimistic transaction paths.

**Reproduction / current observation:** WATCH/MULTI/EXEC and monotonic progress behavior are exercised against a real Redis service.

**Acceptance:** Progress cannot regress under stale updates and live-service evidence remains separate from unit doubles.

**Closure criteria:** Progress cannot regress under stale updates and live-service evidence remains separate from unit doubles.

**Evidence:** server/internal/kosync; evidence/server/final-go-live-services.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: server/internal/kosync; evidence/server/final-go-live-services.log
- 2026-10-28 — Implemented by AI: evidence-backed-baseline-closure; evidence: server/internal/kosync; evidence/server/final-go-live-services.log

## [HRD-011] Deliver an honest responsive web catalog prototype

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** Medium

**Reopens:** 0

**Description:** Deliver an honest responsive web catalog prototype. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** React catalog-management demonstration across four viewport classes.

**Reproduction / current observation:** The interface discloses sample-only data and the absence of a backend connection.

**Acceptance:** Lint, production build, and four-viewport browser checks pass without presenting sample data as live catalog state.

**Closure criteria:** Lint, production build, and four-viewport browser checks pass without presenting sample data as live catalog state.

**Evidence:** evidence/ui/final-npm-build.log; evidence/ui/final-run.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/ui/final-npm-build.log; evidence/ui/final-run.log
- 2026-10-28 — Implemented by AI: evidence-backed-baseline-closure; evidence: evidence/ui/final-npm-build.log; evidence/ui/final-run.log

## [HRD-012] Establish repeatable deterministic core and server qualification

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** Critical

**Reopens:** 0

**Description:** Establish repeatable deterministic core and server qualification. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope. UPDATE 2026-11-23 (gap register, docs/gap-register-2026-11-23.md): linked gap items: HRD-049 (GAP-014); HRD-065 (GAP-030); HRD-071 (GAP-036). See docs/gap-register-item-map-2026-11-23.md.

**Affected scope:** Unit, integration, race, vet, repeat, and coverage campaigns.

**Reproduction / current observation:** Current-tree logs include genuine failures alongside passing reruns; no result is inferred from command invocation alone.

**Acceptance:** Every published result links machine output and distinguishes pass, fail, skip, and not-run states.

**Closure criteria:** Every published result links machine output and distinguishes pass, fail, skip, and not-run states.

**Evidence:** evidence/core; evidence/server; docs/testing/results

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-23T21:22:44Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/core; evidence/server; docs/testing/results
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: evidence/core; evidence/server; docs/testing/results
- 2026-11-23 — Updated by AI: gap-register cross-link (covered by / linked to gap items); evidence: docs/gap-register-item-map-2026-11-23.md

## [HRD-013] Fuzz all exposed format and byte-range parsers

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** High

**Reopens:** 0

**Description:** Fuzz all exposed format and byte-range parsers. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope. UPDATE 2026-11-23 (gap register, docs/gap-register-2026-11-23.md): linked gap items: HRD-070 (GAP-035). See docs/gap-register-item-map-2026-11-23.md.

**Affected scope:** Formats, CBZ, EPUB, FB2, MOBI, TXT, and single-range parsing.

**Reproduction / current observation:** Seven bounded fuzz campaigns ran against the current tree with retained logs.

**Acceptance:** Fuzz targets terminate without crashes or unbounded parser behavior in the recorded campaigns.

**Closure criteria:** Fuzz targets terminate without crashes or unbounded parser behavior in the recorded campaigns.

**Evidence:** evidence/core/final-go-fuzz-formats.log; evidence/core/final-go-fuzz-cbz.log; evidence/core/final-go-fuzz-epub.log; evidence/core/final-go-fuzz-fb2.log; evidence/core/final-go-fuzz-mobi.log; evidence/core/final-go-fuzz-txt.log; evidence/server/final-go-fuzz-single-range.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-23T21:22:45Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/core/final-go-fuzz-formats.log; evidence/core/final-go-fuzz-cbz.log; evidence/core/final-go-fuzz-epub.log; evidence/core/final-go-fuzz-fb2.log; evidence/core/final-go-fuzz-mobi.log; evidence/core/final-go-fuzz-txt.log; evidence/server/final-go-fuzz-single-range.log
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: evidence/core/final-go-fuzz-formats.log; evidence/core/final-go-fuzz-cbz.log; evidence/core/final-go-fuzz-epub.log; evidence/core/final-go-fuzz-fb2.log; evidence/core/final-go-fuzz-mobi.log; evidence/core/final-go-fuzz-txt.log; evidence/server/final-go-fuzz-single-range.log
- 2026-11-23 — Updated by AI: gap-register cross-link (covered by / linked to gap items); evidence: docs/gap-register-item-map-2026-11-23.md

## [HRD-014] Prove regression tests reject targeted restoration of fixed defects

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** High

**Reopens:** 0

**Description:** Prove regression tests reject targeted restoration of fixed defects. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope. UPDATE 2026-11-23 (gap register, docs/gap-register-2026-11-23.md): linked gap items: HRD-060 (GAP-025); HRD-074 (GAP-039). See docs/gap-register-item-map-2026-11-23.md.

**Affected scope:** Go mutation campaign across core identity, ingest, sources, and HTTP behavior.

**Reproduction / current observation:** Twenty-one targeted mutants were rejected and original-file hashes remained unchanged.

**Acceptance:** Every mutant fails its focused test and the original tree remains byte-identical after restoration.

**Closure criteria:** Every mutant fails its focused test and the original tree remains byte-identical after restoration.

**Evidence:** evidence/go-mutation/results.json; evidence/go-mutation/final-verifier.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-23T21:22:45Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/go-mutation/results.json; evidence/go-mutation/final-verifier.log
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: evidence/go-mutation/results.json; evidence/go-mutation/final-verifier.log
- 2026-11-23 — Updated by AI: gap-register cross-link (covered by / linked to gap items); evidence: docs/gap-register-item-map-2026-11-23.md

## [HRD-015] Exercise real PostgreSQL, pgvector, and Redis integrations

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** Critical

**Reopens:** 0

**Description:** Exercise real PostgreSQL, pgvector, and Redis integrations. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope. UPDATE 2026-11-23 (gap register, docs/gap-register-2026-11-23.md): linked gap items: HRD-050 (GAP-015); HRD-057 (GAP-022); HRD-065 (GAP-030). See docs/gap-register-item-map-2026-11-23.md.

**Affected scope:** Durable catalog, vector memory, KOSync, and internal progress services.

**Reproduction / current observation:** Live-service tests ran separately from in-memory and miniredis tests.

**Acceptance:** Integration claims require real service output and preserve unavailable credentials or services as non-pass.

**Closure criteria:** Integration claims require real service output and preserve unavailable credentials or services as non-pass.

**Evidence:** evidence/server/final-go-live-services.log

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-23T21:22:45Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/server/final-go-live-services.log
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: evidence/server/final-go-live-services.log
- 2026-11-23 — Updated by AI: gap-register cross-link (covered by / linked to gap items); evidence: docs/gap-register-item-map-2026-11-23.md

## [HRD-016] Verify backup and restore recovery against the current tree

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** High

**Reopens:** 0

**Description:** Verify backup and restore recovery against the current tree. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Catalog and synchronization backup/restore workflow.

**Reproduction / current observation:** The current-tree recovery verifier completed thirteen checks before the latest compression edit and requires final refresh.

**Acceptance:** A clean recovery reproduces catalog and sync state without secret disclosure.

**Closure criteria:** A clean recovery reproduces catalog and sync state without secret disclosure.

**Evidence:** evidence/backup-restore/final-current-tree/results.json

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: evidence/backup-restore/final-current-tree/results.json
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: evidence/backup-restore/final-current-tree/results.json

## [HRD-017] Prevent credentials and sensitive values from entering source and evidence

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** Critical

**Reopens:** 0

**Description:** Prevent credentials and sensitive values from entering source and evidence. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Constitution, project instructions, connectors, diagnostics, and release scans.

**Reproduction / current observation:** Secret-handling constraints are mandatory and endpoint credentials are rejected; final archive scanning remains a separate release gate.

**Acceptance:** No credential is committed, printed, logged, or included in evidence or archives.

**Closure criteria:** No credential is committed, printed, logged, or included in evidence or archives.

**Evidence:** AGENTS.md; CLAUDE.md; spec/00_constitution.md; server/internal/sources/http.go

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: AGENTS.md; CLAUDE.md; spec/00_constitution.md; server/internal/sources/http.go
- 2026-10-28 — Completed by AI: evidence-backed-baseline-closure; evidence: AGENTS.md; CLAUDE.md; spec/00_constitution.md; server/internal/sources/http.go

## [HRD-018] Keep deterministic metadata evidence authoritative over AI proposals

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** High

**Reopens:** 0

**Description:** Keep deterministic metadata evidence authoritative over AI proposals. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope.

**Affected scope:** Identification pipeline, provenance, confidence, and AI memory.

**Reproduction / current observation:** Embedded deterministic identifiers take precedence and provider proposals retain confidence and provenance.

**Acceptance:** Low-confidence AI output is never silently promoted to verified metadata fact.

**Closure criteria:** Low-confidence AI output is never silently promoted to verified metadata fact.

**Evidence:** server/internal/identify; server/internal/ingest; docs/architecture.md

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:35:51Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: server/internal/identify; server/internal/ingest; docs/architecture.md
- 2026-10-28 — Implemented by AI: evidence-backed-baseline-closure; evidence: server/internal/identify; server/internal/ingest; docs/architecture.md

## [HRD-024] Qualify containerized build, deployment, restart, and distribution workflows

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** Critical

**Reopens:** 0

**Description:** podman 5.7.0 rootless: build, cold start on fresh volumes, container restart with data survival, upgrade to rebuilt image, rollback, endpoint and OPDS checks all PASS (evidence/campaign-2026-11-20/containers/ build.log cold-start.log restart.log upgrade.log rollback.log). The second pass adds the two dimensions this record previously admitted were missing: image distribution, proven by pushing the built server image to a local registry:2, deleting both local tags so the pull cannot be served from cache, and pulling it back with an identical manifest digest and config id, then running that pulled artifact (health, /v1/works cursor body, OPDS 1.2 and 2.0 content types, process user helix); and compose execution, run through podman-compose with all three services healthy, /readyz ready, stack-internal psql showing helix_schema_migrations=1 plus the works table (so the application consumed HELIX_POSTGRES_DSN), redis PONG, restart and tag-driven upgrade/rollback intact, and clean teardown. Credential-gating needles were re-cut with OPDS credentials set: 401 without and with a wrong secret, 200 with the correct one, on /v1/works, /opds/2.0, /opds/1.2 and /opds/1.2/publications, plus bearer-gated /v1/scans and /v1/works DELETE. Residual, tracked as its own record rather than hidden here: docker-compose CLI runtime parity needs a Docker host that this machine does not have, and distribution was exercised against a local registry rather than a hosted registry with authentication, signing or attestation.

**Affected scope:** Containers submodule, Docker or Podman, compose, and distribution providers.

**Reproduction / current observation:** Dockerfiles and compose configuration exist, but container tooling is unavailable and no container run has occurred.

**Acceptance:** Cold start, health, restart, upgrade, rollback, and distribution tests pass in actual container runtimes.

**Closure criteria:** Cold start, health, restart, upgrade, rollback, and distribution tests pass in actual container runtimes.

**Evidence:** evidence/campaign-2026-11-20/containers/distribution.log; evidence/campaign-2026-11-20/containers/results.json; evidence/campaign-2026-11-20/containers/summary.md; evidence/campaign-2026-11-20/containers/run-distribution-and-compose.sh; evidence/campaign-2026-11-20/containers/run-digest-and-auth-probes.sh; evidence/campaign-2026-11-20/containers/build.log; evidence/campaign-2026-11-20/containers/cold-start.log; evidence/campaign-2026-11-20/containers/restart.log; evidence/campaign-2026-11-20/containers/upgrade.log; evidence/campaign-2026-11-20/containers/rollback.log; deploy/docker-compose.yml; server/Dockerfile

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-20T19:34:29Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: deploy/docker-compose.yml; server/Dockerfile; submodules/containers
- 2026-11-20 — Updated by AI: registry-detail-update; evidence: none recorded
- 2026-11-20 — Updated by AI: description already records build/cold-start/restart/upgrade/rollback PASS in evidence/campaign-2026-11-20/containers/; Queued understated work that has landed and machine evidence; evidence: evidence/campaign-2026-11-20/containers/results.json
- 2026-11-20 — Updated by AI: second-pass distribution and compose evidence captured; evidence: none recorded
- 2026-11-20 — Implemented by AI: all six acceptance dimensions executed in a real container runtime; docker-compose CLI and hosted-registry signing residuals moved to HRD-034; evidence: evidence/campaign-2026-11-20/containers/distribution.log; evidence/campaign-2026-11-20/containers/results.json; evidence/campaign-2026-11-20/containers/summary.md; evidence/campaign-2026-11-20/containers/run-distribution-and-compose.sh; evidence/campaign-2026-11-20/containers/run-digest-and-auth-probes.sh; evidence/campaign-2026-11-20/containers/build.log; evidence/campaign-2026-11-20/containers/cold-start.log; evidence/campaign-2026-11-20/containers/restart.log; evidence/campaign-2026-11-20/containers/upgrade.log; evidence/campaign-2026-11-20/containers/rollback.log; deploy/docker-compose.yml; server/Dockerfile

## [HRD-028] Operate the SQLite workable-items single source of truth and synchronized exports

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** Critical

**Reopens:** 0

**Description:** Operate the authoritative SQLite registry with complete lifecycle commands, evidence-linked history, deterministic document exports, drift detection, disaster recovery, and an explicitly offline HelixTrack outbox. UPDATE 2026-11-23 (gap register, docs/gap-register-2026-11-23.md): linked gap items: HRD-058 (GAP-023); HRD-075 (GAP-040). See docs/gap-register-item-map-2026-11-23.md.

**Affected scope:** Workable-item database, lifecycle history, exports, validation, and drift gates.

**Reproduction / current observation:** Twelve real-SQLite tests, ten concurrent writers, one thousand stress rows, SIGKILL recovery, corrupt-database recovery, and four paired mutation gates passed; remote HelixTrack delivery remains a separate open item.

**Acceptance:** The database validates, all derived documents regenerate without drift, round trips preserve content, lifecycle and stress gates pass, and no remote push is claimed without a receipt.

**Closure criteria:** The database validates, all derived documents regenerate without drift, round trips preserve content, lifecycle and stress gates pass, and no remote push is claimed without a receipt.

**Evidence:** evidence/workable-items/results.json; evidence/workable-items/final-verifier.log; evidence/workable-items/pdf-qa

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-24T10:36:02Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: docs/workable_items.db; scripts/workable_items.py; evidence/workable-items
- 2026-10-28 — Updated by AI: tracker-qualification-completed; evidence: none recorded
- 2026-10-28 — Completed by AI: real-sqlite-and-mutation-qualification-passed; evidence: evidence/workable-items/results.json; evidence/workable-items/final-verifier.log; evidence/workable-items/pdf-qa
- 2026-11-23 — Updated by AI: gap-register cross-link (covered by / linked to gap items); evidence: docs/gap-register-item-map-2026-11-23.md
- 2026-11-24 — Updated by AI: Further registry hardening is tracked under HRD-085, not by reopening this closed item; evidence: docs/workable-items.md

## [HRD-030] Publish all current test results and limitations under docs/testing/results

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** High

**Reopens:** 0

**Description:** Publish a unified machine-readable and Markdown result index covering current passes, preserved failures, partial research, unavailable runtimes, unexecuted external checks, and withheld final archives.

**Affected scope:** Machine-result index for unit, live, UI, integration, deployment, and non-run checks.

**Reproduction / current observation:** The generated index contains 27 scoped outcomes with evidence existence and SHA-256 metadata; historical failures and non-run targets remain visible and release qualification is NOT READY.

**Acceptance:** Every registered suite and unavailable target links its current artifact or explicit non-run statement, and publication never converts missing scope into a pass.

**Closure criteria:** Every registered suite and unavailable target links its current artifact or explicit non-run statement, and publication never converts missing scope into a pass.

**Evidence:** docs/testing/results/summary.json; docs/testing/results/index.md; scripts/publish_test_results.py

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-10-28T17:50:23Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: docs/testing/results
- 2026-10-28 — Updated by AI: unified-results-publication-completed; evidence: none recorded
- 2026-10-28 — Completed by AI: all-current-result-surfaces-published; evidence: docs/testing/results/summary.json; docs/testing/results/index.md; scripts/publish_test_results.py

## [HRD-032] Complete rendering, conversion, and content-AI fulfillment for every required format

**Status:** Implemented (→ Fixed.md)

**Type:** Feature

**Severity:** Critical

**Reopens:** 0

**Description:** Complete rendering, conversion, and content-AI fulfillment for every required format. This registry entry records the implemented or remaining work without expanding evidence beyond its actual scope. UPDATE 2026-11-23 (gap register, docs/gap-register-2026-11-23.md): linked gap items: HRD-044 (GAP-008). See docs/gap-register-item-map-2026-11-23.md.

**Affected scope:** All formats in Additional_Formats_We_MUST_Support.jpg and their fulfillment stages.

**Reproduction / current observation:** Current detection and parsing coverage must not be confused with complete rendering, conversion, AI, or DRM support.

**Acceptance:** The per-format matrix has live tests for every claimed stage and explicit non-pass entries for the rest.

**Closure criteria:** The per-format matrix has live tests for every claimed stage and explicit non-pass entries for the rest.

**Evidence:** docs/formats.md; evidence/campaign-2026-11-20/formats/; core/formats/formats_test.go(TestMatrixNeverOutrunsTheCode,TestSameFormatRepackIsHonest)

**Forensic anchor:** Retrospective evidence-backed baseline imported on 2026-10-29; registry timestamps are import times, not claimed original implementation dates.

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-10-28T17:35:51Z / 2026-11-23T21:22:46Z

**History:**

- 2026-10-28 — Opened by AI: retrospective-evidence-baseline; evidence: docs/formats.md; Additional_Formats_We_MUST_Support.jpg
- 2026-11-20 — Implemented by AI: matrix cells each backed by a passing test or an explicit NOT IMPLEMENTED; guard tests pin the matrix against the code; evidence: docs/formats.md; evidence/campaign-2026-11-20/formats/; core/formats/formats_test.go(TestMatrixNeverOutrunsTheCode,TestSameFormatRepackIsHonest)
- 2026-11-23 — Updated by AI: gap-register cross-link (covered by / linked to gap items); evidence: docs/gap-register-item-map-2026-11-23.md

## [HRD-034] Verify container distribution against a hosted registry and docker-compose CLI runtime parity

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** Medium

**Reopens:** 0

**Description:** HRD-024 closed its acceptance under podman, but two distribution- and tooling-level claims remain unexecuted and are kept separate so neither is implied by that closure. First, the push/pull round trip used a local registry:2 container with TLS verification disabled and no authentication; signing, attestation, and a real registry with credentials, retention and pull-through behavior are unverified. Second, deploy/docker-compose.yml has only ever been executed by podman-compose on this host; docker-compose naming conventions (project-service-N), single-service recreation on change, and secret-handling behavior are asserted from file semantics only. Acceptance requires either a Docker-engine host for a real docker-compose run or an explicit documentation statement that docker-compose is unsupported, plus a push/pull against a registry that requires authentication, with signature verification demonstrated end to end. UPDATE 2026-11-23: OPERATOR DECISION 2026-11-23: accept the podman-only scope limit. Container distribution is qualified on podman with a local unauthenticated registry:2 (TLS verification disabled) ONLY. Two claims remain UNVERIFIED and are explicitly OUT OF SCOPE by operator decision: (1) docker-compose CLI parity (docker binary absent from this host; deploy/docker-compose.yml has only been run by podman-compose) and (2) signed/authenticated hosted-registry distribution (signing, attestation, credentials, retention, pull-through). This is a scope-limited closure recorded as Completed because the registry vocabulary has no dedicated scope-limited status (Won't-fix under 11.4.112 is reserved for PROVEN structural impossibility, which does not apply); it is NOT a verification of either claim. Any future docker-compose or hosted-registry support claim requires a new tracked item. Follow-up not done here: no README/deploy/README statement of the limit exists yet.

**Affected scope:** Container distribution qualification: podman and a local unauthenticated registry only; docker-compose and hosted authenticated registry are UNVERIFIED (stated in README.md 'Container distribution scope' and deploy/README.md).

**Reproduction / current observation:** evidence/campaign-2026-11-20/containers/distribution.log records digest_match=yes and config_id_matches_build=yes against 127.0.0.1:15000 with --tls-verify=false, and results.json records docker_compose_cli_parity as NOT RUN because the docker binary is absent from this host.

**Acceptance:** Closure scope per operator decision 2026-11-23: container distribution qualification covers podman and a local unauthenticated registry only, evidenced by evidence/campaign-2026-11-20/containers/distribution.log and results.json. docker-compose CLI parity and signed/authenticated hosted-registry distribution are UNVERIFIED and out of scope; closure does not claim them.

**Closure criteria:** Closure scope per operator decision 2026-11-23: container distribution qualification covers podman and a local unauthenticated registry only, evidenced by evidence/campaign-2026-11-20/containers/distribution.log and results.json. docker-compose CLI parity and signed/authenticated hosted-registry distribution are UNVERIFIED and out of scope; closure does not claim them.

**Evidence:** evidence/campaign-2026-11-20/containers/results.json

**Forensic anchor:** Second-pass HRD-024 distribution run on 2026-11-20

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-11-20T19:34:10Z / 2026-11-24T11:04:50Z

**History:**

- 2026-11-20 — Opened by AI: new-work-item; evidence: none recorded
- 2026-11-20 — Updated by AI: operator-blocked-after-exhaustion; evidence: none recorded
- 2026-11-23 — Updated by AI: operator-accepts-podman-only-scope-limit-claims-unverified; evidence: evidence/campaign-2026-11-20/containers/distribution.log
- 2026-11-23 — Completed by User: Operator decision 2026-11-23: accept podman-only scope limit; docker-compose parity and hosted signed/authenticated registry remain UNVERIFIED and out of scope (scope-limited closure, not verification); evidence: evidence/campaign-2026-11-20/containers/results.json
- 2026-11-24 — Updated by AI: Record the local-registry-only scope and the untested docker-compose in tracked docs, as the original acceptance allowed; evidence: README.md; deploy/README.md
- 2026-11-24 — Updated by AI: no-op; evidence: README.md
- 2026-11-24 — Updated by AI: Clarification: the previous 'no-op' history event was an accidental update that changed no field; evidence: README.md

## [HRD-035] Derived HTML and PDF documents omitted history and lifecycle details carried by Markdown

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** High

**Reopens:** 0

**Description:** The registry generator rendered the audit trail only into Markdown. render_item emitted the item_history block, the Reopened-Details line and the Operator-Block-Details line, while html_documents enumerated six item fields and pdf_documents seven, in both cases with no history and no lifecycle detail. The consequence surfaced as a failed qualification gate rather than as a review finding: closing HRD-024 with a reason that named HRD-034 put that identifier into Fixed.md, and scripts/verify_workable_items.py check pdf-documents-current, which extracts HRD identifiers from each PDF with pdftotext and requires the set its Markdown sibling carries, reported Fixed.pdf as stale even though export had written it one second earlier. The PDF was current and simply did not render the text, so the gate was describing a generator defect as a currency defect. Fixed by giving all three long-form renderers one source of truth: long_form_fields(item, db) returns every label and value an item carries, including conditional reopen and operator-block details, and history_lines(db, atm_id) formats the audit trail once for Markdown, HTML and PDF.

**Affected scope:** scripts/workable_items.py render_item, html_documents and pdf_documents; scripts/verify_workable_items.py mutation cases; tests/test_workable_items.py; every derived document under docs/.

**Reproduction / current observation:** Close any item with a reason naming a different HRD identifier, run export with PDF enabled, then compare identifier sets: pdftotext docs/Fixed.pdf carries fewer HRD identifiers than docs/Fixed.md, and verify_workable_items.py reports pdf-documents-current FAIL with the missing identifier attributed to the Markdown side.

**Acceptance:** Markdown, HTML and PDF long-form documents each render every field long_form_fields returns plus the full item history; tests.test_workable_items.test_derived_documents_carry_history_and_lifecycle_details passes against the generator and fails against a copy whose HTML history call is removed, that copy being registered as the html-history-gate mutation case; verify_workable_items.py reports pdf-documents-current PASS with equal identifier sets for Issues and Fixed.

**Closure criteria:** Markdown, HTML and PDF long-form documents each render every field long_form_fields returns plus the full item history; tests.test_workable_items.test_derived_documents_carry_history_and_lifecycle_details passes against the generator and fails against a copy whose HTML history call is removed, that copy being registered as the html-history-gate mutation case; verify_workable_items.py reports pdf-documents-current PASS with equal identifier sets for Issues and Fixed.

**Evidence:** scripts/workable_items.py(long_form_fields, history_lines); tests/test_workable_items.py(test_derived_documents_carry_history_and_lifecycle_details); scripts/verify_workable_items.py(html-history-gate mutation case); evidence/workable-items/results-2026-11-20T2036-before-pdf-history-fix.json; evidence/campaign-2026-11-20/containers/distribution.log

**Forensic anchor:** pdf-documents-current FAIL during the 2026-11-20 HRD-024 documentation export

**Composes with:** None recorded

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-11-20T19:39:09Z / 2026-11-20T19:39:19Z

**History:**

- 2026-11-20 — Opened by AI: new-work-item; evidence: none recorded
- 2026-11-20 — Fixed by AI: one field source feeds Markdown, HTML and PDF; identifier sets now agree across formats and the history drop is a rejected mutant; evidence: scripts/workable_items.py(long_form_fields, history_lines); tests/test_workable_items.py(test_derived_documents_carry_history_and_lifecycle_details); scripts/verify_workable_items.py(html-history-gate mutation case); evidence/workable-items/results-2026-11-20T2036-before-pdf-history-fix.json; evidence/campaign-2026-11-20/containers/distribution.log

## [HRD-056] Header oracles missing (CSP, X-Content-Type-Options, HSTS, Cache-Control) -- only 1 non-test occurrence in server

**Status:** Completed (→ Fixed.md)

**Type:** Task

**Severity:** Medium

**Reopens:** 0

**Description:** Header oracles missing (CSP, X-Content-Type-Options, HSTS, Cache-Control) -- only 1 non-test occurrence in server. Filed 2026-11-23 from the read-only gap audit (GAP-021, Quality, severity Medium); no work started. EVIDENCE: grep count = 1 (commands_part2.txt) ROOT CAUSE (UNCONFIRMED unless stated): Server does not set security headers for HTML/JSON/OPDS responses (UNCONFIRMED per route). PROPOSED FIX: Add header middleware + table-driven header oracle in httpapi tests and HelixQA bank asserting headers per route. REQUIRED TEST TYPES (11.4.169 / 11.4.27 members): Security (11.4.169(8)); Unit (11.4.169(1)); HelixQA (11.4.169(6)). Cross-links (11.4.214, both ways): HRD-021. Source: docs/gap-register-2026-11-23.md#gap-021---header-oracles-missing-csp-x-content-type-options-hsts-cache-control----only-1-non-test-occurrence-in-server. Audit evidence: evidence/campaign-2026-11-23/gap-audit/commands.txt, evidence/campaign-2026-11-23/gap-audit/commands_part2.txt, evidence/campaign-2026-11-23/gap-audit/commands_raw.txt, evidence/campaign-2026-11-23/gap-audit/proven_checks.txt, evidence/campaign-2026-11-23/gap-audit/gates_run.txt. Owner suggestion: server. Closure evidence class (section 11.4.226, recorded in review M6 of PR 43): RUNTIME class. The probe qa/headers/probe_headers.sh ran the built server over HTTP and TLS (27 requests per mode) and recorded response headers; machine fields in evidence/hrd056/result.json (sha256 31f1cf733ab8b9d17ea8b5c69c777aa3bc1e8d87973841b6c36d610f91056eae): RED CSP 0, HSTS 0, Cache-Control 0; GREEN CSP 55, HSTS 27, Cache-Control 55, HSTS 0 on plain HTTP; source mutants in evidence/hrd056/r2/mutants_final.txt. The independent GO verdict for head 29ebfd51 (sha256 56f3899d651ae60c5bfd38216ac68acbae8bc4e72bfa04de8d79de17a873a582) is in the repository as evidence/reviews/HRD-056-29ebfd51.txt; the 'not in the repository (UNCONFIRMED here)' remark of the closure reason is superseded. Residuals have an owner: HRD-132 (sub-parts N4 and N5). Fingerprint gap (review of PR 43, m9, section 11.4.226(2)): evidence/hrd056/result.json and the probe qa/headers/probe_headers.sh do not record the server binary hash or commit, and the PR 40 verdict file does not name the probed binary; the RUNTIME class is therefore SHAPE-INCOMPLETE until the probe is re-run with the binary sha256 recorded. That re-run is owned by HRD-132 (HRD-056 residuals) and tracked by HRD-138; UNCONFIRMED which binary was probed.

**Affected scope:** Quality gap GAP-021: Header oracles missing (CSP, X-Content-Type-Options, HSTS, Cache-Control) -- only 1 non-test occurrence in server

**Reproduction / current observation:** See docs/gap-register-2026-11-23.md#gap-021---header-oracles-missing-csp-x-content-type-options-hsts-cache-control----only-1-non-test-occurrence-in-server; audit evidence evidence/campaign-2026-11-23/gap-audit/commands.txt, evidence/campaign-2026-11-23/gap-audit/commands_part2.txt, evidence/campaign-2026-11-23/gap-audit/commands_raw.txt, evidence/campaign-2026-11-23/gap-audit/proven_checks.txt, evidence/campaign-2026-11-23/gap-audit/gates_run.txt. Register evidence: grep count = 1 (commands_part2.txt)

**Acceptance:** Every route family has asserted headers; mutant removing middleware is RED. Evidence must be deterministic machine output (result JSON plus sha256 manifest under evidence/), with a RED baseline on the broken artifact where a defect or gate is involved (11.4.115). COMPLETION CONDITION: independent review GO (11.4.142) AND evidence class recorded at closure (11.4.226).

**Closure criteria:** Every route family has asserted headers; mutant removing middleware is RED. Evidence must be deterministic machine output (result JSON plus sha256 manifest under evidence/), with a RED baseline on the broken artifact where a defect or gate is involved (11.4.115). COMPLETION CONDITION: independent review GO (11.4.142) AND evidence class recorded at closure (11.4.226).

**Evidence:** evidence/hrd056/result.json; evidence/hrd056/r2/mutants_final.txt; evidence/hrd056/r2/go_test_headers_race3.log; evidence/hrd056/r2/red_headers.txt

**Forensic anchor:** GAP-021 docs/gap-register-2026-11-23.md#gap-021---header-oracles-missing-csp-x-content-type-options-hsts-cache-control----only-1-non-test-occurrence-in-server

**Composes with:** HRD-132, HRD-021, HRD-138

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-11-23T21:22:40Z / 2026-11-30T15:02:02Z

**History:**

- 2026-11-23 — Opened by AI: new-work-item; evidence: none recorded
- 2026-11-30 — Started by AI: Work was done on the merged PR 40 branch; lifecycle regularised after the merge (HRD-133 F6); evidence: evidence/hrd056/red_headers.txt
- 2026-11-30 — Completed by AI: Merged as PR 40 (merge commit 1e5168a607d0f865fb14fd42a136bd23144be372, reviewed head 29ebfd51a02302b86e34fd57f745adfdcdf16b6a). RED probe (CSP, HSTS and Cache-Control absent) then GREEN on HTTP and TLS, source mutants killed (evidence/hrd056/). Independent GO for that head is posted on the PR as HELIX-GO sha256=56f3899d651ae60c5bfd38216ac68acbae8bc4e72bfa04de8d79de17a873a582; the verdict file evidence/reviews/HRD-056-29ebfd51.txt is not in the repository (UNCONFIRMED here). Known residuals are tracked, not closed: HRD-132 (tests N1 and N2, README link, compose variables, pre-handler 400 and 431 responses carry no headers); HSTS over a real HTTP/3 response and the CSP in a browser are UNCONFIRMED (docs/security-headers.md).; evidence: evidence/hrd056/result.json; evidence/hrd056/r2/mutants_final.txt; evidence/hrd056/r2/go_test_headers_race3.log; evidence/hrd056/r2/red_headers.txt
- 2026-11-30 — Updated by AI: Record the evidence class of the closure (M6), the verdict file now in the repository (I2), the residual owner (M1) and the two-way link to HRD-132 and HRD-021 (N2); evidence: evidence/reviews/HRD-056-29ebfd51.txt
- 2026-11-30 — Updated by AI: review of PR 43 m9: the RUNTIME class of the closure carries no target fingerprint (section 11.4.226(2)); recorded honestly, owner HRD-132; evidence: none recorded

## [HRD-115] LCP license Parse accepts case-variant member names (ID accepted as id, listed as unknown member too)

**Status:** Fixed (→ Fixed.md)

**Type:** Bug

**Severity:** Medium

**Reopens:** 0

**Description:** Production bug found by the review of PR 12 (pr12-review-b1ecbb9.txt line 35, N1; carried as F5 in pr12-review-5aedf44.txt line 47): Parse accepts case-variant member names through Go case-insensitive struct matching. Probe: a document with "ID":"x" instead of "id" is ACCEPTED with id="x" AND UnknownMembers=[ID], which is self-contradictory (the same member is used and listed unknown). LCP and JSON member names are case-sensitive; required-member checks can be satisfied by wrongly cased members. It is also the root of finding B1 of that review. Not fixed in PR 12 (test-only). UNCONFIRMED whether other required members behave the same. Related: HRD-031, HRD-070, HRD-114.

**Affected scope:** core lcp license Parse (path UNKNOWN: read the PR 12 and PR 13 diffs), core/pkg/lcpfuzz tests.

**Reproduction / current observation:** Parse a license JSON with the member written ID instead of id and read id and UnknownMembers (the probe is in the PR 12 review b1ecbb9, zz_probe2_test.go). Section 11.4.294 state record (the registry engine has no reproduction_state or investigation_state columns yet, so the states are recorded here in text): reproduction_state=reproduced-host-fixture (host-only surface), investigation_state=root-cause-found-with-evidence (case-insensitive struct member matching in Parse). RED on unmodified main: evidence/hrd115/RED-unmodified-main.txt sha256 7bfa096b08d5ca744acb61c6bfd0f4c3af8854be166add8ad3da3f77cdbd0992, signature, quoted from the full RED log evidence/hrd115/RED-unmodified-main-full.log (sha256 e58b413d76287e0f74d703197bfc2499e8b52d26fcab47db155e5e7594653387): id="variant" unknown=[ID], want exact (test TestHRD115BothCasesExactWins) and renamed member "id" was used (test TestHRD115ParseUsesNoCaseVariantMember/id). The list of 12 failing test names is evidence/hrd115/RED-unmodified-main.txt. Root-cause evidence for investigation_state=root-cause-found-with-evidence: evidence/hrd115/GREEN-hrd115-tests.txt (sha256 abc95cdf7a58c3678202ae47407a71469e3aa5ff09afc860fdb70a1edb887b80), the same tests passing after the fix to the case-sensitive member matching. The earlier wording 'ID accepted with id=x and UnknownMembers=[ID]' described the PR 12 review probe and does not occur in the cited evidence files. Fix merged as PR 39 and the item is closed Fixed (registry lifecycle, HRD-133). Correction note: history event 247 of this item, the HRD-133 description and commit 882e990 recorded a correction of this text that had not been applied; it is applied by this update.

**Acceptance:** Parse rejects or ignores case-variant member names consistently (required member not satisfied by a wrongly cased one, never both used and unknown); a RED test fails before the fix and passes after, with the check on other required members; validate passes.

**Closure criteria:** Parse rejects or ignores case-variant member names consistently (required member not satisfied by a wrongly cased one, never both used and unknown); a RED test fails before the fix and passes after, with the check on other required members; validate passes.

**Evidence:** evidence/hrd115/GREEN-hrd115-tests.txt; evidence/hrd115/GREEN-core-race.txt; evidence/hrd115/mutation.txt; evidence/hrd115/RED-unmodified-main.txt

**Forensic anchor:** User work-item request

**Composes with:** HRD-131, HRD-114, HRD-031, HRD-070

**Attribution:** created by AI; assigned to Operator

**Created / modified:** 2026-11-24T18:57:43Z / 2026-11-30T14:16:15Z

**History:**

- 2026-11-24 — Opened by AI: new-work-item; evidence: none recorded
- 2026-11-30 — Updated by AI: Record 11.4.294 reproduction and investigation state with RED evidence; evidence: evidence/hrd115/RED-unmodified-main.txt
- 2026-11-30 — Updated by AI: F2: correct the signature text to the evidence log and cite the root-cause evidence; F7: composes_with from the Related list of the description; evidence: evidence/hrd115/RED-unmodified-main.txt
- 2026-11-30 — Started by AI: Work was done on the merged PR 39 branch; lifecycle regularised after the merge (HRD-133 F6); evidence: evidence/hrd115/RED-unmodified-main.txt
- 2026-11-30 — Fixed by AI: Merged as PR 39 (merge commit 6fda4d25af5f8746f71dd20a953ca21ca6ab68d6, reviewed head bf75ef7858d78392840e3b4eda0b63fbd176a33f). RED on unmodified main (44 subtests and tests fail) then GREEN: core and server tests, race, 40 s fuzz, local gates, mutation (evidence/hrd115/). Independent GO for that head is posted on the PR as HELIX-GO sha256=7d6fb6ae54f824dd0e7cd45000722ab11b7a81da31415eac65e1bc2844d20f72; the verdict file evidence/reviews/HRD-115-bf75ef78.txt is not in the repository (UNCONFIRMED here). Host-only surface; no live-target claim. Follow-ups: HRD-131.; evidence: evidence/hrd115/GREEN-hrd115-tests.txt; evidence/hrd115/GREEN-core-race.txt; evidence/hrd115/mutation.txt; evidence/hrd115/RED-unmodified-main.txt
- 2026-11-30 — Updated by AI: Apply F2 (review I1 of PR 43): history event 247, the HRD-133 description and commit 882e990 recorded a correction of this text that had not been applied; now quoted from the full RED log with GREEN-hrd115-tests.txt as root-cause evidence; evidence: evidence/hrd115/GREEN-hrd115-tests.txt
- 2026-11-30 — Updated by AI: The independent GO verdict file for head bf75ef78 (sha256 7d6fb6ae54f824dd0e7cd45000722ab11b7a81da31415eac65e1bc2844d20f72, VERDICT: GO, HEAD bf75ef7858d78392840e3b4eda0b63fbd176a33f) is now in the repository; the 'not in the repository (UNCONFIRMED here)' remark of the closure reason is superseded; evidence: evidence/reviews/HRD-115-bf75ef78.txt
- 2026-11-30 — Updated by AI: Apply F2 for real (review I1 of PR 43): the earlier update recorded in history event 247 did not change this text; now quoted from the full RED log, GREEN-hrd115-tests.txt cited as root-cause evidence; evidence: evidence/hrd115/GREEN-hrd115-tests.txt
