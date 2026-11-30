# HRD-019 re-pin / recovery status (2026-11-23)

Scope: the 14 "unavailable" local checkouts and 4 checkout/analysis revision mismatches recorded by
`research/analysis_summary.json` (schema 2, generated 2026-10-28; `analysis_present=111`,
`current_checkout_present=97`, `current_checkout_matches_analysis=93`). Raw evidence:
`evidence/campaign-2026-11-23/research/` (`repin_ledger.tsv`, `pin_fetch_probe.txt`, `mismatch_ancestry.txt`).
NOTE: under that directory `main` tracks `pin_fetch_probe.txt`, `bundles/NOTE.txt` and `bundles/SHA256SUMS`; `repin_ledger.tsv` and `mismatch_ancestry.txt` are not yet committed. Verifiable from tracked files: the 19 pin sha prefixes (in `research/`) and the 18/18 PIN_FETCHABLE + tree match (in `pin_fetch_probe.txt`). UNCONFIRMED from this tree until the two ledgers land: per-pin commit-object sha256, the Wayback figures (5 of 18 without snapshot) and the mismatch dates/ancestry.

## What "unavailable" and "mismatch" actually mean

`scripts/summarize_research.py` looks for clones under `$HELIX_CLONES_ROOT` (default `.helix-verify/git-repos/<kind>/<slug>`).
That directory does not exist on this host, so 14 slugs report `current_checkout_status=unavailable`. The static analyses and
file ledgers for all 111 targets exist; the missing item is a LOCAL CHECKOUT, not upstream reachability. A "mismatch" is a
local checkout whose HEAD differs from the revision the analysis was pinned to.

## Recovery result: all 18 pinned revisions are recoverable from upstream

Method (read-only): for each slug, `git init` in a scratch dir, `git fetch --depth 1 --filter=blob:none <url> <pinned-sha>`,
then compare `git rev-parse <sha>^{tree}` with the `tree` recorded in the analysis. Result: 18/18 PIN_FETCHABLE, 18/18 tree match.
`sha256` of each pin's raw commit object is in `repin_ledger.tsv`. Wayback snapshot URLs (availability API) are recorded there
too; 5 of 18 have no snapshot (aniyomi, open-reading, paperpaw, rayniyomi, sigmaos-xreader) - not needed, upstream is live.

The 14 unavailable-checkout slugs (pin sha prefix): smoores-dev-storyteller 281597bcdda9, acbr 1dec0803273f, aniyomi 97414446b8a9,
calibre 6be72572e5b8, crossmux 6b5566c84466, crosspoint-reader 9ac185c8c50d, epub-inkplate 7360a3fa966d, librera-reader 35b032bc12ae,
mangayomi 0c09db48d057, mihon e588e04359fe, omnibus 6055d6ee3486, opencomic 67e8564deb02, paperpaw 388e5ac030b1, rayniyomi 2cef1d9c8780.
Remaining action for these 14: materialize a full checkout detached at the pin (`git clone --filter=blob:none`, `git checkout <sha>`) under
`$HELIX_CLONES_ROOT/client/<slug>` (storyteller: `backend/`), then re-run `scripts/summarize_research.py` (out of scope for this pass:
scripts/ and `research/` are not editable here, and full clones were not made to respect disk/time budget).

## The 4 mismatches (evidence in `mismatch_ancestry.txt`)

| slug | analysis pin | local checkout HEAD | relation | resolution |
|---|---|---|---|---|
| bookorbit | 99aa7dce7059 (2026-10-21) | f2a7a1118818 (2026-10-28) | pin is ancestor of checkout; both on default branch | `client/bookorbit` analysis is pinned at 99aa, `backend/bookorbit-bookorbit` analysis at f2a7. Same upstream, two pins. Either re-run client analysis at f2a7 or check out 99aa. Not a pin error. |
| koodo-reader | fe1abf4b8960 (2026-10-27) | 4eadb2ec9fe9 (2026-11-20) | NOT an ancestor of default branch and not an ancestor of checkout; no branch contains it | Pin commit is orphaned from upstream history (confirms HRD-019 text) but still fetchable by SHA from GitHub today (tree c34ae645... matches). Risk: GitHub may GC it. Mitigation: keep a local `git bundle` of the pin; sha256 of the commit object is in the ledger. Do not rely on branch reachability. |
| open-reading | b379b9693cbc (2026-10-27) | ebeb3e064db2 (2026-10-28) | pin is ancestor of checkout, on `main` | Checkout advanced one day; re-checkout at pin or re-analyse. |
| sigmaos-xreader | fa76a9e2a24b (2026-10-26, "Initial commit") | 0ac6d03806fa (2026-10-28) | pin is ancestor of checkout, on `main` | Same; note upstream later removed docs to wiki. |

All four pins were fetched by SHA and their trees equal the analysis trees, so the existing analyses/ledgers remain valid for the
pinned revisions. No pin was changed.

## Still outstanding (cannot be closed by this pass)

- Materializing the 14 + 4 checkouts at their pins and regenerating `analysis_summary.json` (needs scripts/ run; not done here).
- HRD-020 manual architecture/code/license/innovation review: pending for all 111 (`manual_review_status=pending`, `support_claims_allowed=false`);
  this is human/judgement work and is NOT performed. BookOrbit decision remains BLOCKED-BY-LICENSE (AGPL-3.0-only with section 7 terms).
- Porting decisions (`research/porting_ledger.md`) depend on the manual review.
- Prior wording "14 unique URLs remain unpinned / not unreachable" is consistent with this finding: all reachable.
