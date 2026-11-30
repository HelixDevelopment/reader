# HRD-027: AI-memory HNSW search width (2026-11-30)

Question: does the real helix-server honour an operator-configured HNSW search width
(`HELIX_AI_MEMORY_EF_SEARCH`)? Before this change no setting existed and every search
ran at pgvector's default of 40.

Topology: rootless podman container `hrdiso-hrd027-pg`, image `docker.io/pgvector/pgvector:pg17`
(PostgreSQL 17.12, pgvector 0.8.7), `--network none`. The server and the probe are
built on the host and run inside the container; all HTTP and SQL traffic stays on the
container's loopback. Nothing touched the host desktop.

Files:

- `run_width_probe.sh` builds the real `helix-server` and the probe
  (`server/internal/aimemory/widthprobe/probe.go`), recreates the database, starts the
  server with `HELIX_AI_MEMORY_EF_SEARCH=<width>`, seeds 50,000 x 384 vectors through
  `PUT /v1/ai/memories`, searches through `POST /v1/ai/memories/search`, and compares the
  HTTP recall@10 with two in-database controls (index search at width 40 and at the
  configured width; ground truth is an exhaustive scan). Exit 0 WIDTH_APPLIED,
  1 WIDTH_IGNORED, 3 INCONCLUSIVE (the controls do not separate), 2 harness error.
- `red-1`, `red-2`: server from `github/main` 1380cb7 (before), WIDTH_IGNORED both times.
- `green-1`, `green-2`: server with this change, WIDTH_APPLIED both times.
- `*.meta.txt`: git head, binary sha256, source sha256, container identity, probe exit.
- `unit-red.log`: the new unit tests before the implementation (build failure: the
  option and the config field did not exist).
- `host-unit-green.log`, `host-gofmt-vet.log`: host unit tests and vet after.
- `live-test-run1.log`, `live-test-run2.log`: the aimemory package test binary run inside
  the container against a real database, including `TestLiveSearchWidthApplied`
  (3,000 x 384, sequential scan and sort disabled on the store's sessions so the HNSW
  index is used; default-width recall 0.65 to 0.67, width 400 0.997 to 0.998; the
  reused session reports width 40 after a search).
- `mutate.sh`, `mutation.log`: six paired mutants, all KILLED (config ignores the
  variable, config upper bound widened, store validation removed, `set_config` dropped,
  width leaked to the session, server wiring dropped). `mutant-M5-*` is the e2e run
  that killed the wiring mutant.

Not measured here: search latency at width 400, and recall on real embeddings (these
vectors are uniform on the sphere, the adversarial case for HNSW).
