#!/usr/bin/env python3
"""Anti-bluff qualification for the real SQLite workable-items registry."""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "workable-items"
SPEC = importlib.util.spec_from_file_location("wi", ROOT / "scripts" / "workable_items.py")
wi = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wi)
RESULTS = []


def record(name, status, detail, **extra):
    row = {"name": name, "status": status, "detail": detail, **extra}
    RESULTS.append(row)
    print(json.dumps(row, sort_keys=True), flush=True)


def run(name, command, cwd=ROOT):
    completed = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    record(name, "PASS" if completed.returncode == 0 else "FAIL", completed.stdout[-6000:], returncode=completed.returncode, command=command)
    return completed.returncode == 0


def live_snapshot(root: Path) -> Path:
    """Copy the authoritative registry through a READ-ONLY connection (SQLite backup API).

    Every gate below that needs the real registry's content works on this copy, so the
    verifier never opens docs/workable_items.db read-write and cannot leave the tracked
    database (or its -wal/-shm files) modified."""
    target = root / "live-snapshot.db"
    source = sqlite3.connect(f"file:{ROOT / 'docs' / 'workable_items.db'}?mode=ro", uri=True)
    copy = sqlite3.connect(target)
    source.backup(copy)
    copy.close()
    source.close()
    return target


def stress(root: Path):
    path = root / "stress.db"
    db = wi.connect(path)
    db.execute("BEGIN IMMEDIATE")
    now = "2026-10-29T00:00:00Z"
    for number in range(1, 1001):
        item = {
            "atm_id": wi.item_id(number), "type": "Task", "status": "Queued", "severity": "Low",
            "title": f"Stress registry row {number}", "description": "A complete stress fixture description with enough meaningful words and characters.",
            "affected_scope": "One thousand real SQLite registry rows.", "reproduction": "Insert one thousand rows in a real transaction.",
            "acceptance": "All rows persist with unique gapless identifiers and valid lifecycle fields.", "created_at": now, "last_modified": now,
            "current_location": "Issues", "forensic_anchor": "Stress fixture", "closure_criteria": "One thousand rows validate.", "composes_with": "[]",
            "evidence_path": "", "created_by": "AI", "assigned_to": "Operator", "reopens_count": 0,
        }
        db.execute(f"INSERT INTO items({','.join(wi.ITEM_COLUMNS)}) VALUES({','.join('?' for _ in wi.ITEM_COLUMNS)})", [item[c] for c in wi.ITEM_COLUMNS])
        db.execute("INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?,?)", (item["atm_id"], "Opened", "AI", "2026-10-29", "stress-fixture", ""))
    wi.update_meta(db, "stress")
    db.execute("COMMIT")
    count = db.execute("SELECT count(*) FROM items").fetchone()[0]
    problems = wi.validate(db)
    check = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    record("stress-1000-real-sqlite-rows", "PASS" if count == 1000 and not problems and check == "ok" else "FAIL", f"rows={count} integrity={check} validation_errors={problems}")


