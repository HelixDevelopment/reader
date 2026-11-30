# RESOLVED upstream: constitution hub `helix-deps.yaml` refs drifted from the hub's own gitlinks (4 DRIFT)

**Status: RESOLVED.** Observed at `HelixDevelopment/constitution` @ `6d93ccd1` (helixconstitution-v73.4-3) on 2026-11-23, drafted from helix_reader and never filed. Fixed upstream by constitution commit `c12493a4` (2026-11-24) and later commits; `main` of this repository pins the constitution at `7ac2926fa727`. This note is closure evidence for HRD-052 (GAP-017) and is kept as the record of the finding. The submodule was never edited from here.

## Observation at 6d93ccd1 (2026-11-23)
`scripts/gates/cm_helix_deps_ref_matches_gitlink.sh` run with its default root (the constitution tree itself) FAILED with 4 DRIFT of 27 deps:

| dep | manifest ref | hub gitlink |
|---|---|---|
| llmctl | 3877467 | 391d8177650b |
| containers | 1d8274c | 5ea870a58370 |
| claude_toolkit | 25c4803 | 718cd256ea19 |
| llama.cpp (nested in llmctl) | 1537a0a | 2bc46baa9207 |

Cause: the hub's gitlinks moved after the manifest was last refreshed (commit 84084a20 restored the containers pin; `helix-deps.yaml` last changed in 541f43ef).

## Independent re-measurement (reviewer, 2026-11-30; evidence in the round-1 review of PR branch HRD-019)
- At 6d93ccd1: gate rc=1, DRIFT on llmctl, containers and claude_toolkit reproduced. The llama.cpp drift is UNCONFIRMED first-hand (nested llmctl not checked out, so BLIND there); it is corroborated only by the later yaml comment "corrected 2026-11-24; was 1537a0a".
- At 7ac2926 (this repository's pin): llmctl, containers and claude_toolkit all MATCH; the llama.cpp ref is 2bc46baa (fixed); the remaining rc=2 comes only from BLIND nested colibri/llama.cpp checkouts, not from drift.
- Consumer side: this repository's root manifest and gitlink pin containers at d71b620 and the same gate with `--root` on this repository reported PASS 10/10 in that review. The earlier draft's "9/9, containers 22b4970" figures are superseded. I did not re-run that consumer check first-hand; the 10/10 figure is the reviewer's, UNCONFIRMED by this author.

## Reproducer (historical)
```
git -C submodules/constitution checkout 6d93ccd1
bash submodules/constitution/scripts/gates/cm_helix_deps_ref_matches_gitlink.sh   # exit 1 at that commit
```

## Open point
The proposal to run this gate from the hub's gitlink-moving commits was not verified as adopted upstream: UNCONFIRMED.
