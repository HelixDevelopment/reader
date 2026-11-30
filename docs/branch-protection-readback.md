# Branch protection read-back: `main` of HelixDevelopment/reader (HRD-083, §11.4.297(G))

Read-only `gh api` calls (no write, no platform setting changed), made with `env -u GITHUB_TOKEN -u GH_TOKEN`
(the stored `gh` login). Raw responses and the time are in `evidence/HRD-083-protection-readback/` (sealed, SHA256SUMS; `protection_exit.txt` is the gh exit status).
Re-run the calls to refresh; a later platform change makes this document stale.

| Claim | State | Basis |
|---|---|---|
| `main` is protected | ENFORCED | `branches/main` -> `protected: true`; `branches/main/protection` answered HTTP 200 |
| Force-push to `main` blocked | ENFORCED (platform setting read) | `allow_force_pushes.enabled=false` |
| Deletion of `main` blocked | ENFORCED (platform setting read) | `allow_deletions.enabled=false` |
| Squash and rebase merge disabled | ENFORCED (platform setting read) | repo `allow_squash_merge=false`, `allow_rebase_merge=false`, `allow_merge_commit=true` |
| A pull request is required to change `main` | PROVISIONAL | `required_pull_request_reviews` exists with `required_approving_review_count=0`, but `enforce_admins.enabled=false` and the logged-in account has `admin: true`, so an admin direct push is not blocked by the setting. No push was attempted (read-only task), so actual refusal is UNCONFIRMED |
| Required approvals / status checks / signatures / linear history / conversation resolution | NOT CONFIGURED | all `false`, `required_status_checks.contexts=[]` |
| Repository rulesets | NONE | `rulesets` -> `[]` |
| Local direct-push guard (`direct_push_guard=expected` in `config/delivery.conf`) | UNCONFIRMED / not installed | `core.hooksPath` unset; primary checkout `.git/hooks` holds only `post-merge`; no pre-push hook in the repository. The guard is therefore not active on any clone |

"Setting read" means the platform reports the setting; it is not a refusal observed by an attempted forbidden push.
Mirror `m3w` (git.m3w.org) protection was not read: UNCONFIRMED.