def kill_and_recovery(root: Path):
    path = root / "kill.db"
    db = wi.connect(path)
    db.close()
    child_code = '''
import importlib.util,os,sys,time
spec=importlib.util.spec_from_file_location("wi",sys.argv[1]);wi=importlib.util.module_from_spec(spec);spec.loader.exec_module(wi)
db=wi.connect(wi.Path(sys.argv[2]))
db.execute("CREATE TABLE committed_marker(id INTEGER PRIMARY KEY,value TEXT)")
db.execute("INSERT INTO committed_marker VALUES(1,'committed')")
db.execute("BEGIN IMMEDIATE")
for n in range(2,10000): db.execute("INSERT INTO committed_marker VALUES(?,?)",(n,"uncommitted"))
print("READY",flush=True)
time.sleep(60)
'''
    child = subprocess.Popen([sys.executable, "-c", child_code, str(ROOT / "scripts" / "workable_items.py"), str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ready = child.stdout.readline().strip()
    if ready == "READY":
        child.kill()
    child.wait(timeout=10)
    db = wi.connect(path)
    count = db.execute("SELECT count(*) FROM committed_marker").fetchone()[0]
    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    db.close()
    record("sigkill-uncommitted-transaction-recovery", "PASS" if ready == "READY" and count == 1 and integrity == "ok" else "FAIL", f"ready={ready} committed_rows={count} integrity={integrity} child_returncode={child.returncode}")


def corruption_and_md_recovery(root: Path, source: Path):
    corrupt = root / "corrupt.db"
    shutil.copyfile(source, corrupt)
    with corrupt.open("r+b") as handle:
        handle.seek(100)
        handle.write(b"CORRUPT-HELIX-TEST")
    detected = False
    message = ""
    try:
        db = sqlite3.connect(corrupt)
        db.execute("PRAGMA integrity_check").fetchall()
        db.close()
    except sqlite3.DatabaseError as exc:
        detected = True
        message = str(exc)
    recovered = wi.connect(root / "recovered-after-corruption.db")
    count = wi.import_markdown(recovered, ROOT / "docs")
    valid = wi.validate(recovered)
    recovered.close()
    record("corrupt-db-detection-and-md-recovery", "PASS" if detected and count == len(wi.items(wi.connect(source))) and not valid else "FAIL", f"corruption_detected={detected} error={message!r} recovered_rows={count} validation_errors={valid}")


def mutations(root: Path):
    cases = [
        ("closure-vocabulary-gate", 'if item["status"] in TERMINAL and item["status"] != "Obsolete (→ Fixed.md)" and item["status"] != CLOSED.get(item["type"]):', 'if False and item["status"] in TERMINAL:', "test_type_aware_closure_vocabulary"),
        ("markdown-drift-gate", 'if not path.exists() or path.read_bytes() != content.encode("utf-8"):', 'if False:', "test_export_and_drift_detection"),
        ("remote-push-anti-bluff", '"payload": payload, "remote_status": "NOT RUN",', '"payload": payload, "remote_status": "pushed",', "test_outbox_never_claims_remote_push"),
        ("attribution-roundtrip", 'created_by = "" if created_by == "UNKNOWN" else created_by', 'created_by = ""', "test_markdown_database_markdown_round_trip"),
        # HTML history rendering is the fix for the pdf-documents-current defect: if the
        # generator drops history from one format again, this mutant must be rejected.
        # A progress event that loses its artifact pointer would make the history
        # uncheckable, so dropping it on update must break a test.
        ("update-evidence-gate", 'history(db, args.atm_id, "Updated", args.actor, args.reason, evidence)', 'history(db, args.atm_id, "Updated", args.actor, args.reason, "")', "test_close_reopen_and_update_lifecycle"),
        # Status-transition gates (start/pause): a Fixed item moving to In progress, the
        # legality check vanishing, evidence dropped from history, or the
        # transaction being left unrolled must each be rejected by a test.
        ("transition-closed-to-in-progress",
         '    "In progress": {"Queued"},\n',
         '    "In progress": {"Queued"},\n    "Fixed (→ Fixed.md)": {"In progress"},\n',
         "test_illegal_transitions_are_refused_without_side_effects"),
        ("transition-legality-check",
         'if target not in TRANSITIONS.get(current, set()):',
         'if False:',
         "test_illegal_transitions_are_refused_without_side_effects"),
        ("transition-evidence-in-history",
         'history(db, args.atm_id, TRANSITION_EVENTS[target], args.actor, args.reason, "; ".join(evidence))',
         'history(db, args.atm_id, TRANSITION_EVENTS[target], args.actor, args.reason, "")',
         "test_start_pause_and_restart_record_history"),
        ("transition-evidence-existence",
         'if bad:\n        raise ValueError(f"evidence must be',
         'if False:\n        raise ValueError(f"evidence must be',
         "test_transition_requires_reason_and_existing_evidence"),
        ("transition-atomicity", '        db.execute("ROLLBACK")\n        raise\n\n\ndef unblock_item(', '        raise\n\n\ndef unblock_item(', "test_transition_is_atomic_under_injected_failure"),
        # Review-finding mutants: each must be killed by the named test.
        ("transition-actor-hardcoded",
         'history(db, args.atm_id, TRANSITION_EVENTS[target], args.actor, args.reason,',
         'history(db, args.atm_id, TRANSITION_EVENTS[target], "AI", args.reason,',
         "test_transition_records_the_supplied_actor"),
        ("transition-in-progress-extra-exit",
         '    "In progress": {"Queued"},\n',
         '    "In progress": {"Queued", "Reopened", "Completed (→ Fixed.md)"},\n',
         "test_in_progress_has_exactly_one_exit"),
        ("transition-begin-deferred", '    db.execute("BEGIN IMMEDIATE")\n    try:\n        base = write_baseline(db)\n        item = require_item(db, args.atm_id)\n        current', '    db.execute("BEGIN")\n    try:\n        base = write_baseline(db)\n        item = require_item(db, args.atm_id)\n        current', "test_transition_takes_the_write_lock_at_begin"),
        ("cli-pause-acts-as-start",
         'args.target = "In progress" if args.command == "start" else "Queued"',
         'args.target = "In progress"',
         "test_pause_cli_end_to_end_and_locked_database_exit"),
        ("cli-locked-traceback", 'if "locked" in text:', 'if False:', "test_pause_cli_end_to_end_and_locked_database_exit"),
        ("evidence-escapes-repo",
         'if target == allowed or not target.is_relative_to(allowed):',
         'if False:',
         "test_transition_evidence_is_confined_to_the_evidence_tree"),
        ("evidence-absolute-allowed",
         'if not part or Path(part).is_absolute():',
         'if not part:',
         "test_transition_evidence_is_confined_to_the_evidence_tree"),
        ("history-control-chars-allowed",
         ['if value and (CONTROL_RE.search(value) or any(unicodedata.category(ch) == "Cf" for ch in value)):', 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" for ch in value))'],
         ['if False:', 'return False'],
         "test_history_fields_refuse_control_characters"),
        ("export-history-unescaped", 'flat = (lambda value: md_inline(CONTROL_RE.sub(" ", value or ""))) if md else (lambda value: CONTROL_RE.sub(" ", value or ""))', 'flat = lambda value: value or ""', "test_forged_history_cannot_survive_export_and_import"),
        ("validate-ignores-integrity-hash",
         'if stored[0] != integrity(db):',
         'if False:',
         "test_validate_detects_tampering_via_integrity_hash"),
        # Second review round.
        ("evidence-not-normalised", 'evidence = normalised', 'pass', "test_transition_evidence_is_confined_to_the_evidence_tree"),
        ("evidence-special-files-allowed", 'if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):', 'if False:', "test_transition_evidence_is_confined_to_the_evidence_tree"),
        ("charclass-drops-vt-ff-nel", r'\x0a-\x1f\x7f-\x9f', r'\x0a\x0d', "test_history_fields_refuse_bidi_zero_width_and_exotic_controls"),
        ("charclass-drops-bidi-zero-width", ['\\u200b-\\u200f\\u2028-\\u202e', 'if value and (CONTROL_RE.search(value) or any(unicodedata.category(ch) == "Cf" for ch in value)):', 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" for ch in value))'], ['\\u2028', 'if value and CONTROL_RE.search(value):', 'return bool(value) and bool(CONTROL_RE.search(value))'], "test_history_fields_refuse_bidi_zero_width_and_exotic_controls"),
        ("add-free-text-unchecked", ['refuse_control_chars(title=args.title, description=args.description, scope=args.scope,', 'if stored_has_invisible(item[column]):'], ['refuse_control_chars(scope=args.scope,', 'if False:'], "test_free_text_fields_refuse_line_breaks_and_invisible_controls"),
        ("block-free-text-unchecked", 'refuse_control_chars(what=args.what, why=args.why, unblock=args.unblock, who=args.who)', 'pass', "test_free_text_fields_refuse_line_breaks_and_invisible_controls"),
        ("update-free-text-unchecked", ['refuse_control_chars(**{key: value for key, value in changes.items() if isinstance(value, str)})', 'if stored_has_invisible(item[column]):'], ['pass', 'if False:'], "test_free_text_fields_refuse_line_breaks_and_invisible_controls"),
        ("render-not-flattened", 'flat = lambda value: md_inline(CONTROL_RE.sub(" ", value))', 'flat = lambda value: value', "test_description_line_cannot_forge_history_through_export_and_import"),
        ("history-parsed-from-whole-body", 'HISTORY_LINE_RE.findall(history_section)', 'HISTORY_LINE_RE.findall(body)', "test_history_is_parsed_only_from_the_history_section"),
        ("add-skips-tamper-check", 'try:\n        base = write_baseline(db)\n        maximum', 'try:\n        base = set()\n        maximum', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("close-skips-tamper-check", 'base = write_baseline(db)\n        item = require_item(db, args.atm_id)\n        if item["status"] in TERMINAL:\n            raise ValueError(f\'{args.atm_id}: already closed', 'base = set()\n        item = require_item(db, args.atm_id)\n        if item["status"] in TERMINAL:\n            raise ValueError(f\'{args.atm_id}: already closed', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("reopen-skips-tamper-check", 'base = write_baseline(db)\n        item = require_item(db, args.atm_id)\n        if item["status"] not in TERMINAL:', 'base = set()\n        item = require_item(db, args.atm_id)\n        if item["status"] not in TERMINAL:', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("block-skips-tamper-check", 'base = write_baseline(db)\n        item = require_item(db, args.atm_id)\n        if item["status"] in TERMINAL:\n            raise ValueError(f\'{args.atm_id}: a closed', 'base = set()\n        item = require_item(db, args.atm_id)\n        if item["status"] in TERMINAL:\n            raise ValueError(f\'{args.atm_id}: a closed', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("transition-skips-tamper-check", 'base = write_baseline(db)\n        item = require_item(db, args.atm_id)\n        current', 'base = set()\n        item = require_item(db, args.atm_id)\n        current', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("update-skips-tamper-check", 'base = write_baseline(db)\n        require_item(db, args.atm_id)\n        db.execute("UPDATE items SET " ', 'base = set()\n        require_item(db, args.atm_id)\n        db.execute("UPDATE items SET " ', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("import-skips-tamper-check", 'base = write_baseline(db)\n        changes = plan_import', 'base = set()\n        changes = plan_import', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("export-skips-tamper-check", '    require_untampered(db)\n    output_dir.mkdir', '    output_dir.mkdir', "test_every_writer_refuses_a_tampered_registry_before_writing"),
        ("integrity-ignores-firebase-and-outbox", 'payload.update({key: rows for key, rows in extra.items() if rows})', 'pass', "test_integrity_covers_every_detail_and_sync_table"),
        ("validate-not-one-snapshot", '    if own:\n        db.execute("BEGIN")\n', '    if False:\n        db.execute("BEGIN")\n', "test_validate_reads_hash_and_content_in_one_snapshot"),
        ("update-skips-meta-refresh", 'update_meta(db, "update")', 'pass', "test_update_is_validated_immediately_after_each_writer"),
        # Standing mutants for update --created-by / --composes-with and their validator rules (HRD-133, HRD-138). The update-level mutants are
        # SINGLE-layer (the validator is left intact): they are killed by the dirty-baseline test, where the validator's error string is unchanged
        # and only update's own per-write check can refuse the write (review of PR 43, m2).
        ("composes-existence-first-id-only", 'for ident in json.loads(changes.get("composes_with", "[]")):', 'for ident in json.loads(changes.get("composes_with", "[]"))[:1]:', "test_update_composes_with_checks_hold_on_a_dirty_baseline"),
        ("composes-duplicate-adjacent-only", 'if len(set(ids)) != len(ids):', 'if any(a == b for a, b in zip(ids, ids[1:])):', "test_update_composes_with_checks_hold_on_a_dirty_baseline"),
        ("composes-self-link-allowed", 'if args.atm_id in ids:', 'if False:', "test_update_composes_with_checks_hold_on_a_dirty_baseline"),
        ("composes-flag-removed-from-cli", 'update_parser.add_argument("--composes-with", help=', 'update_parser.add_argument("--composes-with-removed", help=', "test_update_cli_end_to_end_for_created_by_and_composes_with"),
        ("validator-composes-unchecked", 'if problems:\n                errors.append(f"{atm}: composes_with must list', 'if False:\n                errors.append(f"{atm}: composes_with must list', "test_validate_flags_composes_with_unknown_non_id_or_self"),
        ("validator-composes-non-terminal-only", 'else:\n            # The message names the offending links', 'elif item["status"] not in TERMINAL:\n            # The message names the offending links', "test_validate_composes_with_flags_closed_lowercase_and_non_first_links"),
        ("validator-composes-case-insensitive", 'if link not in known_ids:\n            found[("unknown", link)] = 1', 'if link.upper() not in known_ids:\n            found[("unknown", link)] = 1', "test_validate_composes_with_flags_closed_lowercase_and_non_first_links"),
        ("validator-composes-first-link-only", 'for link in set(links):\n        copies', 'for link in set(links[:1]):\n        copies', "test_validate_composes_with_flags_closed_lowercase_and_non_first_links"),
        # Reviewer mutants of PR 45 round 1 (X01, X02, X03, X07, X13), adopted verbatim in effect, and the gate mutants of round 2.
        ("validator-duplicate-adjacent-only", 'if copies > 1:', 'if copies > 1 and any(a == b == link for a, b in zip(links, links[1:])):', "test_validate_composes_with_detects_each_member_of_the_position_and_token_class"),
        ("validator-self-link-first-position-only", 'if link == atm:', 'if link == atm and links[0] == atm:', "test_validate_composes_with_detects_each_member_of_the_position_and_token_class"),
        ("validator-empty-link-not-unknown", 'if link not in known_ids:\n            found[("unknown", link)] = 1', 'if link and link not in known_ids:\n            found[("unknown", link)] = 1', "test_validate_composes_with_detects_each_member_of_the_position_and_token_class"),
        ("validator-duplicate-ids-not-named", 'problems.append(category if category == "self-link" else category + " " + ", ".join(repr(n) if n == "" else n for n in named))', 'problems.append(category if category in ("self-link", "duplicate") else category + " " + ", ".join(repr(n) if n == "" else n for n in named))', "test_validate_composes_with_message_names_the_offending_links"),
        # The commit gate's scope (PR 45 review round 2: reviewer mutants r2-G03, r2-G04, r2-G05 adopted; the three author mutants
        # named commit-gate-items-outside-baseline-*, -needs-two-gains-*, -equal-copies-*; round 3: reviewer mutants r3-N01, r3-N03,
        # r3-N07, r3-N09, r3-N11 adopted, all aimed at the generated matrix test).
        ("commit-gate-baseline-registry-wide", 'before = getattr(baseline, "composes", {}).get(atm, {})', 'before = {key: n for offenders in getattr(baseline, "composes", {}).values() for key, n in offenders.items()}', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-checks-first-dirty-item-only", 'for atm, found in sorted(after.items()):', 'for atm, found in sorted(after.items())[:1]:', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("composes-offenders-skip-closed-items", 'for item in items(db):\n        links = item["composes_with"]\n        if isinstance(links, list)', 'for item in [i for i in items(db) if i["status"] not in TERMINAL]:\n        links = item["composes_with"]\n        if isinstance(links, list)', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-items-outside-baseline-inherit-own-offenders", 'before = getattr(baseline, "composes", {}).get(atm, {})', 'before = getattr(baseline, "composes", {}).get(atm, found)', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-skips-items-closed-with-their-type-closure", '            found = link_offenders(item["atm_id"], links, known_ids)\n            if found:', '            found = link_offenders(item["atm_id"], links, known_ids) if item["status"] != CLOSED.get(item["type"]) else {}\n            if found:', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-skips-closed-items-with-evidence", '            found = link_offenders(item["atm_id"], links, known_ids)\n            if found:', '            found = link_offenders(item["atm_id"], links, known_ids) if not (item["status"] in TERMINAL and item["evidence_path"].strip()) else {}\n            if found:', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-duplicate-baseline-registry-wide", 'before = getattr(baseline, "composes", {}).get(atm, {})', 'before = getattr(baseline, "composes", {}).get(atm, {}); [before.setdefault(k, n) for o in getattr(baseline, "composes", {}).values() for k, n in o.items() if k[0] == "duplicate"]', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-checks-last-dirty-item-only", 'for atm, found in sorted(after.items()):', 'for atm, found in sorted(after.items())[-1:]:', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-only-when-baseline-has-any-error", '    introduced = [e for e in _validate(db, False)', '    worse = worse if len(baseline) else []\n    introduced = [e for e in _validate(db, False)', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-needs-two-gains-in-one-item", '        if grown:\n            worse.append', '        if len(grown) > 1:\n            worse.append', "test_commit_gate_matrix_item_scope_category_change_kind"),
        ("commit-gate-equal-copies-count-as-growth", 'if copies > before.get((kind, link), 0)', 'if copies >= before.get((kind, link), 0)', "test_writes_that_improve_a_dirty_composes_with_are_accepted"),
        # PR 45 review round 5: the reviewer's round-3 N02, N04, N05, N06, N10, N12 and round-4 V01-V08 strings and the
        # author's round-5 M01-M08, each aimed at a key-space test that kills it (r3-N08 is equivalent and is not a standing
        # mutant; see evidence/registry-pr3-r5/).
        ('r3-N02-offenders-of-Issues-location-only', 'for item in items(db):\n        links = item["composes_with"]\n        if isinstance(links, list)', 'for item in items(db, "Issues"):\n        links = item["composes_with"]\n        if isinstance(links, list)', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r3-N04-gate-ignores-empty-link-growth', 'if copies > before.get((kind, link), 0)', 'if copies > before.get((kind, link), 0) and link != ""', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r3-N05-gate-skips-items-created-by-the-write', ['baseline.composes = composes_offenders(db)', 'for atm, found in sorted(after.items()):'], ['baseline.composes = composes_offenders(db); baseline.ids = {r[0] for r in db.execute("SELECT atm_id FROM items")}', 'for atm, found in sorted((k, v) for k, v in after.items() if k in getattr(baseline, "ids", {k})):'], 'test_commit_gate_key_space_created_items'),
        ('r3-N06-gate-skips-last-of-several-dirty', 'for atm, found in sorted(after.items()):', 'for atm, found in (sorted(after.items())[:-1] if len(after) > 1 else sorted(after.items())):', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r3-N10-gate-breaks-at-first-unchanged-item', '        if grown:\n            worse.append', '        if not grown:\n            break\n        if grown:\n            worse.append', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r3-N12-dirty-registry-checks-only-already-dirty-items', 'for atm, found in sorted(after.items()):', 'for atm, found in sorted((k, v) for k, v in after.items() if k in getattr(baseline, "composes", {}) or not getattr(baseline, "composes", {})):', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V01-duplicate-counted-only-for-existing-ids', '        if copies > 1:\n            found[("duplicate", link)] = copies', '        if copies > 1 and link in known_ids:\n            found[("duplicate", link)] = copies', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V02-duplicate-skips-the-empty-id', '        if copies > 1:\n            found[("duplicate", link)] = copies', '        if copies > 1 and link:\n            found[("duplicate", link)] = copies', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V03-known-ids-frozen-at-the-baseline', ['baseline.composes = composes_offenders(db)', 'def composes_offenders(db: sqlite3.Connection) -> dict[str, dict[tuple[str, str], int]]:', '    known_ids = {row[0] for row in db.execute("SELECT atm_id FROM items")}\n    out: dict[str, dict[tuple[str, str], int]] = {}', '    after = composes_offenders(db)\n'], ['baseline.composes = composes_offenders(db); baseline.known = {r[0] for r in db.execute("SELECT atm_id FROM items")}', 'def composes_offenders(db: sqlite3.Connection, known=None) -> dict[str, dict[tuple[str, str], int]]:', '    known_ids = known if known is not None else {row[0] for row in db.execute("SELECT atm_id FROM items")}\n    out: dict[str, dict[tuple[str, str], int]] = {}', '    after = composes_offenders(db, getattr(baseline, "known", None))\n'], 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V04-in-progress-items-exempt', '            found = link_offenders(item["atm_id"], links, known_ids)\n            if found:', '            found = link_offenders(item["atm_id"], links, known_ids) if not (item["status"] == "In progress") else {}\n            if found:', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V05-obsolete-items-exempt', '            found = link_offenders(item["atm_id"], links, known_ids)\n            if found:', '            found = link_offenders(item["atm_id"], links, known_ids) if not (item["status"] == "Obsolete (→ Fixed.md)") else {}\n            if found:', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V06-closed-bugs-exempt', '            found = link_offenders(item["atm_id"], links, known_ids)\n            if found:', '            found = link_offenders(item["atm_id"], links, known_ids) if not (item["status"] == "Fixed (→ Fixed.md)") else {}\n            if found:', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V07-feature-items-exempt', '            found = link_offenders(item["atm_id"], links, known_ids)\n            if found:', '            found = link_offenders(item["atm_id"], links, known_ids) if not (item["type"] == "Feature") else {}\n            if found:', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r4-V08-own-offender-tolerance-raised-to-registry-max', 'before = getattr(baseline, "composes", {}).get(atm, {})', 'before = getattr(baseline, "composes", {}).get(atm, {}); before = {k: max([n] + [o.get(k, 0) for o in getattr(baseline, "composes", {}).values()]) for k, n in before.items()}', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M01-tolerance-summed-over-the-id-categories', 'if copies > before.get((kind, link), 0)', 'if copies > sum(n for (k2, l2), n in before.items() if l2 == link)', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M02-item-without-baseline-borrows-first-dirty-items-tolerance', 'before = getattr(baseline, "composes", {}).get(atm, {})', 'before = getattr(baseline, "composes", {}).get(atm) or next(iter(getattr(baseline, "composes", {}).values()), {})', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M03-refusal-names-only-the-first-gained-key', 'grown = sorted(f"{kind} {link!r}" for (kind, link), copies in found.items() if copies > before.get((kind, link), 0))', 'grown = sorted(f"{kind} {link!r}" for (kind, link), copies in found.items() if copies > before.get((kind, link), 0))[:1]', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M04-own-id-never-an-offender', '    for link in set(links):\n        copies = links.count(link)', '    for link in set(links) - {atm}:\n        copies = links.count(link)', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M05-duplicate-needs-three-copies', '        if copies > 1:\n            found[("duplicate", link)] = copies', '        if copies > 2:\n            found[("duplicate", link)] = copies', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M06-gate-known-ids-from-open-items-only', '    known_ids = {row[0] for row in db.execute("SELECT atm_id FROM items")}\n    out: dict[str, dict[tuple[str, str], int]] = {}', '    known_ids = {row[0] for row in db.execute("SELECT atm_id FROM items WHERE current_location=\'Issues\'")}\n    out: dict[str, dict[tuple[str, str], int]] = {}', 'test_commit_gate_key_space_pairwise_full_space'),
        ('r5-M07-gate-skips-items-whose-key-set-is-unchanged', 'before = getattr(baseline, "composes", {}).get(atm, {})', 'before = getattr(baseline, "composes", {}).get(atm, {})\n        if set(found) == set(before):\n            continue', 'test_commit_gate_key_space_single_id'),
        ('r5-M08-self-link-tolerance-read-from-the-duplicate-key', 'if copies > before.get((kind, link), 0)', 'if copies > before.get(("duplicate" if kind == "self-link" else kind, link), 0)', 'test_commit_gate_key_space_pairwise_full_space'),
        ("import-md-silently-deduplicates-composes", '[v.strip() for v in composes.split(",")]', 'list(dict.fromkeys(v.strip() for v in composes.split(",")))', "test_clean_registry_import_refuses_non_adjacent_duplicate_late_self_link_and_empty_link"),
        ("commit-gate-ignores-copy-count", 'if copies > before.get((kind, link), 0)', 'if (kind, link) not in before', "test_import_md_refuses_growth_in_every_category_under_a_dirty_baseline"),
        ("commit-gate-never-refuses-composes-growth", '        if grown:\n            worse.append', '        if False:\n            worse.append', "test_import_md_refuses_growth_in_every_category_under_a_dirty_baseline"),
        ("commit-gate-compares-whole-error-strings", ' and ": composes_with must list distinct" not in e]', ']', "test_writes_that_improve_a_dirty_composes_with_are_accepted"),
        ("validator-composes-shape-unchecked", 'if not isinstance(links, list) or not all(isinstance(link, str) for link in links):', 'if False:', "test_validate_composes_with_reports_non_list_shapes_without_a_traceback"),
        ("validator-composes-message-unnamed", 'errors.append(f"{atm}: composes_with must list distinct existing item ids other than the item itself ({\'; \'.join(problems)})")', 'errors.append(f"{atm}: composes_with must list distinct existing item ids other than the item itself")', "test_validate_composes_with_message_names_the_offending_links"),
        ("validator-created-by-active-items-only", 'if item["created_by"] not in CREATED_BY_VOCABULARY:', 'if item["status"] not in TERMINAL and item["created_by"] not in CREATED_BY_VOCABULARY:', "test_validate_flags_bad_created_by_on_a_closed_item"),
        ("add-created-by-choices-removed", 'add_parser.add_argument("--created-by", default="User", choices=sorted(CREATED_BY_VOCABULARY))', 'add_parser.add_argument("--created-by", default="User")', "test_add_cli_refuses_created_by_outside_the_vocabulary"),
        ("transition-keeps-old-last-modified", '(target, utcnow(), args.atm_id))', '(target, item["last_modified"], args.atm_id))', "test_transition_sets_last_modified_and_stores_all_evidence"),
        ("transition-stores-first-evidence-only", 'args.actor, args.reason, "; ".join(evidence))', 'args.actor, args.reason, evidence[0])', "test_transition_sets_last_modified_and_stores_all_evidence"),
        ("busy-env-ignored", 'int(os.environ.get("HELIX_WORKABLE_ITEMS_BUSY_MS", "30000"))', 'int("30000")', "test_busy_timeout_environment_variable_is_honoured"),
        ("every-operational-error-called-locked", 'if "locked" in text:', 'if True:', "test_only_lock_errors_are_reported_as_locked"),
        ("rehash-blesses-invalid-registry", 'if problems:\n            raise ValueError("rehash refused', 'if False:\n            raise ValueError("rehash refused', "test_rehash_is_the_only_way_past_tampering_and_is_recorded"),
        ("rehash-unrecorded", 'update_meta(db, "rehash")', 'update_meta(db, "db-to-docs")', "test_rehash_is_the_only_way_past_tampering_and_is_recorded"),
        ("writer-errors-traceback", '    except ValueError as error:\n        print', '    except KeyError as error:\n        print', "test_writer_refusals_end_in_error_exit_2"),
        # Third review round.
        ("rehash-log-overwritten", '\'rehash_log\',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", ((log[0] + "\\n" if log else "") + entry,))', '\'rehash_log\',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (entry,))', "test_rehash_refuses_empty_reason_and_logs_chained_appends"),
        ("rehash-no-reason-check", 'if not (args.reason or "").strip():\n        raise ValueError("rehash requires a reason")', 'pass', "test_rehash_refuses_empty_reason_and_logs_chained_appends"),
        ("rehash-confirm-skipped", 'if not getattr(args, "confirm", None) or args.confirm != candidate:', 'if False:', "test_rehash_requires_matching_confirm_and_refuses_noop"),
        ("rehash-noop-allowed", 'if previous == candidate:', 'if False:', "test_rehash_requires_matching_confirm_and_refuses_noop"),
        ("rehash-chain-unchecked", 'if entry.get("prev_entry") != previous:', 'if False:', "test_rehash_chain_break_is_reported"),
        ("rehash-log-not-in-hash", 'payload[key] = row[0]', 'pass', "test_rehash_refuses_empty_reason_and_logs_chained_appends"),
        ("rehash-changed-items-not-listed", '        changed = changed_items(db)\n', '        changed = None\n', "test_rehash_requires_matching_confirm_and_refuses_noop"),
        ("commit-gate-disabled", 'introduced = [e for e in _validate(db, False) if e not in baseline and ": composes_with must list distinct" not in e] + worse', 'introduced = []', "test_every_writer_rolls_back_when_the_result_would_be_invalid"),
        ("import-overwrite-unchecked", 'if changes and not allow_overwrite:', 'if False:', "test_import_refuses_silent_overwrite_of_existing_items"),
        ("import-evidence-unconfined", 'repo_evidence(item["evidence_path"], must_exist=False)', 'pass', "test_import_refuses_unconfined_evidence_even_with_overwrite"),
        ("close-evidence-unresolved", 'raise ValueError("closure requires captured evidence")\n    evidence = repo_evidence(args.evidence)', 'raise ValueError("closure requires captured evidence")\n    evidence = args.evidence', "test_closure_evidence_tier_is_repo_confined_and_must_exist"),
        ("reopen-evidence-unresolved", 'raise ValueError("reopen requires positive evidence")\n    evidence = repo_evidence(args.evidence)', 'raise ValueError("reopen requires positive evidence")\n    evidence = args.evidence', "test_closure_evidence_tier_is_repo_confined_and_must_exist"),
        ("update-evidence-unresolved", 'evidence = repo_evidence(args.evidence) if (args.evidence or "").strip() else ""', 'evidence = args.evidence', "test_closure_evidence_tier_is_repo_confined_and_must_exist"),
        ("repo-evidence-escape-allowed", 'ok = target.is_relative_to(root) and target != root and ".git" not in', 'ok = True or ".git" not in', "test_closure_evidence_tier_is_repo_confined_and_must_exist"),
        ("close-already-closed-allowed", 'if item["status"] in TERMINAL:\n            raise ValueError(f\'{args.atm_id}: already closed', 'if False:\n            raise ValueError(f\'{args.atm_id}: already closed', "test_lifecycle_state_rules"),
        ("reopen-non-closed-allowed", 'if item["status"] not in TERMINAL:', 'if False:', "test_lifecycle_state_rules"),
        ("block-closed-allowed", 'if item["status"] in TERMINAL:\n            raise ValueError(f\'{args.atm_id}: a closed item cannot', 'if False:\n            raise ValueError(f\'{args.atm_id}: a closed item cannot', "test_lifecycle_state_rules"),
        ("close-keeps-block-details", 'db.execute("DELETE FROM operator_block_details WHERE atm_id=?", (args.atm_id,))', 'pass', "test_lifecycle_state_rules"),
        ("boundary-token-allowed", ['if value and token and token.search(value):', 'if any(BOUNDARY_RE.search(row[column] or "") for column in ("reason", "evidence_path")):'], ['if False:', 'if False:'], "test_history_field_boundary_tokens_are_refused"),
        ("validate-ignores-boundary-token", 'if any(BOUNDARY_RE.search(row[column] or "") for column in ("reason", "evidence_path")):', 'if False:', "test_validate_flags_boundary_tokens_in_stored_history"),
        ("md-escape-backslash-skipped", r'md_inline(text.replace("\\", "\\\\"))', 'md_inline(text)', "test_markdown_escaping_of_pipes_links_images_and_tags"),
        ("md-inline-image-unescaped", r'text.replace("![", "!\\[")', 'text', "test_markdown_escaping_of_pipes_links_images_and_tags"),
        ("md-unescape-skipped", r'return text.replace("\\<", "<").replace("]\\(", "](").replace("!\\[", "![")', 'return text', "test_markdown_escaping_of_pipes_links_images_and_tags"),
        ("md-history-not-escaped", 'flat = (lambda value: md_inline(CONTROL_RE.sub(" ", value or ""))) if md else', 'flat = (lambda value: CONTROL_RE.sub(" ", value or "")) if md else', "test_markdown_escaping_of_pipes_links_images_and_tags"),
        ("schema-objects-allowed", 'if objects:', 'if False:', "test_triggers_and_views_make_the_registry_invalid"),
        ("tamper-check-ignores-schema", 'if schema:\n        return schema', 'if False:\n        return schema', "test_triggers_and_views_make_the_registry_invalid"),
        ("title-may-be-blank", 'if not item["title"].strip():', 'if False:', "test_every_writer_rolls_back_when_the_result_would_be_invalid"),
        # Fifth review round (PR #8 independent review minors).
        ("charclass-drops-variation-selectors", '\\ufe00-\\ufe0f\\u180b-\\u180d', '', "test_variation_selectors_and_size_cap_and_git_evidence_and_bad_key"),
        ("charclass-drops-vs-supplement", '\\U000e0100-\\U000e01ef', '', "test_variation_selectors_and_size_cap_and_git_evidence_and_bad_key"),
        ("free-text-size-cap-removed", 'if value and len(value) > MAX_FIELD_CHARS:', 'if False:', "test_variation_selectors_and_size_cap_and_git_evidence_and_bad_key"),
        ("evidence-allows-git-dir", ' and ".git" not in target.relative_to(root).parts', '', "test_variation_selectors_and_size_cap_and_git_evidence_and_bad_key"),
        ("bad-key-traceback", 'raise SystemExit(2)', 'raise', "test_variation_selectors_and_size_cap_and_git_evidence_and_bad_key"),
        ("cf-chars-allowed", ['if value and (CONTROL_RE.search(value) or any(unicodedata.category(ch) == "Cf" for ch in value)):', 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" for ch in value))'], ['if value and CONTROL_RE.search(value):', 'return bool(value) and bool(CONTROL_RE.search(value))'], "test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency"),
        ("diff-skips-missing-outbox", 'differences += outbox_differences(db, outbox)  # a missing outbox is a difference, not a pass', 'differences += outbox_differences(db, outbox) if outbox.exists() else []', "test_diff_fails_without_outbox_and_stored_rows_refuse_format_characters_and_cap_boundary"),
        ("stored-cf-unchecked", 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" for ch in value))', 'return bool(value) and bool(CONTROL_RE.search(value))', "test_diff_fails_without_outbox_and_stored_rows_refuse_format_characters_and_cap_boundary"),
        ("stored-cap-off-by-one", 'if len(item[column] or "") > MAX_FIELD_CHARS:', 'if len(item[column] or "") > MAX_FIELD_CHARS + 1:', "test_diff_fails_without_outbox_and_stored_rows_refuse_format_characters_and_cap_boundary"),
        ("cf-refusal-astral-only", ['if value and (CONTROL_RE.search(value) or any(unicodedata.category(ch) == "Cf" for ch in value)):', 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" for ch in value))'], ['if value and (CONTROL_RE.search(value) or any(unicodedata.category(ch) == "Cf" and ord(ch) > 0xFFFF for ch in value)):', 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" and ord(ch) > 0xFFFF for ch in value))'], "test_diff_fails_without_outbox_and_stored_rows_refuse_format_characters_and_cap_boundary"),
        ("stored-size-cap-unchecked", 'if len(item[column] or "") > MAX_FIELD_CHARS:', 'if False:', "test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency"),
        ("key-regex-allows-newline", 'KEY_RE.fullmatch(key or "")', 'KEY_RE.match(key or "")', "test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency"),
        ("registry-db-allowed-as-evidence", ' and not (must_exist and target.name == DEFAULT_DB.name)', '', "test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency"),
        ("outbox-ignores-missing-records", 'for key in sorted(want.keys() - have.keys())]', 'for key in []]', "test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency"),
        ("outbox-ignores-changed-records", 'for key in sorted(want.keys() & have.keys()) if want[key] != have[key]]', 'for key in []]', "test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency"),
        ("charclass-drops-more-invisibles", '\\u034f\\u061c\\u115f\\u180e', '', "test_more_invisible_characters_are_refused"),
        ("charclass-drops-tag-chars", [r'\U000e0000-\U000e007f', 'if value and (CONTROL_RE.search(value) or any(unicodedata.category(ch) == "Cf" for ch in value)):', 'return bool(value) and (bool(CONTROL_RE.search(value)) or any(unicodedata.category(ch) == "Cf" for ch in value))'], [r'\U000e0000', 'if value and CONTROL_RE.search(value):', 'return bool(value) and bool(CONTROL_RE.search(value))'], "test_more_invisible_characters_are_refused"),
        ("item-hashes-baseline-dropped", 'db.execute("INSERT INTO meta(key,value) VALUES(\'item_hashes\',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (json.dumps(item_snapshot_hashes(db), sort_keys=True),))', 'pass', "test_schema_item_hashes_baseline_is_maintained"),
        ("history-html-unescaped", '<li>{html.escape(event)}</li>', '<li>{event}</li>', "test_html_export_escapes_history_markup"),
        ("pdf-values-unescaped", 'story.append(Paragraph(f"<b>{label}:</b> {html.escape(value)}", body))', 'story.append(Paragraph(f"<b>{label}:</b> {value}", body))', "test_pdf_export_escapes_markup_in_values_and_history"),
        ("history-order-by-date", 'FROM item_history ORDER BY sequence")],\n        "operator_blocks"', 'FROM item_history ORDER BY on_date")],\n        "operator_blocks"', "test_integrity_detects_history_reordering"),
        ("validate-ignores-history-control-chars", 'if stored_has_invisible(row[column]):', 'if False:', "test_validate_reports_control_characters_in_history_rows"),
        ("import-plan-skips-detail-tables", '            if not raw:\n                continue\n', '            continue\n', "test_import_plan_covers_reopen_and_block_detail_tables"),
        ("import-reopen-evidence-unconfined", 'repo_evidence(REOPEN_DETAIL_RE.match(item["_reopened_details"]).group(4), must_exist=False)', 'pass', "test_import_confines_reopen_and_history_evidence_and_rejects_bad_markdown"),
        ("import-history-evidence-unconfined", 'if event["evidence_path"]:\n                        repo_evidence(', 'if False:\n                        repo_evidence(', "test_import_confines_reopen_and_history_evidence_and_rejects_bad_markdown"),
        ("import-duplicate-ids-allowed", 'if item["atm_id"] in seen:', 'if False:', "test_import_confines_reopen_and_history_evidence_and_rejects_bad_markdown"),
        ("history-unknown-event-dropped", 'if not HISTORY_LINE_RE.match(candidate_line):', 'if False:', "test_import_confines_reopen_and_history_evidence_and_rejects_bad_markdown"),
        ("import-overwrite-unrecorded", 'if actor not in ("AI", "User") or not (reason or "").strip():', 'if False:', "test_import_overwrite_requires_actor_reason_and_is_logged_in_the_hash"),
        ("import-log-not-in-hash", '("rehash_log", "item_hashes", "import_log")', '("rehash_log", "item_hashes")', "test_import_overwrite_requires_actor_reason_and_is_logged_in_the_hash"),
        ("integrity-omits-item-hashes", '("rehash_log", "item_hashes", "import_log")', '("rehash_log", "import_log")', "test_integrity_covers_item_hashes_baseline"),
        ("snapshot-omits-history", '(("item_history", "sequence"), ("reopen_details", "atm_id")', '(("reopen_details", "atm_id")', "test_item_snapshot_covers_history"),
        ("export-no-second-tamper-check", '    try:\n        require_untampered(db)\n        update_meta(db, "db-to-docs")', '    try:\n        update_meta(db, "db-to-docs")', "test_export_rechecks_tampering_after_building_documents"),
        ("attribution-label-allowed", ['"created_by": ASSIGN_RE, "assigned_to": ASSIGN_RE,', 'if ASSIGN_RE.search(item[column] or ""):'], ['', 'if False:'], "test_attribution_and_block_labels_cannot_shift_field_boundaries"),
        ("block-label-allowed", ['"what": BLOCK_LABEL_RE, "why": BLOCK_LABEL_RE, "unblock": BLOCK_LABEL_RE, "who": BLOCK_LABEL_RE}', 'if BLOCK_LABEL_RE.search(row[column] or ""):'], ['}', 'if False:'], "test_attribution_and_block_labels_cannot_shift_field_boundaries"),
        ("outbox-skips-tamper-check", '-> None:\n    require_untampered(db)\n    records = []', '-> None:\n    records = []', "test_outbox_refuses_a_tampered_registry"),
        ("validate-opens-read-write", 'db = connect_readonly(args.db) if args.command in ("validate", "diff") else connect(args.db)', 'db = connect(args.db)', "test_read_only_database_validates_without_traceback"),
        ("unblock-any-status", 'if item["status"] != "Operator-blocked":', 'if False:', "test_unblock_is_a_recorded_transition"),
        ("unblock-keeps-block-details", 'db.execute("DELETE FROM operator_block_details WHERE atm_id=?", (args.atm_id,))\n        history(db, args.atm_id, "Unblocked"', 'pass\n        history(db, args.atm_id, "Unblocked"', "test_unblock_is_a_recorded_transition"),
        ("unblock-event-unknown-to-import", '|Paused|Unblocked|', '|Paused|', "test_unblock_is_a_recorded_transition"),
        ("gap-error-unspecific", '", ".join(item_id(n) for n in missing[:20])', '""', "test_validate_errors_name_the_affected_ids"),
        ("foreign-key-error-unspecific", '", ".join(sorted(affected)[:20])', '""', "test_validate_errors_name_the_affected_ids"),
        ("html-history-gate", '                events = history_lines(db, i["atm_id"])\n                if events:', '                events = []\n                if events:', "test_derived_documents_carry_history_and_lifecycle_details"),
    ]
    controls = {}
    for name, old, new, test in cases:
        # A kill only counts when the SAME test passes on the unmutated source in an
        # identical sandbox; otherwise the sandbox, not the mutant, made the test fail.
        if test not in controls:
            control_case = make_case(root, "control-" + test)
            controls[test] = run_case_test(control_case, test)
            record("mutation-control-" + test, "PASS" if controls[test].returncode == 0 else "FAIL",
                   controls[test].stdout[-1500:], control_returncode=controls[test].returncode)
        if controls[test].returncode != 0:
            record("mutation-" + name, "FAIL", f"INVALID: the unmutated control for {test} fails in the sandbox, so a kill would prove nothing", invalid=True)
            continue
        case = make_case(root, name)
        path = case / "scripts" / "workable_items.py"
        text = path.read_text()
        pairs = list(zip(old, new)) if isinstance(old, list) else [(old, new)]
        if any(text.count(o) < 1 for o, _ in pairs):
            record("mutation-" + name, "FAIL", "mutation anchor missing")
            continue
        for o, n in pairs:
            text = text.replace(o, n, 1)
        path.write_text(text)
        completed = run_case_test(case, test)
        record("mutation-" + name, "PASS" if completed.returncode != 0 else "FAIL", completed.stdout[-3000:], mutant_rejected=completed.returncode != 0)


# Repository evidence the tests reference, seeded into every sandbox so that a test cannot
# fail merely because the sandbox lacks the repo's evidence/ tree.
SEED_DIRS = ["evidence/workable-items", "evidence/campaign-2026-11-20/core", "evidence/campaign-2026-11-20/formats",
             "evidence/campaign-2026-11-20/containers"]
SEED_FILES = ["evidence/campaign-2026-11-20/pool-needles/README.md", "evidence/campaign-2026-11-20/lock-scope/summary.md"]


def make_case(root: Path, name: str) -> Path:
    case = root / name
    (case / "scripts").mkdir(parents=True)
    (case / "tests").mkdir()
    shutil.copyfile(ROOT / "scripts" / "workable_items.py", case / "scripts" / "workable_items.py")
    shutil.copyfile(ROOT / "tests" / "test_workable_items.py", case / "tests" / "test_workable_items.py")
    (case / "tests" / "__init__.py").write_text("")
    for directory in SEED_DIRS:
        (case / directory).mkdir(parents=True)
        (case / directory / "seed.txt").write_text("seeded evidence\n")
    for file in SEED_FILES:
        (case / file).parent.mkdir(parents=True, exist_ok=True)
        (case / file).write_text("seeded evidence\n")
    return case


def run_case_test(case: Path, test: str):
    return subprocess.run([sys.executable, "-m", "unittest", "-v", f"tests.test_workable_items.WorkableItemsTest.{test}"],
                          cwd=case, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def tamper_detection(root: Path, source_path: Path):
    """Flip one byte of a text field (and separately edit item_history) in a scratch copy
    of the authoritative registry; validate() must FAIL both, and PASS the untouched copy."""
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    results = {}
    for name, sql in (("untouched", None),
                      ("text-byte-flip", "UPDATE items SET title=substr(title,1,length(title)-1)||'~' WHERE atm_id=(SELECT min(atm_id) FROM items)"),
                      ("history-edit", "UPDATE item_history SET reason=reason||'x' WHERE sequence=(SELECT min(sequence) FROM item_history)")):
        path = root / f"tamper-{name}.db"
        copy = sqlite3.connect(path)
        source.backup(copy)
        copy.close()
        db = wi.connect(path)
        if sql:
            db.execute(sql)
        results[name] = wi.validate(db)
        db.close()
    source.close()
    ok = not results["untouched"] and bool(results["text-byte-flip"]) and bool(results["history-edit"])
    record("tamper-detection-integrity-hash", "PASS" if ok else "FAIL", json.dumps(results, sort_keys=True))


def pdf_currency(snapshot: Path):
    """`diff()` compares generated Markdown and HTML only, so a PDF left behind by an
    export that died partway is invisible to the drift gate. This checks each PDF
    against the registry that produced it: it must exist, be non-trivial, and carry
    exactly the ticket identifiers its Markdown sibling carries."""
    if shutil.which("pdftotext") is None or shutil.which("pdfinfo") is None:
        record("pdf-documents-current", "FAIL", "poppler pdftotext/pdfinfo absent; PDF currency cannot be verified rather than assumed")
        return
    db = wi.connect(snapshot)
    documents = wi.markdown_documents(db)
    db.close()
    problems = []
    detail = {}
    for name, markdown in documents.items():
        pdf = ROOT / "docs" / (name[:-3] + ".pdf")
        if not pdf.exists():
            problems.append(f"{name}: PDF missing")
            continue
        size = pdf.stat().st_size
        pages = subprocess.run(["pdfinfo", str(pdf)], text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
        page_count = next((int(line.split()[-1]) for line in pages.splitlines() if line.startswith("Pages:")), 0)
        text = subprocess.run(["pdftotext", str(pdf), "-"], text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
        in_pdf = set(re.findall(rf"{wi.PROJECT_KEY}-\d{{3,}}", text))
        in_markdown = set(re.findall(rf"{wi.PROJECT_KEY}-\d{{3,}}", markdown))
        detail[name] = {"bytes": size, "pages": page_count, "identifiers": len(in_pdf)}
        if size < 1024 or page_count < 1:
            problems.append(f"{name}: PDF is {size} bytes / {page_count} pages")
        if in_pdf != in_markdown:
            problems.append(f"{name}: identifiers differ from Markdown (only in PDF: {sorted(in_pdf - in_markdown)}, only in Markdown: {sorted(in_markdown - in_pdf)})")
    record("pdf-documents-current", "PASS" if not problems else "FAIL", json.dumps({"problems": problems, **detail}, sort_keys=True))


def main():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="helix-wi-qualification-") as temp:
        root = Path(temp)
        snapshot = live_snapshot(root)
        run("registry-unit-integration", [sys.executable, "-m", "unittest", "-v", "tests.test_workable_items"])
        run("authoritative-registry-validation", [sys.executable, "scripts/workable_items.py", "--db", str(snapshot), "validate"])
        run("authoritative-export-drift", [sys.executable, "scripts/workable_items.py", "--db", str(snapshot), "diff"])
        pdf_currency(snapshot)
        stress(root)
        kill_and_recovery(root)
        corruption_and_md_recovery(root, snapshot)
        tamper_detection(root, snapshot)
        mutations(root)
    status = "PASS" if all(row["status"] == "PASS" for row in RESULTS) else "FAIL"
    envelope = {"schema": "helix.workable-items.qualification.v1", "status": status, "checks": RESULTS, "summary": {"pass": sum(r["status"] == "PASS" for r in RESULTS), "fail": sum(r["status"] != "PASS" for r in RESULTS)}}
    output = EVIDENCE / "results.json"
    output.write_text(json.dumps(envelope, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": status, "output": str(output), **envelope["summary"]}, sort_keys=True))
    return status != "PASS"


if __name__ == "__main__":
    raise SystemExit(main())
