# SPDX-License-Identifier: Apache-2.0
"""Shared mutation-matrix harness: mutants are applied ONLY to a throw-away copy of the listed repo paths; the working tree is
never written. usage: run(paths, mutants, test_argv, test_cwd_rel=".", env=None, timeout=300, prepare=None, links=())
-> exit code (0 = every mutant killed and the baseline GREEN). paths are copied (no __pycache__/node_modules/*.png), links are
symlinked read-only, mutants = (file_rel, label, old, new) where old must occur exactly once."""
import os, shutil, subprocess, sys, tempfile

ROOT = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))


def sandbox(paths, links=()):
    tmp = tempfile.mkdtemp(prefix="mut-")
    for rel in links:  # read-only dependencies that are too big to copy: symlinked, never mutated
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
        os.symlink(os.path.join(ROOT, rel), os.path.join(tmp, rel))
    for rel in paths:
        src, dst = os.path.join(ROOT, rel), os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if os.path.isdir(src):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "node_modules", "*.png"))
        else:
            shutil.copy2(src, dst)
    return tmp


def run(paths, mutants, test_argv, test_cwd_rel=".", env=None, timeout=300, prepare=None, links=()):
    tmp = sandbox(paths, links)
    if prepare:
        prepare(tmp)
    cwd = os.path.join(tmp, test_cwd_rel)
    e = dict(os.environ, **(env(tmp) if callable(env) else (env or {})))

    def test():
        try:
            return subprocess.run(test_argv, cwd=cwd, capture_output=True, text=True, env=e, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return 124  # a hang kills the mutant
    bad = 0
    try:
        base = test()
        print("baseline on the copy:", "GREEN" if base == 0 else f"RED (rc={base})")
        if base:
            return 1
        for f, name, a, b in mutants:
            path = os.path.join(tmp, f)
            orig = open(path).read()
            if orig.count(a) != 1:
                print(f"{name}: PATTERN-NOT-UNIQUE ({orig.count(a)})"); bad += 1; continue
            open(path, "w").write(orig.replace(a, b))
            try:
                rc = test()
            finally:
                open(path, "w").write(orig)
            print(f"{name}: {'KILLED' if rc else 'SURVIVED'}"); bad += 0 if rc else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"mutation: {len(mutants)} mutants, {bad} survived/invalid; working tree untouched")
    return 1 if bad else 0
