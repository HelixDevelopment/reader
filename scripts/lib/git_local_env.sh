#!/usr/bin/env bash
# git_local_env.sh - HRD-125 (review round 3, I-1): clear every repository-local git environment variable.
# Source it, then call git_local_env_clear before any git command that must act on the repository found from
# the working directory or from `git -C <dir>`, not on the repository of an enclosing git process.
# Why: git exports repository-local variables to hooks. For `git commit -a` and `git commit <paths>` it exports
# an ABSOLUTE GIT_INDEX_FILE (the outer index lock); a hook script that runs `git add` in a temporary repository
# would otherwise read and WRITE the outer index (measured: 3525 entries replaced by 10).
# The list is git's own (`git rev-parse --local-env-vars`, the variables git clears when it enters a submodule),
# plus a fixed list for a host where that call is unavailable. Nothing is printed.
# Usage: . scripts/lib/git_local_env.sh && git_local_env_clear
git_local_env_clear() {
  local v
  for v in $(git rev-parse --local-env-vars 2>/dev/null) \
    GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_PREFIX GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES \
    GIT_COMMON_DIR GIT_IMPLICIT_WORK_TREE GIT_GRAFT_FILE GIT_NO_REPLACE_OBJECTS GIT_REPLACE_REF_BASE \
    GIT_SHALLOW_FILE GIT_CONFIG GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT GIT_INTERNAL_SUPER_PREFIX \
    GIT_NAMESPACE GIT_CEILING_DIRECTORIES GIT_DISCOVERY_ACROSS_FILESYSTEM; do
    case "$v" in GIT_*) unset "$v" ;; esac
  done
  # numbered GIT_CONFIG_KEY_<n>/GIT_CONFIG_VALUE_<n> pairs (git -c via environment)
  for v in $(compgen -e | grep -E '^GIT_CONFIG_(KEY|VALUE)_[0-9]+$'); do unset "$v"; done
}
