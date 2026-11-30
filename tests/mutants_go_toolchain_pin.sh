#!/usr/bin/env bash
# mutants_go_toolchain_pin.sh - HRD-125 paired mutants (§1.1): every mutant below is a sed on one file of the
# Go toolchain pin tooling, applied to a scratch copy of this repository; the named suite run on that copy MUST
# fail (KILLED). Includes the round-3 reviewer survivors X04, X05, X06, X11, X12 and W1 (re-expressed for the
# rewritten check where the original sed no longer applies; W1, W2, W3 verbatim), the I-1 environment mutants
# (S1-S3) and one mutant per round-3 tree-probe fix.
# Usage: tests/mutants_go_toolchain_pin.sh [id ...]      (no id: all mutants; slow ones take minutes each)
# Output: one TSV row per mutant: id file suite result rc failing-cases description. A mutant whose sed does
# not change the file is NOT-APPLIED (counted as a failure of this runner).
# Exit codes: 0 every selected mutant applied and KILLED | 1 otherwise | 3 cannot run (no constitution).
set -u
here="$(cd "$(dirname "$0")/.." && pwd)"
. "$here/scripts/lib/git_local_env.sh" || { echo "cannot load scripts/lib/git_local_env.sh"; exit 3; }
git_local_env_clear
[ -d "$here/submodules/constitution/scripts/gates" ] || { echo "INCONCLUSIVE constitution submodule not initialised"; exit 3; }
base="$(mktemp -d -t pinmut_XXXXXX)"; : "${base:?}"; trap 'chmod -R u+w "${base:?}" 2>/dev/null; rm -rf "${base:?}"' EXIT
sel=" $* "; bad=0
printf 'id\tfile\tsuite\tresult\trc\tfailing\tdescription\n'
CHK=scripts/check_go_toolchain_pin.sh; PT=tests/test_go_toolchain_pin.sh; RG=scripts/gates/run_local_gates.sh
ST=scripts/gates/test_run_local_gates.sh; IH=scripts/gates/install_hooks.sh; CX=tests/test_go_toolchain_pin_contexts.sh
copy() { # copy <dir>: this repository's tracked + untracked-not-ignored files (the tree under test), constitution linked
  local d="$1"; mkdir -p "$d"
  ( cd "$here" && git ls-files -z -co --exclude-standard | grep -zv '^submodules/' | xargs -0 cp --parents -t "$d" ) 2>/dev/null
  mkdir -p "$d/submodules"; ln -s "$here/submodules/constitution" "$d/submodules/constitution"
}
mut() { # mut <id> <file> <suite: pin|selftest|ctx:<cases>> <description> <sed -E expression>
  local id="$1" f="$2" suite="$3" desc="$4" expr="$5" d="$base/$1" out rc res
  [ "$sel" = "  " ] || case "$sel" in *" $id "*) ;; *) return ;; esac
  copy "$d"; cp "$d/$f" "$base/$id.orig"; sed -i -E "$expr" "$d/$f"
  if cmp -s "$base/$id.orig" "$d/$f"; then printf '%s\t%s\t%s\tNOT-APPLIED\t-\t-\t%s\n' "$id" "$f" "$suite" "$desc"; bad=$((bad+1)); return; fi
  case "$suite" in
    pin) out="$(bash "$d/$PT" 2>&1)"; rc=$? ;;
    selftest) out="$(bash "$d/$ST" 2>&1)"; rc=$? ;;
    ctx:*) out="$(PIN_CTX_CASES="${suite#ctx:}" bash "$d/$CX" 2>&1)"; rc=$? ;;
  esac
  if [ "$rc" != 0 ] && [ "$rc" != 3 ]; then res=KILLED; else res=SURVIVED; bad=$((bad+1)); fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$id" "$f" "$suite" "$res" "$rc" "$(printf '%s\n' "$out" | grep '^FAIL' | cut -c1-48 | tr '\n' ';' | cut -c1-200)" "$desc"
  rm -rf "${d:?}"
}
# --- reviewer survivors of round 3 (re-expressed on the rewritten check)
mut X04 $CHK pin "existence filter removed (deleted tracked file still read)" 's/\[ -f "\$root\/\$f" \] && printf/printf/'
mut X05 $CHK pin "prune of submodules/evidence/node_modules/vendor removed" 's/^    case "\/\$f" in \*\/submodules.*$/    :/'
mut X06 $CHK pin "name class narrowed to exact Dockerfile|Containerfile" 's/go\.mod\|Dockerfile\*\|Containerfile\*\|\*\.dockerfile\) ;;/go.mod|Dockerfile|Containerfile) ;;/'
mut X11 $CHK pin "--runtime checks only the first go.mod" 's/^  for f in "\$\{gomods\[@\]\}"; do$/  for f in "${gomods[0]}"; do/'
mut X12 $CHK pin "no-go.mod (blind discovery) guard removed" 's/^\[ "\$\{#gomods\[@\]\}" -gt 0 \] \|\| .*$/:/'
mut W1 $RG selftest "gate 9 runs the pin CHECK over \$repo instead of the self-test (reviewer verbatim)" 's#^gate go_toolchain_pin_selftest                  bash "\$repo/tests/test_go_toolchain_pin.sh"#gate go_toolchain_pin_selftest                  bash "$repo/scripts/check_go_toolchain_pin.sh" "$repo"#'
mut W2 $RG selftest "gate 9 replaced by true (reviewer verbatim)" 's#^gate go_toolchain_pin_selftest                  bash "\$repo/tests/test_go_toolchain_pin.sh"#gate go_toolchain_pin_selftest                  true#'
mut W3 $RG selftest "gate 8 in --list mode (reviewer verbatim)" 's#^gate go_toolchain_pin_check                     bash "\$repo/scripts/check_go_toolchain_pin.sh" "\$root"#gate go_toolchain_pin_check                     bash "$repo/scripts/check_go_toolchain_pin.sh" --list "$root"#'
# --- I-1: inherited repository-local git variables
mut S1 $PT ctx:X01 "pin self-test does not clear inherited git variables" 's/^git_local_env_clear$/:/'
mut S2 $CHK pin "check does not clear inherited git variables" 's/^git_local_env_clear$/:/'
mut S3 $ST ctx:X03 "gate self-test does not clear inherited git variables" 's/^git_local_env_clear$/:/'
mut S4 $PT ctx:H01 "pin self-test does not clear inherited git variables (real hook, commit -a)" 's/^git_local_env_clear$/:/'
mut S5 scripts/lib/git_local_env.sh pin "library clears nothing" 's/^    case "\$v" in GIT_\*\) unset "\$v" ;; esac$/    :/'
mut H1 $IH ctx:H11 "hook does not pass the committed work tree as --root" 's/ --root \\"\\\$\(git rev-parse --show-toplevel\)\\"//'
mut H2 $IH selftest "hook does not pass the committed work tree as --root (self-test)" 's/ --root \\"\\\$\(git rev-parse --show-toplevel\)\\"//'
# --- one mutant per round-3 tree-probe fix
mut T01 $CHK pin "comment lines joined into continuations again" 's/^      if \(l ~ \/\^\[ \\t\]\*#\/\) next$/      if (0) next/'
mut T02 $CHK pin "image name cut at the FIRST colon (registry port; the round-3 defect)" 's/if \(ch == "\/"\) lc=0; else if \(ch == ":"\) lc=p/if (ch == ":" \&\& !lc) lc=p/'
mut T03 $CHK pin "ARG defaults not substituted" 's/if \(nm in arg\) o=o arg\[nm\]; else o=o tok/o=o tok/'
mut T04 $CHK pin "go.mod list word-split (space in path)" 's/^for f in "\$\{gomods\[@\]\}"; do$/for f in ${gomods[@]}; do/'
mut T10 $CHK pin "untracked nested repository not walked" 's/\[ -e "\$d\/\$e\.git" \] && git_list "\$d\/\$e" "\$p\$e" ;;/: ;;/'
mut T11 $CHK pin "host-local excludes applied again (--exclude-standard)" 's/--exclude-per-directory=\.gitignore\)/--exclude-standard)/'
mut T12 $CHK pin "lower-case 'go X.Y' prose read as a version" 's/\|G\[Oo\] \$VRE\|/|[Gg][Oo] $VRE|/'
mut T13 $CHK pin "git paths read without -z (quotePath)" 's/done < <\(git -C "\$d" ls-files -z -co --exclude-per-directory=\.gitignore\)/done < <(git -C "$d" ls-files -co --exclude-per-directory=.gitignore | tr "\\n" "\\000")/'
mut T14 $CHK pin "failing declarations not counted" 's/^bad\(\) \{ echo "FAIL \$1: \$2"; rc=1; n=\$\(\(n\+1\)\); \}$/bad() { echo "FAIL $1: $2"; rc=1; }/'
mut N50 $CHK pin "no-git guard removed" 's/^  command -v git >\/dev\/null 2>&1 \|\| .*$/  :/'
mut N52 $CHK pin "git branch never taken (always find)" 's/^if \[ -e "\$root\/\.git" \]; then$/if false; then/'
echo "# mutants not killed or not applied: $bad"
[ $bad = 0 ]
