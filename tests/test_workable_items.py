#!/usr/bin/env python3
"""Unit and integration tests for the authoritative workable-items registry.

Reconstructed on 2026-11-20 after the original file was found to be absent from the
repository: it existed only on the machine that produced
`evidence/workable-items/unit.log` (2026-10-28) and was never committed, so
`scripts/verify_workable_items.py` — which copies this file into a scratch root to
run its mutation gates — crashed with FileNotFoundError instead of qualifying the
registry. The names and the four mutation-gate targets are preserved from that log
so the gates in `verify_workable_items.py` bind to tests that exist here.

Every test builds its own scratch registry. None reads `docs/workable_items.db`,
because a test that asserts against the authoritative file passes or fails depending
on what the operator last wrote to it, and the mutation gates run this file from a
directory that has no `docs/` at all.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import html as html_module
import importlib.util
import json
from pathlib import Path
import sqlite3
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("wi", ROOT / "scripts" / "workable_items.py")
wi = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wi)

KEY = wi.PROJECT_KEY
LONG = "A complete registry description with enough words and characters to satisfy validation."


def ns(**kwargs) -> argparse.Namespace:
    return argparse.Namespace(**kwargs)


def new_item_args(**overrides) -> argparse.Namespace:
    base = dict(type="Task", severity="High", title="Registry behaviour under test",
                description=LONG, scope="The registry tooling and its generated documents.",
                reproduction="Add an item and inspect the lifecycle tables.",
                acceptance="Lifecycle transitions validate and are recorded in history.",
                anchor="tests/test_workable_items.py", created_by="AI", assigned_to="Operator")
    base.update(overrides)
    return ns(**base)


# --- the commit gate's scope, derived from the code (HRD-138, PR 45 review round 4, structural round) -------------
#
# commit_write (scripts/workable_items.py) compares, for EVERY item of the registry that has offenders after the
# write (composes_offenders iterates all items, open and closed, in both locations, and new items too), the
# per-item and per-category offender copies of link_offenders with the same item's baseline (write_baseline).
# The inputs it can tell apart, and the members of each dimension the mutants of three review rounds targeted:
#   relation   same (the item already has offenders in the baseline) / other (an existing clean item) /
#              new (the write creates the item: it has no baseline entry)
#   state      open / closed with its own type's closure and evidence / closed with a mismatched closure and no
#              evidence (the item's own validator errors are baseline errors)
#   position   the target's position among the items still dirty at commit: sole (registry otherwise clean),
#              sole-repaired (another dirty item is repaired in the same write), first, middle, last
#   category   unknown / duplicate / self-link
#   token      unknown only: a non-empty id or the empty id
#   id         fresh (no other item carries the offender) / shared (another dirty item already carries the
#              same (category, id) offender in the baseline)
#   kind       refused: gain a new offender id, gain another copy, trade one offender id for another;
#              accepted twins: improve, reorder, a valid link (and, for a new item, no links at all)
# Every cell is generated from these lists; the combinations this import matrix leaves out are listed in
# COMMIT_GATE_IMPOSSIBLE, each marked impossible or NOT impossible with the test that covers it. This matrix varies
# the item state over Task items only; every Type x Status is in the key space below (GATE_KEY_ALPHABET).
GATE_POSITIONS = {  # position -> (target index, companion indexes); index 5 is always validly closed and free
    "sole": (2, ()), "sole-repaired": (2, (4,)), "first": (1, (3,)), "middle": (2, (0, 4)), "last": (3, (0, 1)),
}
GATE_RELATIONS = ("same", "other", "new")
GATE_STATES = ("open", "closed-valid", "closed-mismatched")
GATE_CATEGORIES = ("unknown", "duplicate", "self-link")
GATE_REFUSED_KINDS = ("gain", "copy", "trade")
COMMIT_GATE_IMPOSSIBLE = (
    # Round 5 (review I4, m3): claims 1, 6 and 10 of round 4 were false and claim 2 was misleading. Each entry now
    # says whether the combination is impossible, or only absent from THIS import matrix and where it is covered.
    "new x {first, middle}: NOT impossible. This matrix's template has contiguous ids, so an item the import creates "
    "here takes the next id and sorts last; import-md keeps the Markdown's ids, so an import that fills an allocation "
    "gap creates an item that sorts first or in the middle. Covered by the key space (space N, layouts gap-first and "
    "gap-middle) and by test_import_md_gap_fill_same_write_links_and_mismatched_created_item",
    "new x closed-mismatched: not in this matrix. The created item's closure error is a new validator error, so the "
    "write is refused whatever its links are and the outcome does not isolate the gate; the refusal still carries the "
    "gate's own segment for the gained keys, which is observable. Covered by the key space (space S-N, exact message) "
    "and by test_import_md_gap_fill_same_write_links_and_mismatched_created_item",
    "new x same: impossible, a created item has no baseline offenders",
    "shared x self-link: impossible, a self-link's id is the item's own id, so no other item has the same offender",
    "shared x sole: impossible by definition, no other dirty item exists to carry the id",
    "shared x {copy, trade}: NOT impossible. The target can hold its own baseline offender while another item carries "
    "the same key (a shared copy: T [D, D], C [D, D, D], T writes [D, D, D]; a shared trade: T [997], C [998], T writes "
    "[998]). Not in this matrix; covered by the key space (K1 copies, K2 trades, S-V tolerance)",
    "copy x unknown: an unknown id has one unknown key; its second copy is a duplicate gain. The duplicate cells with "
    "an unknown, empty or created id are in the key space (K1 classes missing, missing-shared, empty, created)",
    "trade x self-link: impossible, an item has one own id",
    "{copy, trade} x {other, new}: impossible by definition, the target has no baseline offender to copy or trade",
    "empty token x duplicate: NOT impossible, import-md parses ',' as ['', ''], a duplicated empty id (duplicate '' "
    "and unknown ''). Covered by the key space (K1 class empty). empty token x self-link: impossible, an item's own id "
    "is never empty",
    "add: stores an empty composes_with, so it cannot gain an offender (it can only resolve a dangling link: "
    "test_writes_that_improve_a_dirty_composes_with_are_accepted)",
    "update: checks the edited list itself and rejects unknown, duplicate and self ids before the gate "
    "(test_update_composes_with_checks_hold_on_a_dirty_baseline), so the item dimension is observable through import",
    "shape: import parses composes_with into a list of strings, so a write cannot make the list malformed; the "
    "shape rule is covered by test_validate_composes_with_reports_non_list_shapes_without_a_traceback",
)


def commit_gate_cells() -> list[dict]:
    """Every cell of the commit gate's scope (see the dimension list above), refused cells and accepted twins."""
    cells = []
    for relation in GATE_RELATIONS:
        for state in GATE_STATES:
            if relation == "new" and state == "closed-mismatched":
                continue
            for position in GATE_POSITIONS:
                if relation == "new" and position in ("first", "middle"):
                    continue
                for category in GATE_CATEGORIES:
                    base = dict(relation=relation, state=state, position=position, category=category)
                    tokens = ("id", "empty") if category == "unknown" else ("id",)
                    for idrel in ("fresh", "shared"):
                        if idrel == "shared" and (category == "self-link" or position == "sole"):
                            continue
                        for kind in GATE_REFUSED_KINDS:
                            if kind != "gain" and (relation != "same" or idrel == "shared"):
                                continue
                            if (kind, category) in (("copy", "unknown"), ("trade", "self-link")):
                                continue
                            for token in (tokens if (kind == "gain" and idrel == "fresh") else ("id",)):
                                cells.append(dict(base, idrel=idrel, kind=kind, token=token, refused=True))
                    twins = {"same": ("improve", "reorder"), "other": ("valid-link",), "new": ("valid-link", "no-links")}[relation]
                    for kind in twins:
                        cells.append(dict(base, idrel="fresh", kind=kind, token="id", refused=False))
    for cell in cells:
        cell["label"] = "-".join(str(cell[k]) for k in ("relation", "state", "position", "category", "idrel", "kind", "token"))
    return cells


def oracle_offenders(atm: str, links: list[str], known: set[str]) -> dict[tuple[str, str], int]:
    """Independent oracle of the offender definition (not the engine's link_offenders)."""
    out = {}
    for link in links:
        if links.count(link) > 1:
            out[("duplicate", link)] = links.count(link)
        if link == atm:
            out[("self-link", link)] = links.count(link)
        if link not in known:
            out[("unknown", link)] = 1
    return out


# --- the commit gate's KEY SPACE (HRD-138, PR 45 review round 5, structural) --------------------------------------
#
# Rounds 1 to 4 enumerated hand-written dimension lists, and every round left out a member the code tells apart (the
# findings I1, I2, I3, I4). This section stops listing dimensions by hand: the cells are generated from the SPACE OF
# OFFENDER KEYS. An offender key is (category, id); the keys a composes_with list has are a function of how many times
# each id occurs and of what the id is relative to the item and the registry. So the space is built over ids and
# multiplicities, and category overlaps, shared copies and shared trades occur by construction.
#   alphabet  the ids a list can hold, seen from the target item T (GATE_KEY_ALPHABET):
#             own        T's own id
#             existing   the id of an existing item E1 (E1's Type x Status is a dimension: S-link)
#             existing2  the id of a second existing item E2
#             missing    an id no item has, which the companion item C never carries
#             missing-shared  an id no item has, which C may carry too
#             empty      the empty id
#             created    an id no item has in the baseline, created by the same write (m2)
#   counts    every id 0..3 times (GATE_KEY_COUNTS) in T's baseline list and in T's written list, and in C's
#   items     T existing (sorting before or after C) or created by the write: next id (sorts last) or an id that
#             fills an allocation gap (sorts first or in the middle; import-md keeps the Markdown's ids, claim 1);
#             every Type x Status of T, of C and of the link target E1 (m1), mismatched closures included
# The gate decision of each cell is compared with an oracle built from the offender definition (oracle_offenders,
# independent of the engine's link_offenders) and the per-item, per-key growth rule, and the refusal message must be
# exactly the gate's message for exactly the gained keys. The cell runs the engine's own gate seam on a copy of the
# registry: write_baseline, the write's row changes inside the same transaction, commit_write (what every writer
# runs); the writer wiring of import-md is proven by the import matrix above and by the named import tests.
# The full product of all dimensions is intractable (see GATE_KEY_SPACE_SIZE), so it is split into spaces that are
# each EXHAUSTIVE over their own dimensions, plus one pairwise (2-wise) covering array over the full space:
#   K1   one id, T and C both varying: 6 classes x tb x ta x cb x ca x 2 positions (missing: C carries nothing)
#   K2   two distinct ids of the 7-id alphabet, T only: 21 pairs x tb x ta for each id; C carries missing-shared once
#   N    T created by the write: 3 layouts (next, gap-first, gap-middle) x 6 classes x ta x cb x ca
#   S-T  every Type x Status of T x 5 classes x tb x ta
#   S-C  every Type x Status of C x 5 classes x cb x ca (T unchanged)
#   S-V  every Type x Status of C x 4 shared classes x a gain of T up to C's count or beyond (V08's tolerance)
#   S-L  every Type x Status of the link target E1 x tb x ta of the existing id
#   S-N  every Type x Status of a created T x 5 classes x ta (a mismatched closure is also refused by the closure
#        rule; the refusal still carries the gate's own segment for the gained keys: claim 2)
#   K3   2-wise covering array over all 33 dimensions at once (all 7 ids x tb, ta; 6 C ids x cb, ca; the three
#        Type x Status pairs; position), so that every pair of values of any two dimensions occurs in some cell
GATE_KEY_ALPHABET = ("own", "existing", "existing2", "missing", "missing-shared", "empty", "created")
GATE_KEY_COUNTS = (0, 1, 2, 3)
GATE_KEY_TYPES = ("Bug", "Feature", "Task")
GATE_KEY_STATUSES = ("Queued", "In progress", "Ready for testing", "In testing", "Reopened", "Operator-blocked",
                     "Fixed (→ Fixed.md)", "Implemented (→ Fixed.md)", "Completed (→ Fixed.md)", "Obsolete (→ Fixed.md)")
GATE_KEY_STATES = tuple((t, s) for t in GATE_KEY_TYPES for s in GATE_KEY_STATUSES)
GATE_KEY_COMPANION = ("own", "existing", "existing2", "missing-shared", "empty", "created")  # ids C may carry
GATE_KEY_LAYOUTS = {"next": (1, 2, 3, 4), "gap-first": (2, 3, 4, 5), "gap-middle": (1, 2, 4, 5)}
GATE_KEY_DEFAULT = ("Task", "Queued")
GATE_KEY_SPACE_SIZE = (4 ** 14) * (4 ** 12) * (len(GATE_KEY_STATES) ** 3) * 2  # K3's full product


def gate_key_vector(**counts):
    return tuple(counts.get(cls.replace("-", "_"), 0) for cls in GATE_KEY_ALPHABET)


def gate_key_cell(space, tb=(0,) * 7, ta=(0,) * 7, cb=(0,) * 7, ca=(0,) * 7, layout="next", new=False,
                  position="first", t=GATE_KEY_DEFAULT, c=GATE_KEY_DEFAULT, e=GATE_KEY_DEFAULT):
    created = GATE_KEY_ALPHABET.index("created")
    cell = dict(space=space, tb=tuple(tb), ta=tuple(ta), cb=tuple(cb), ca=tuple(ca), layout=layout, new=new,
                position=position, t=t, c=c, e=e, create=any(v[created] for v in (tb, ta, cb, ca)))
    digits = lambda v: "".join(map(str, v))
    cell["label"] = (f"{space}|{layout}|{'new' if new else position}|T={t[0]}/{t[1][:9]}|C={c[0]}/{c[1][:9]}|"
                     f"E1={e[0]}/{e[1][:9]}|tb={digits(tb)}|ta={digits(ta)}|cb={digits(cb)}|ca={digits(ca)}")
    return cell


def gate_key_one(cls, n):
    return gate_key_vector(**{cls.replace("-", "_"): n})


def gate_key_space_k1():
    cells = []
    for position in ("first", "last"):
        for cls in ("own", "existing", "missing", "missing-shared", "empty", "created"):
            ccounts = (0,) if cls == "missing" else GATE_KEY_COUNTS
            for tb in GATE_KEY_COUNTS:
                for cb in ccounts:
                    for ta in GATE_KEY_COUNTS:
                        for ca in ccounts:
                            cells.append(gate_key_cell("K1", gate_key_one(cls, tb), gate_key_one(cls, ta),
                                                       gate_key_one(cls, cb), gate_key_one(cls, ca), position=position))
    return cells


def gate_key_space_k2():
    cells, shared = [], gate_key_one("missing-shared", 1)
    for i, first in enumerate(GATE_KEY_ALPHABET):
        for second in GATE_KEY_ALPHABET[i + 1:]:
            for b1 in GATE_KEY_COUNTS:
                for b2 in GATE_KEY_COUNTS:
                    for a1 in GATE_KEY_COUNTS:
                        for a2 in GATE_KEY_COUNTS:
                            tb = tuple(x + y for x, y in zip(gate_key_one(first, b1), gate_key_one(second, b2)))
                            ta = tuple(x + y for x, y in zip(gate_key_one(first, a1), gate_key_one(second, a2)))
                            cells.append(gate_key_cell("K2", tb, ta, shared, shared))
    return cells


def gate_key_space_n():
    cells = []
    for layout in GATE_KEY_LAYOUTS:
        for cls in ("own", "existing", "missing", "missing-shared", "empty", "created"):
            ccounts = (0,) if cls == "missing" else GATE_KEY_COUNTS
            for cb in ccounts:
                for ta in GATE_KEY_COUNTS:
                    for ca in ccounts:
                        cells.append(gate_key_cell("N", ta=gate_key_one(cls, ta), cb=gate_key_one(cls, cb),
                                                   ca=gate_key_one(cls, ca), layout=layout, new=True))
    return cells


def gate_key_space_s():
    cells = []
    for state in GATE_KEY_STATES:
        for cls in ("own", "existing", "missing", "empty", "created"):
            for tb in GATE_KEY_COUNTS:
                for ta in GATE_KEY_COUNTS:
                    cells.append(gate_key_cell("S-T", gate_key_one(cls, tb), gate_key_one(cls, ta), t=state))
            for ta in GATE_KEY_COUNTS:
                cells.append(gate_key_cell("S-N", ta=gate_key_one(cls, ta), new=True, t=state))
        for cls in ("own", "existing", "missing-shared", "empty", "created"):
            for cb in GATE_KEY_COUNTS:
                for ca in GATE_KEY_COUNTS:
                    cells.append(gate_key_cell("S-C", cb=gate_key_one(cls, cb), ca=gate_key_one(cls, ca), c=state))
        for cls in ("existing", "missing-shared", "empty", "created"):
            for tb in (0, 1, 2):
                for cb in sorted({tb + 1, 3}):
                    cells.append(gate_key_cell("S-V", gate_key_one(cls, tb), gate_key_one(cls, tb + 1),
                                               gate_key_one(cls, cb), gate_key_one(cls, cb), c=state))
        for tb in GATE_KEY_COUNTS:
            for ta in GATE_KEY_COUNTS:
                cells.append(gate_key_cell("S-L", gate_key_one("existing", tb), gate_key_one("existing", ta), e=state))
    return cells


def gate_key_pairwise(levels):
    """Deterministic greedy 2-wise covering array: every pair of values of every two factors occurs in some row."""
    n = len(levels)
    uncovered = {(i, a, j, b) for i in range(n) for j in range(i + 1, n) for a in range(levels[i]) for b in range(levels[j])}
    rows = []
    while uncovered:
        i, a, j, b = min(uncovered)
        row = [None] * n
        row[i], row[j] = a, b
        for f in range(n):
            if row[f] is not None:
                continue
            score = lambda v: sum(((g, row[g], f, v) if g < f else (f, v, g, row[g])) in uncovered
                                  for g in range(n) if row[g] is not None)
            row[f] = max(range(levels[f]), key=lambda v: (score(v), -v))
        uncovered -= {(x, row[x], y, row[y]) for x in range(n) for y in range(x + 1, n)}
        rows.append(tuple(row))
    return rows


def gate_key_space_k3():
    levels = [4] * 14 + [4] * 12 + [len(GATE_KEY_TYPES), len(GATE_KEY_STATUSES)] * 3 + [2]
    cells = []
    for row in gate_key_pairwise(levels):
        tb, ta = row[0:7], row[7:14]
        cb = [0] * 7
        ca = [0] * 7
        for k, cls in enumerate(GATE_KEY_COMPANION):
            cb[GATE_KEY_ALPHABET.index(cls)] = row[14 + k]
            ca[GATE_KEY_ALPHABET.index(cls)] = row[20 + k]
        state = lambda k: (GATE_KEY_TYPES[row[26 + 2 * k]], GATE_KEY_STATUSES[row[27 + 2 * k]])
        cells.append(gate_key_cell("K3", tb, ta, tuple(cb), tuple(ca), position=("first", "last")[row[32]],
                                   t=state(0), c=state(1), e=state(2)))
    return cells, levels


def gate_key_list(counts, ids, interleave):
    """A composes_with list from per-id counts: grouped in the baseline, interleaved (round robin) in the write, so
    that copies of an id are not adjacent when the list holds two or more ids."""
    pairs = [(ids[cls], n) for cls, n in zip(GATE_KEY_ALPHABET, counts) if n]
    if not interleave:
        return [link for link, n in pairs for _ in range(n)]
    return [link for r in range(max([n for _, n in pairs] or [0])) for link, n in pairs if n > r]


def gate_key_expected(lists_before, lists_after, known_before, known_after, nongate):
    """The refusal message the gate must give, or None: per item and per offender key, more copies after the write than
    in the item's baseline is a gain (an item created by the write has an empty baseline); the gained keys are named
    per item in id order; non-gate errors the write introduces come first."""
    worse = []
    for atm in sorted(lists_after):
        before = oracle_offenders(atm, lists_before[atm], known_before) if atm in lists_before else {}
        after = oracle_offenders(atm, lists_after[atm], known_after)
        gained = sorted(f"{kind} {link!r}" for (kind, link), n in after.items() if n > before.get((kind, link), 0))
        if gained:
            worse.append(f"{atm}: composes_with gained " + ", ".join(gained))
    introduced = list(nongate) + worse
    return "refused; the change would leave the registry invalid: " + "; ".join(introduced[:5]) if introduced else None


class WorkableItemsTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="helix-wi-test-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.db = wi.connect(self.root / "workable_items.db")
        self.addCleanup(self.db.close)

    def add(self, **overrides) -> str:
        return wi.add_item(self.db, new_item_args(**overrides))

    def errors_containing(self, needle: str) -> list[str]:
        return [error for error in wi.validate(self.db) if needle in error]

    # --- schema and happy path ------------------------------------------------

    def test_schema_and_valid_item(self):
        tables = {row[0] for row in self.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for name in ("items", "item_history", "operator_block_details", "reopen_details", "obsolete_details", "meta"):
            self.assertIn(name, tables)
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(self.db.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")
        self.assertEqual(wi.validate(self.db), [])
        atm = self.add()
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["status"], item["current_location"]), ("Queued", "Issues"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM item_history WHERE atm_id=?", (atm,)).fetchone()[0], 1)

    def test_add_allocates_monotonic_identifier(self):
        allocated = [self.add() for _ in range(3)]
        self.assertEqual(allocated, [f"{KEY}-001", f"{KEY}-002", f"{KEY}-003"])
        self.assertEqual(wi.validate(self.db), [])
        # Identifiers are allocated from the maximum ever issued, so a later item
        # cannot reuse one; deleting a row is instead surfaced as a gap, because a
        # silently removed identifier would look like a renumbered registry.
        self.db.execute(f"DELETE FROM item_history WHERE atm_id='{KEY}-002'")
        self.db.execute(f"DELETE FROM items WHERE atm_id='{KEY}-002'")
        self.refresh_hash()  # fixture edits are raw SQL; the hash gate is covered by its own test
        gaps = wi.validate(self.db)
        self.assertEqual(len(gaps), 1)
        self.assertIn(f"{KEY} allocation contains gaps", gaps[0])
        self.assertIn(f"{KEY}-002", gaps[0], "the error must name the missing identifier")
        self.assertEqual(wi.add_item(self.db, new_item_args(title="Reallocated")), f"{KEY}-004")
        self.db.execute(f"INSERT INTO items(atm_id,type,status,severity,title,description,affected_scope,reproduction,acceptance,created_at,last_modified,current_location,forensic_anchor,closure_criteria,composes_with,evidence_path,created_by,assigned_to,reopens_count) VALUES('{KEY}-002','Task','Queued','High','Restored',?,?,?,?,?,?,'Issues','tests','Acceptance','[]','','AI','Operator',0)",
                        (LONG, "Scope of the restored row.", "Reinsert the row.", "Acceptance condition.", "2026-10-29T00:00:00Z", "2026-10-29T00:00:00Z"))
        self.db.execute(f"INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES('{KEY}-002','Opened','AI','2026-10-29','new-work-item','')")
        self.refresh_hash()
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))

    def test_concurrent_writers_preserve_unique_ids(self):
        def allocate(_):
            connection = wi.connect(self.root / "workable_items.db")
            try:
                return wi.add_item(connection, new_item_args(title="Concurrent allocation"))
            finally:
                connection.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            allocated = list(pool.map(allocate, range(16)))
        self.assertEqual(len(set(allocated)), 16, f"duplicate identifiers issued: {allocated}")
        self.assertEqual(sorted(int(a.split("-")[1]) for a in allocated), list(range(1, 17)))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))

    # --- fail-closed validation ----------------------------------------------

    def test_invalid_status_type_and_location_fail_closed(self):
        atm = self.add()
        for column, value, needle in (
            ("status", "Pending", "invalid status"),
            ("type", "Story", "invalid type"),
            ("severity", "Blocker", "invalid severity"),
            ("current_location", "Fixed", "status/location mismatch"),
            ("description", "too short", "description is not comprehensive"),
            ("affected_scope", "   ", "missing affected_scope"),
        ):
            self.db.execute(f"UPDATE items SET {column}=? WHERE atm_id=?", (value, atm))
            self.assertTrue(self.errors_containing(needle), f"{column}={value!r} accepted by validate()")
            self.db.execute(f"UPDATE items SET {column}=? WHERE atm_id=?",
                            ({"status": "Queued", "type": "Task", "severity": "High",
                              "current_location": "Issues", "description": LONG, "affected_scope": "Scope."}[column], atm))
        self.refresh_hash()
        self.assertEqual(wi.validate(self.db), [])
        # The CHECK constraint, not only validate(), rejects an impossible location.
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE items SET current_location='Maybe' WHERE atm_id=?", (atm,))
        self.db.execute("UPDATE items SET current_location='Issues' WHERE atm_id=?", (atm,))

    def test_type_aware_closure_vocabulary(self):
        # Closure wording is derived from type; a Bug closed as "Implemented" is a
        # vocabulary error even though "Implemented" is itself a terminal status.
        bug, feature, task = self.add(type="Bug"), self.add(type="Feature"), self.add(type="Task")
        for atm, alias, expected in ((bug, "fixed", "Fixed (→ Fixed.md)"),
                                     (feature, "implemented", "Implemented (→ Fixed.md)"),
                                     (task, "completed", "Completed (→ Fixed.md)")):
            with self.assertRaises(ValueError):
                wi.close_item(self.db, ns(atm_id=atm, status="completed" if alias != "completed" else "fixed",
                                          evidence="evidence/campaign-2026-11-20/core", actor="AI", reason="verified"))
            wi.close_item(self.db, ns(atm_id=atm, status=alias, evidence="evidence/campaign-2026-11-20/core",
                                      actor="AI", reason="verified"))
            self.assertEqual(wi.require_item(self.db, atm)["status"], expected)
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("UPDATE items SET status='Fixed (→ Fixed.md)' WHERE atm_id=?", (feature,))
        self.assertTrue(any("closure vocabulary" in error for error in wi.validate(self.db)),
                        "a Feature carrying the Bug closure word must be reported")
        self.db.execute("UPDATE items SET status='Implemented (→ Fixed.md)' WHERE atm_id=?", (feature,))
        self.assertEqual(wi.validate(self.db), [])
        # A terminal item with no evidence is an unsupported claim.
        self.db.execute("UPDATE items SET evidence_path='' WHERE atm_id=?", (task,))
        self.assertTrue(self.errors_containing("terminal item lacks evidence"))

    # --- lifecycle -------------------------------------------------------------

    def test_close_reopen_and_update_lifecycle(self):
        atm = self.add(type="Bug")
        with self.assertRaises(ValueError):
            wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="   ", actor="AI", reason="verified"))
        with self.assertRaises(ValueError):
            wi.reopen_item(self.db, ns(atm_id=atm, evidence="", actor="AI", reason="needle reproduced"))
        wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence/campaign-2026-11-20/core",
                                  actor="AI", reason="verified by mutation gate"))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["status"], item["current_location"]), ("Fixed (→ Fixed.md)", "Fixed"))
        wi.reopen_item(self.db, ns(atm_id=atm, evidence="evidence/campaign-2026-11-20/pool-needles/README.md",
                                   actor="AI", reason="test-with-no-detection-power shipped the wrong claim"))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["status"], item["current_location"], item["reopens_count"]), ("Reopened", "Issues", 1))
        reopen = self.db.execute("SELECT * FROM reopen_details WHERE atm_id=?", (atm,)).fetchone()
        self.assertEqual(reopen["actor"], "AI")
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        # Reopening without attribution is the state validate() must refuse.
        self.db.execute("DELETE FROM reopen_details WHERE atm_id=?", (atm,))
        self.assertTrue(self.errors_containing("incomplete reopen attribution"))
        self.db.execute("INSERT INTO reopen_details(atm_id,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?)",
                        (atm, "AI", "2026-11-20", "restored for the next assertion", "evidence/x"))
        self.refresh_hash()  # raw-SQL fixture; writers refuse unrefreshed (tampered) content
        wi.update_item(self.db, ns(atm_id=atm, title="Revised title", description=None, scope=None,
                                   reproduction=None, acceptance="Revised acceptance condition.", severity=None,
                                   actor="AI", reason="wording",
                                   evidence="evidence/campaign-2026-11-20/lock-scope/summary.md"))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["title"], item["acceptance"], item["closure_criteria"]),
                         ("Revised title", "Revised acceptance condition.", "Revised acceptance condition."))
        with self.assertRaises(ValueError):
            wi.update_item(self.db, ns(atm_id=atm, title=None, description=None, scope=None, reproduction=None,
                                       acceptance=None, severity=None, actor="AI", reason="nothing to do", evidence=""))
        events = [row[0] for row in self.db.execute("SELECT event_type FROM item_history WHERE atm_id=? ORDER BY sequence", (atm,))]
        self.assertEqual(events, ["Opened", "Fixed", "Reopened", "Updated"])
        # A progress event has to name the artifact that justifies it, or the
        # history is a diary entry instead of a pointer.
        updated = self.db.execute(
            "SELECT reason, evidence_path FROM item_history WHERE atm_id=? AND event_type='Updated'", (atm,)
        ).fetchone()
        self.assertEqual(updated["reason"], "wording")
        self.assertEqual(updated["evidence_path"], "evidence/campaign-2026-11-20/lock-scope/summary.md")
        self.assertEqual(self.db.execute("SELECT count(*) FROM item_history WHERE atm_id=? AND event_type='Reopened'", (atm,)).fetchone()[0],
                         item["reopens_count"])

    # --- status transitions (start / pause) -------------------------------------

    def transition(self, atm, target, **overrides):
        base = dict(atm_id=atm, target=target, actor="AI", reason="work under way 2026-11-23", evidence="evidence/evidence.txt")
        base.update(overrides)
        return wi.transition_item(self.db, ns(**base))

    def use_evidence_root(self):
        (self.root / "evidence").mkdir(exist_ok=True)
        (self.root / "evidence" / "evidence.txt").write_text("proof\n")
        original = wi.EVIDENCE_ROOT
        wi.EVIDENCE_ROOT = self.root
        self.addCleanup(setattr, wi, "EVIDENCE_ROOT", original)

    def snapshot(self):
        return (wi.integrity(self.db), self.db.execute("SELECT count(*) FROM item_history").fetchone()[0])

    def test_start_pause_and_restart_record_history(self):
        self.use_evidence_root()
        atm = self.add()
        self.assertEqual(self.transition(atm, "In progress"), ("Queued", "In progress"))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["status"], item["current_location"]), ("In progress", "Issues"))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        self.assertEqual(self.transition(atm, "Queued", reason="paused for a dependency"), ("In progress", "Queued"))
        self.assertEqual(self.transition(atm, "In progress"), ("Queued", "In progress"))
        rows = self.db.execute("SELECT event_type,actor,on_date,reason,evidence_path FROM item_history WHERE atm_id=? ORDER BY sequence", (atm,)).fetchall()
        self.assertEqual([r["event_type"] for r in rows], ["Opened", "Started", "Paused", "Started"])
        self.assertEqual((rows[1]["actor"], rows[1]["reason"], rows[1]["evidence_path"]), ("AI", "work under way 2026-11-23", "evidence/evidence.txt"))
        self.assertRegex(rows[1]["on_date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(rows[2]["reason"], "paused for a dependency")

    def test_reopened_item_can_resume_work(self):
        self.use_evidence_root()
        atm = self.add(type="Bug")
        wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="verified"))
        wi.reopen_item(self.db, ns(atm_id=atm, evidence="evidence/evidence.txt", actor="AI", reason="test-failed"))
        self.assertEqual(self.transition(atm, "In progress"), ("Reopened", "In progress"))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["status"], item["reopens_count"]), ("In progress", 1))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))

    def test_illegal_transitions_are_refused_without_side_effects(self):
        self.use_evidence_root()
        queued = self.add()
        closed = self.add(type="Bug")
        wi.close_item(self.db, ns(atm_id=closed, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="verified"))
        blocked = self.add()
        wi.block_item(self.db, ns(atm_id=blocked, what="Blocked", why="Attempted: all paths, recorded.", unblock="Device", who="Operator"))
        cases = [(closed, "In progress"), (closed, "Queued"), (queued, "Queued"), (queued, "Fixed (→ Fixed.md)"),
                 (queued, "Ready for testing"), (blocked, "In progress"), (blocked, "Queued"), ("HRD-999", "In progress")]
        for atm, target in cases:
            before = self.snapshot()
            with self.assertRaises(ValueError, msg=f"{atm}->{target} accepted"):
                self.transition(atm, target)
            self.assertEqual(self.snapshot(), before, f"{atm}->{target} left a trace")
        self.assertEqual(wi.require_item(self.db, closed)["status"], "Fixed (→ Fixed.md)")
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))

    def test_transition_requires_reason_and_existing_evidence(self):
        self.use_evidence_root()
        atm = self.add()
        before = self.snapshot()
        for overrides in ({"reason": "  "}, {"evidence": ""}, {"evidence": " ; "}, {"evidence": "no/such/artifact.txt"},
                          {"evidence": "evidence/evidence.txt; no/such/artifact.txt"}):
            with self.assertRaises(ValueError, msg=str(overrides)):
                self.transition(atm, "In progress", **overrides)
        self.assertEqual(self.snapshot(), before)

    def test_transition_is_atomic_under_injected_failure(self):
        self.use_evidence_root()
        atm = self.add()
        before = self.snapshot()
        original = wi.update_meta
        def boom(*_a, **_k):
            raise RuntimeError("injected failure after the history write")
        wi.update_meta = boom
        try:
            with self.assertRaises(RuntimeError):
                self.transition(atm, "In progress")
        finally:
            wi.update_meta = original
        self.assertEqual(wi.require_item(self.db, atm)["status"], "Queued")
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.db.in_transaction)
        self.transition(atm, "In progress")

    def test_transition_integrity_hash_and_export_parity(self):
        self.use_evidence_root()
        atm = self.add()
        self.transition(atm, "In progress")
        stored = {r["key"]: r["value"] for r in self.db.execute("SELECT key,value FROM meta")}
        self.assertEqual(stored["integrity_hash"], wi.integrity(self.db))
        self.assertEqual(stored["last_sync_direction"], "start")
        wi.export(self.db, self.docs, include_pdf=False)
        for name in ("Issues.md", "Issues.html", "Issues_Summary.md", "Issues_Summary.html"):
            self.assertIn("In progress", (self.docs / name).read_text(encoding="utf-8"), name)
        self.assertIn("Started by AI: work under way 2026-11-23; evidence: evidence/evidence.txt", (self.docs / "Issues.md").read_text(encoding="utf-8"))
        self.assertEqual(wi.diff(self.db, self.docs), [])
        recovered = wi.connect(self.root / "recovered.db")
        self.addCleanup(recovered.close)
        self.assertEqual(wi.import_markdown(recovered, self.docs), 1)
        self.assertEqual(wi.require_item(recovered, atm)["status"], "In progress")
        self.assertEqual(wi.integrity(recovered), wi.integrity(self.db))

    def test_start_pause_cli_exit_codes(self):
        import subprocess, sys
        self.use_evidence_root()
        atm = self.add()
        self.db.close()
        script = str(ROOT / "scripts" / "workable_items.py")
        base = [sys.executable, script, "--db", str(self.root / "workable_items.db")]
        common = ["--actor", "AI", "--reason", "work under way", "--evidence", "evidence/workable-items"]
        bad = subprocess.run(base + ["start", "HRD-999", *common], text=True, capture_output=True)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("error:", bad.stderr)
        self.assertNotIn("Traceback", bad.stderr)
        ok = subprocess.run(base + ["start", atm, *common], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["lifecycle"], "In progress")
        again = subprocess.run(base + ["start", atm, *common], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(again.returncode, 2)
        self.assertIn("illegal transition", again.stderr)
        self.db = wi.connect(self.root / "workable_items.db")

    # --- review findings: evidence confinement, history forgery, hash gate, mutants ----

    def use_confined_root(self):
        """EVIDENCE_ROOT is a `repo` subdirectory so files beside it are demonstrably outside."""
        repo = self.root / "repo"
        (repo / "evidence" / "dir").mkdir(parents=True)
        (repo / "evidence" / "a.txt").write_text("proof\n")
        (repo / "evidence" / "dir" / "b.log").write_text("x\n")
        (repo / "scripts").mkdir()
        (repo / "docs").mkdir()
        (self.root / "outside.txt").write_text("secret\n")
        original = wi.EVIDENCE_ROOT
        wi.EVIDENCE_ROOT = repo
        self.addCleanup(setattr, wi, "EVIDENCE_ROOT", original)
        return repo

    def test_transition_evidence_is_confined_to_the_evidence_tree(self):
        repo = self.use_confined_root()
        os_mkfifo = __import__("os").mkfifo
        os_mkfifo(repo / "evidence" / "fifo")
        (repo / "evidence" / "link_out").symlink_to(self.root / "outside.txt")
        (repo / "evidence" / "link_etc").symlink_to("/etc/passwd")
        (repo / "evidence" / "link_code").symlink_to(repo / "scripts")
        (repo / "evidence" / "link_in").symlink_to(repo / "evidence" / "a.txt")
        atm = self.add()
        before = self.snapshot()
        for bad in ("/etc/passwd", str(self.root / "outside.txt"), str(repo / "evidence" / "a.txt"),
                    "../outside.txt", "../../etc/passwd", "evidence/../../outside.txt", "link_out",
                    "evidence/link_out", "evidence/link_etc", "evidence/link_code",
                    ".", "./", "", "docs/..", "docs", "scripts", "scripts/", "evidence", "evidence/", "evidence/..",
                    "evidence/fifo", "evidence/a.txt; ../outside.txt"):
            with self.assertRaises(ValueError, msg=f"{bad!r} accepted"):
                self.transition(atm, "In progress", evidence=bad)
            self.assertEqual(self.snapshot(), before, f"{bad!r} left a trace")
        # Files and directories under evidence/ are fine, and are stored normalised.
        self.transition(atm, "In progress", evidence="./evidence//a.txt; evidence/dir/; evidence/link_in; evidence/dir/../a.txt")
        stored = self.db.execute("SELECT evidence_path FROM item_history WHERE event_type='Started'").fetchone()[0]
        self.assertEqual(stored, "evidence/a.txt; evidence/dir; evidence/link_in; evidence/a.txt")

    def test_history_fields_refuse_control_characters(self):
        self.use_evidence_root()
        atm = self.add(type="Bug")
        before = self.snapshot()
        forged = "ok\n- 2026-01-01 — Reopened by User: forged; evidence: x"
        for field in ("reason", "actor", "evidence"):
            for bad in ("a\nb", "a\rb", "a\x00b", "a\x1bb", "a\u2028b"):
                kw = {field: bad}
                if field == "evidence":
                    kw = {"evidence": "evidence.txt"}   # evidence also checked for existence; control chars must fail first
                    kw["evidence"] = "evidence/evidence.txt;" + bad
                with self.assertRaises(ValueError, msg=f"transition {field}={bad!r}"):
                    self.transition(atm, "In progress", **kw)
        update = dict(atm_id=atm, title=None, description=None, scope=None, reproduction=None, acceptance=None,
                      severity=None, actor="AI", reason="wording", evidence="")
        for field in ("reason", "actor", "evidence"):
            with self.assertRaises(ValueError, msg=f"update {field}"):
                wi.update_item(self.db, ns(**{**update, "title": "New title", field: forged}))
        with self.assertRaises(ValueError):
            wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence.txt\n## [HRD-999]", actor="AI", reason="r"))
        with self.assertRaises(ValueError):
            wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason=forged))
        with self.assertRaises(ValueError):
            wi.reopen_item(self.db, ns(atm_id=atm, evidence="evidence/evidence.txt", actor="AI", reason=forged))
        with self.assertRaises(ValueError):
            wi.reopen_item(self.db, ns(atm_id=atm, evidence=forged, actor="AI", reason="test-failed"))
        self.assertEqual(self.snapshot(), before)

    def test_forged_history_cannot_survive_export_and_import(self):
        # Even if a hostile row reaches item_history (raw SQL), export must neutralise
        # line breaks so import_markdown cannot mint events or phantom items from it.
        atm = self.add()
        forged = f"x\n- 2026-01-01 — Reopened by User: forged; evidence: e\n\n## [{KEY}-999] Phantom"
        self.db.execute("INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?,?)",
                        (atm, "Updated", "AI", "2026-11-23", forged, "e\r\n## [HRD-998] Phantom"))
        self.refresh_hash()  # hostile row that was also rehashed
        wi.export(self.db, self.docs, include_pdf=False)
        recovered = wi.connect(self.root / "recovered.db")
        self.addCleanup(recovered.close)
        # The planted event carries the field-boundary token, so the import gate refuses it outright.
        with self.assertRaises(ValueError):
            wi.import_markdown(recovered, self.docs)
        self.assertEqual(wi.items(recovered), [])
        self.assertEqual(recovered.execute("SELECT count(*) FROM item_history WHERE event_type='Reopened'").fetchone()[0], 0)
        for line in wi.history_lines(self.db, atm):
            self.assertNotRegex(line, r"[\r\n\x00-\x08\x0b-\x1f\u2028\u2029]")

    def refresh_hash(self):
        wi.update_meta(self.db, "test-fixture")

    def test_validate_detects_tampering_via_integrity_hash(self):
        atm = self.add()
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("UPDATE items SET title=? WHERE atm_id=?", ("Registry behaviour under tesT", atm))  # one-byte flip
        self.assertTrue(self.errors_containing("integrity"), "text-field flip passed validate()")
        self.db.execute("UPDATE items SET title=? WHERE atm_id=?", ("Registry behaviour under test", atm))
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("UPDATE item_history SET reason='forged' WHERE atm_id=?", (atm,))
        self.assertTrue(self.errors_containing("integrity"), "item_history edit passed validate()")
        self.refresh_hash()
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("DELETE FROM meta WHERE key='integrity_hash'")
        self.assertTrue(self.errors_containing("integrity"), "missing hash passed validate()")

    def test_every_legitimate_writer_keeps_the_hash_valid(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        b = self.add()
        self.assertEqual(wi.validate(self.db), [])
        self.transition(a, "In progress")
        self.assertEqual(wi.validate(self.db), [])
        wi.update_item(self.db, ns(atm_id=a, title="Another title", description=None, scope=None, reproduction=None,
                                   acceptance=None, severity=None, actor="AI", reason="r", evidence=""))
        wi.close_item(self.db, ns(atm_id=a, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="v"))
        wi.reopen_item(self.db, ns(atm_id=a, evidence="evidence/evidence.txt", actor="User", reason="test-failed"))
        wi.block_item(self.db, ns(atm_id=b, what="W", why="Attempted: everything.", unblock="U", who="Operator"))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        wi.export(self.db, self.docs, include_pdf=False)
        recovered = wi.connect(self.root / "recovered.db")
        self.addCleanup(recovered.close)
        wi.import_markdown(recovered, self.docs)
        self.assertEqual(wi.validate(recovered), [], wi.validate(recovered))

    def test_transition_records_the_supplied_actor(self):
        self.use_evidence_root()
        atm = self.add()
        self.transition(atm, "In progress", actor="User")
        self.transition(atm, "Queued", actor="AI")
        self.transition(atm, "In progress", actor="User")
        actors = [r[0] for r in self.db.execute("SELECT actor FROM item_history WHERE atm_id=? AND event_type IN ('Started','Paused') ORDER BY sequence", (atm,))]
        self.assertEqual(actors, ["User", "AI", "User"])

    def test_in_progress_has_exactly_one_exit(self):
        self.use_evidence_root()
        self.assertEqual(wi.TRANSITIONS, {"Queued": {"In progress"}, "Reopened": {"In progress"}, "In progress": {"Queued"}})
        atm = self.add()
        self.transition(atm, "In progress")
        before = self.snapshot()
        for target in ("Reopened", "Completed (→ Fixed.md)", "Fixed (→ Fixed.md)", "Implemented (→ Fixed.md)",
                       "Obsolete (→ Fixed.md)", "Operator-blocked", "In progress"):
            with self.assertRaises(ValueError, msg=f"In progress -> {target} accepted"):
                self.transition(atm, target)
        self.assertEqual(self.snapshot(), before)

    def test_transition_takes_the_write_lock_at_begin(self):
        self.use_evidence_root()
        atm = self.add()
        probe = sqlite3.connect(self.root / "workable_items.db", timeout=0, isolation_level=None)
        self.addCleanup(probe.close)
        outcomes = []

        class Spy:
            def __init__(self, inner):
                self.inner = inner
            def __getattr__(self, name):
                return getattr(self.inner, name)
            def execute(self, sql, *rest):
                result = self.inner.execute(sql, *rest)
                if sql.strip().upper().startswith("BEGIN"):
                    try:
                        probe.execute("BEGIN IMMEDIATE")
                        outcomes.append("lock-free")
                        probe.execute("ROLLBACK")
                    except sqlite3.OperationalError as exc:
                        outcomes.append(str(exc))
                return result

        wi.transition_item(Spy(self.db), ns(atm_id=atm, target="In progress", actor="AI", reason="r", evidence="evidence/evidence.txt"))
        self.assertEqual(len(outcomes), 1)
        self.assertIn("locked", outcomes[0], "BEGIN did not take the write lock")

    def test_pause_cli_end_to_end_and_locked_database_exit(self):
        import os, subprocess, sys
        self.use_evidence_root()
        atm = self.add()
        self.db.close()
        script = str(ROOT / "scripts" / "workable_items.py")
        dbpath = str(self.root / "workable_items.db")
        base = [sys.executable, script, "--db", dbpath]
        common = ["--actor", "User", "--reason", "cli", "--evidence", "evidence/workable-items"]
        paused_early = subprocess.run(base + ["pause", atm, *common], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(paused_early.returncode, 2, "pause of a Queued item must be refused")
        self.assertIn("illegal transition", paused_early.stderr)
        self.assertEqual(subprocess.run(base + ["start", atm, *common], text=True, capture_output=True, cwd=ROOT).returncode, 0)
        paused = subprocess.run(base + ["pause", atm, *common], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(paused.returncode, 0, paused.stderr)
        self.assertEqual(json.loads(paused.stdout), {"status": "PASS", "atm_id": atm, "from": "In progress", "lifecycle": "Queued"})
        db = wi.connect(Path(dbpath))
        rows = db.execute("SELECT event_type,actor FROM item_history WHERE atm_id=? ORDER BY sequence", (atm,)).fetchall()
        self.assertEqual([(r[0], r[1]) for r in rows], [("Opened", "AI"), ("Started", "User"), ("Paused", "User")])
        db.close()
        # A held write lock must end in a clean exit 2, not a traceback.
        holder = sqlite3.connect(dbpath, timeout=0, isolation_level=None)
        holder.execute("BEGIN IMMEDIATE")
        try:
            env = {**os.environ, "HELIX_WORKABLE_ITEMS_BUSY_MS": "200"}
            locked = subprocess.run(base + ["start", atm, *common], text=True, capture_output=True, cwd=ROOT, env=env, timeout=60)
        finally:
            holder.execute("ROLLBACK")
            holder.close()
        self.assertEqual(locked.returncode, 2, locked.stdout + locked.stderr)
        self.assertIn("locked", locked.stderr)
        self.assertNotIn("Traceback", locked.stderr)
        self.db = wi.connect(Path(dbpath))

    # --- second review round: free-text forgery, tamper-before-write, read snapshot ----

    def free_text_args(self, **over):
        return new_item_args(**over)

    def test_free_text_fields_refuse_line_breaks_and_invisible_controls(self):
        for field in ("title", "description", "scope", "reproduction", "acceptance", "anchor", "created_by", "assigned_to"):
            for bad in ("a\nb", "a\rb", "a\x0bb", "a\x0cb", "a\x85b", "a\x7fb", "a\u202eb", "a\u2066b",
                        "a\u200bb", "a\ufeffb", "a\u2060b", "a\u00adb", "a\u2028b"):
                with self.assertRaises(ValueError, msg=f"add {field}={bad!r}"):
                    wi.add_item(self.db, new_item_args(**{field: LONG + bad if field == "description" else bad}))
        self.assertEqual(wi.items(self.db), [])
        atm = self.add()
        before = self.snapshot()
        for field in ("title", "description", "scope", "reproduction", "acceptance"):
            with self.assertRaises(ValueError, msg=f"update {field}"):
                wi.update_item(self.db, ns(**{**dict(atm_id=atm, title=None, description=None, scope=None, reproduction=None,
                                           acceptance=None, severity=None, actor="AI", reason="r", evidence=""),
                                           field: "x\n\n## [HRD-900] Phantom"}))
        for field in ("what", "why", "unblock", "who"):
            args = dict(atm_id=atm, what="W", why="Attempted: all.", unblock="U", who="Op")
            args[field] = args[field] + "\n## [HRD-901] Phantom"
            with self.assertRaises(ValueError, msg=f"block {field}"):
                wi.block_item(self.db, ns(**args))
        self.assertEqual(self.snapshot(), before)

    def test_history_fields_refuse_bidi_zero_width_and_exotic_controls(self):
        self.use_evidence_root()
        atm = self.add()
        for bad in ("a\x0bb", "a\x0cb", "a\x85b", "a\x7fb", "a\u202ab", "a\u202eb", "a\u2066b", "a\u2069b",
                    "a\u200bb", "a\u200fb", "a\ufeffb", "a\u2060b", "a\u00adb"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.transition(atm, "In progress", reason=bad)
            with self.assertRaises(ValueError, msg=repr(bad)):
                wi.reopen_item(self.db, ns(atm_id=atm, evidence="evidence/evidence.txt", actor="AI", reason=bad))
        self.assertEqual(wi.CONTROL_RE.sub("", "tab\there"), "tab\there")

    def test_description_line_cannot_forge_history_through_export_and_import(self):
        # Attack 1: heading injection in a title; attack 2: a history-grammar line in a description.
        # Both are refused on entry; and even planted by raw SQL, export->import must not create them.
        atm = self.add()
        forged_line = "- 2026-01-01 — Fixed by User: forged-closure-approved; evidence: evidence/forged-proof"
        self.db.execute("UPDATE items SET description=? WHERE atm_id=?", (LONG + "\n\n" + forged_line, atm))
        self.db.execute("UPDATE items SET title=? WHERE atm_id=?", ("T\n\n## [HRD-900] Phantom item", atm))
        self.refresh_hash()
        self.assertTrue(self.errors_containing("control"), "validate accepted control characters in stored text")
        wi.export(self.db, self.docs, include_pdf=False)
        recovered = wi.connect(self.root / "recovered.db")
        self.addCleanup(recovered.close)
        wi.import_markdown(recovered, self.docs)
        self.assertEqual([i["atm_id"] for i in wi.items(recovered)], [atm])
        self.assertEqual([r[0] for r in recovered.execute("SELECT event_type FROM item_history")], ["Opened"])
        text = (self.docs / "Issues.md").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?m)^## \[HRD-900\]")
        self.assertNotRegex(text, r"(?m)^- 2026-01-01 — Fixed by User")

    def test_history_is_parsed_only_from_the_history_section(self):
        atm = self.add()
        wi.export(self.db, self.docs, include_pdf=False)
        path = self.docs / "Issues.md"
        text = path.read_text(encoding="utf-8")
        planted = "\n**Description:** " + LONG + "\n\n- 2026-01-01 — Fixed by User: forged-closure-approved; evidence: evidence/forged-proof\n"
        text = text.replace("**History:**", planted + "**History:**", 1)
        path.write_text(text, encoding="utf-8")
        parsed = wi.parse_markdown(path, "Issues")
        self.assertEqual([e["event_type"] for e in parsed[0]["_history"]], ["Opened"])

    def test_writer_refusals_end_in_error_exit_2(self):
        import subprocess, sys
        atm = self.add()
        self.db.close()
        base = [sys.executable, str(ROOT / "scripts" / "workable_items.py"), "--db", str(self.root / "workable_items.db")]
        for args in (["update", atm, "--title", "x\ny"], ["update", "HRD-999", "--title", "x"],
                     ["close", atm, "--evidence", "a\nb"], ["reopen", atm, "--actor", "AI", "--reason", "r", "--evidence", "a\nb"],
                     ["operator-block", atm, "--what", "w", "--why", "not attempted", "--unblock", "u", "--who", "w"],
                     ["close", "HRD-999", "--evidence", "evidence/x"]):
            done = subprocess.run(base + args, text=True, capture_output=True, cwd=ROOT)
            self.assertEqual(done.returncode, 2, (args, done.stderr))
            self.assertIn("error:", done.stderr)
            self.assertNotIn("Traceback", done.stderr)
        self.db = wi.connect(self.root / "workable_items.db")

    def tamper_all_writers(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        b = self.add()
        self.db.execute("UPDATE items SET title='Tampered title' WHERE atm_id=?", (a,))  # no hash refresh
        return a, b

    def test_every_writer_refuses_a_tampered_registry_before_writing(self):
        a, b = self.tamper_all_writers()
        calls = {
            "add": lambda: wi.add_item(self.db, new_item_args()),
            "update": lambda: wi.update_item(self.db, ns(atm_id=b, title="New", description=None, scope=None, reproduction=None, acceptance=None, severity=None, actor="AI", reason="r", evidence="")),
            "transition": lambda: self.transition(b, "In progress"),
            "close": lambda: wi.close_item(self.db, ns(atm_id=b, status="task" if False else None, evidence="evidence/evidence.txt", actor="AI", reason="r")),
            "reopen": lambda: wi.reopen_item(self.db, ns(atm_id=b, evidence="evidence/evidence.txt", actor="AI", reason="test-failed")),
            "block": lambda: wi.block_item(self.db, ns(atm_id=b, what="W", why="Attempted: x.", unblock="U", who="O")),
            "export": lambda: wi.export(self.db, self.docs, include_pdf=False),
            "import": lambda: (wi.export if False else wi.import_markdown)(self.db, self.docs),
        }
        wi_hash = {r[0]: r[1] for r in self.db.execute("SELECT key,value FROM meta")}["integrity_hash"]
        for name, call in calls.items():
            if name == "import":
                (self.docs / "Issues.md").write_text("## [HRD-001] x\n\n**Status:** Queued\n", encoding="utf-8")
                (self.docs / "Fixed.md").write_text("", encoding="utf-8")
            with self.assertRaises(ValueError, msg=name) as ctx:
                call()
            self.assertIn("tampered", str(ctx.exception), name)
            if name == "export":
                self.assertEqual(list(self.docs.iterdir()), [], "export wrote documents from a tampered registry")
            self.assertFalse(self.db.in_transaction, name)
            self.assertEqual({r[0]: r[1] for r in self.db.execute("SELECT key,value FROM meta")}["integrity_hash"], wi_hash, name)
        self.assertEqual(self.db.execute("SELECT count(*) FROM items").fetchone()[0], 2)

    def test_rehash_is_the_only_way_past_tampering_and_is_recorded(self):
        a, b = self.tamper_all_writers()
        with self.assertRaises(ValueError):
            wi.rehash(self.db, ns(actor="AI\n", reason="r", confirm=wi.integrity(self.db), dry_run=False))
        before = self.db.execute("SELECT value FROM meta WHERE key='integrity_hash'").fetchone()[0]
        out = self.rehash(reason="reviewed manual SQL fix of HRD-001 title")
        self.assertEqual(out["previous"], before)
        self.assertEqual(out["new"], wi.integrity(self.db))
        self.assertEqual(wi.validate(self.db), [])
        meta = {r[0]: r[1] for r in self.db.execute("SELECT key,value FROM meta")}
        self.assertEqual(meta["last_sync_direction"], "rehash")
        self.assertIn("reviewed manual SQL fix", meta["rehash_log"])
        self.assertIn("User", meta["rehash_log"])
        self.add()  # writers work again
        # rehash must not bless structurally invalid content.
        self.db.execute("UPDATE items SET status='Pending' WHERE atm_id=?", (a,))
        with self.assertRaises(ValueError):
            self.rehash(reason="try to bless an invalid status")

    def test_rehash_cli(self):
        import subprocess, sys
        a, b = self.tamper_all_writers()
        self.db.close()
        base = [sys.executable, str(ROOT / "scripts" / "workable_items.py"), "--db", str(self.root / "workable_items.db")]
        bad = subprocess.run(base + ["validate"], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(bad.returncode, 1)
        blocked = subprocess.run(base + ["start", a, "--actor", "AI", "--reason", "r", "--evidence", "evidence/workable-items"], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("tampered", blocked.stderr)
        dry = subprocess.run(base + ["rehash", "--actor", "User", "--reason", "reviewed", "--dry-run"], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        candidate = json.loads(dry.stdout)["candidate"]
        refused = subprocess.run(base + ["rehash", "--actor", "User", "--reason", "reviewed"], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(refused.returncode, 2)
        ok = subprocess.run(base + ["rehash", "--actor", "User", "--reason", "reviewed", "--confirm", candidate], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["status"], "PASS")
        self.assertEqual(subprocess.run(base + ["validate"], text=True, capture_output=True, cwd=ROOT).returncode, 0)
        self.db = wi.connect(self.root / "workable_items.db")

    def test_integrity_covers_every_detail_and_sync_table(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        b = self.add()
        wi.close_item(self.db, ns(atm_id=a, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="v"))
        wi.reopen_item(self.db, ns(atm_id=a, evidence="evidence/evidence.txt", actor="AI", reason="test-failed"))
        wi.block_item(self.db, ns(atm_id=b, what="W", why="Attempted: x.", unblock="U", who="O"))
        self.db.execute("INSERT INTO obsolete_details(atm_id,since,reason,superseding_item,triple_check_evidence) VALUES(?,?,?,?,?)", (a, "2026-01-01", "r", "", "e"))
        self.db.execute("INSERT INTO firebase_metadata(atm_id,payload) VALUES(?,?)", (a, "{}"))
        self.db.execute("INSERT INTO sync_outbox(atm_id,revision,payload_hash,state,updated_at) VALUES(?,?,?,?,?)", (a, 1, "h", "pending", "2026-01-01T00:00:00Z"))
        self.refresh_hash()
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        for sql in ("UPDATE reopen_details SET reason='forged' ", "UPDATE operator_block_details SET who='forged' ",
                    "UPDATE obsolete_details SET reason='forged' ", "UPDATE firebase_metadata SET payload='{\"x\":1}' ",
                    "UPDATE sync_outbox SET state='pushed' "):
            snap = self.db.execute("SELECT value FROM meta WHERE key='integrity_hash'").fetchone()[0]
            self.db.execute("SAVEPOINT t")
            self.db.execute(sql)
            self.assertTrue(self.errors_containing("integrity"), sql)
            self.db.execute("ROLLBACK TO t")
            self.db.execute("RELEASE t")
            self.assertEqual(wi.validate(self.db), [], sql)

    def test_validate_reads_hash_and_content_in_one_snapshot(self):
        self.add()
        other = wi.connect(self.root / "workable_items.db")
        self.addCleanup(other.close)
        fired = []

        class Spy:
            def __init__(self, inner):
                self.inner = inner
            def __getattr__(self, name):
                return getattr(self.inner, name)
            def execute(self, sql, *rest):
                if sql.startswith("SELECT * FROM items") and not fired:
                    fired.append(1)
                    wi.add_item(other, new_item_args(title="Concurrent legitimate write"))
                return self.inner.execute(sql, *rest)

        self.assertEqual(wi.validate(Spy(self.db)), [])
        self.assertEqual(fired, [1])
        self.assertFalse(self.db.in_transaction, "validate left its read transaction open")

    def test_update_is_validated_immediately_after_each_writer(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        steps = [
            lambda: wi.update_item(self.db, ns(atm_id=a, title="Another title", description=None, scope=None, reproduction=None, acceptance=None, severity=None, actor="AI", reason="r", evidence="")),
            lambda: self.transition(a, "In progress"),
            lambda: self.transition(a, "Queued"),
            lambda: wi.close_item(self.db, ns(atm_id=a, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="v")),
            lambda: wi.reopen_item(self.db, ns(atm_id=a, evidence="evidence/evidence.txt", actor="User", reason="test-failed")),
            lambda: wi.block_item(self.db, ns(atm_id=a, what="W", why="Attempted: x.", unblock="U", who="O")),
            lambda: wi.export(self.db, self.docs, include_pdf=False),
        ]
        for n, step in enumerate(steps):
            step()
            self.assertEqual(wi.validate(self.db), [], f"step {n}")

    def upd(self, atm, **kw):
        base = dict(atm_id=atm, title=None, description=None, scope=None, reproduction=None, acceptance=None,
                    severity=None, actor="AI", reason="r", evidence="")
        base.update(kw)
        return wi.update_item(self.db, ns(**base))

    def test_update_created_by_uses_the_closed_vocabulary(self):
        atm = self.add()
        self.upd(atm, created_by="User")
        self.assertEqual(wi.require_item(self.db, atm)["created_by"], "User")
        for bad in ("User work-item request", "Reviewer", ""):
            with self.assertRaises(ValueError, msg=bad):
                self.upd(atm, created_by=bad)
        self.assertEqual(wi.require_item(self.db, atm)["created_by"], "User")
        self.assertEqual(wi.validate(self.db), [])

    def test_validate_flags_created_by_outside_the_vocabulary(self):
        atm = self.add()
        self.db.execute("UPDATE items SET created_by=? WHERE atm_id=?", ("User work-item request", atm))
        self.refresh_hash()
        self.assertTrue(self.errors_containing("created_by is not in the vocabulary"), wi.validate(self.db))

    def test_update_composes_with_requires_existing_item_ids(self):
        a, b = self.add(), self.add()
        c = self.add()
        self.upd(a, composes_with=f"{b}, {c}")
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [b, c])
        for bad in (f"{KEY}-999", "core/formats", f"{b},{b}", f"{a}", f"{b},{KEY}-999", f"{b},{c},{b}"):
            with self.assertRaises(ValueError, msg=bad):
                self.upd(a, composes_with=bad)
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [b, c])
        self.upd(a, composes_with="")
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [])
        self.assertEqual(wi.validate(self.db), [])
        wi.export(self.db, self.docs, include_pdf=False)
        self.assertEqual(wi.diff(self.db, self.docs), [])

    def run_cli(self, *argv):
        import subprocess, sys
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "workable_items.py"), "--db", str(self.root / "workable_items.db"), *argv],
                              capture_output=True, text=True, timeout=60)

    def test_update_cli_end_to_end_for_created_by_and_composes_with(self):
        a, b = self.add(), self.add()
        ok = self.run_cli("update", a, "--created-by", "User", "--composes-with", b)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(self.run_cli("update", a, "--created-by", "Reviewer").returncode != 0, True)
        self.assertNotEqual(self.run_cli("update", a, "--composes-with", f"{b},{KEY}-999").returncode, 0)
        self.assertNotEqual(self.run_cli("update", a, "--composes-with", f"{b},{a},{b}").returncode, 0)
        self.assertEqual(self.run_cli("validate").returncode, 0)
        check = wi.connect(self.root / "workable_items.db")
        self.addCleanup(check.close)
        item = wi.require_item(check, a)
        self.assertEqual((item["created_by"], item["composes_with"]), ("User", [b]))

    def test_add_cli_refuses_created_by_outside_the_vocabulary(self):
        base = ("add", "Task", "Low", "--title", "T", "--description", LONG, "--scope", "S", "--reproduction", "R", "--acceptance", "A")
        bad = self.run_cli(*base, "--created-by", "User work-item request")
        self.assertEqual(bad.returncode, 2)
        self.assertIn("invalid choice", bad.stderr)
        self.assertEqual(self.run_cli(*base, "--created-by", "AI").returncode, 0)

    def test_validate_flags_bad_created_by_on_a_closed_item(self):
        self.use_evidence_root()
        atm = self.add()
        wi.close_item(self.db, ns(atm_id=atm, status="completed", evidence="evidence/evidence.txt", actor="AI", reason="v"))
        self.db.execute("UPDATE items SET created_by=? WHERE atm_id=?", ("User work-item request", atm))
        self.refresh_hash()
        self.assertTrue(self.errors_containing("created_by is not in the vocabulary"), wi.validate(self.db))

    def test_validate_flags_composes_with_unknown_non_id_or_self(self):
        a, b = self.add(), self.add()
        for bad in ([f"{KEY}-999"], ["core/formats"], [a], [b, b]):
            self.db.execute("UPDATE items SET composes_with=? WHERE atm_id=?", (json.dumps(bad), a))
            self.refresh_hash()
            self.assertTrue(self.errors_containing("composes_with"), (bad, wi.validate(self.db)))
        self.db.execute("UPDATE items SET composes_with=? WHERE atm_id=?", (json.dumps([b]), a))
        self.refresh_hash()
        self.assertEqual(wi.validate(self.db), [])

    def set_links(self, atm, value):
        """Raw fixture edit of composes_with (any JSON), then a recorded hash refresh (an out-of-band edit)."""
        self.db.execute("UPDATE items SET composes_with=? WHERE atm_id=?", (json.dumps(value), atm))
        self.refresh_hash()

    def test_validate_composes_with_flags_closed_lowercase_and_non_first_links(self):
        # m3: the rule covers closed items, is case-exact, and checks every link, not only the first.
        a, b = self.add(), self.add()
        self.db.execute("UPDATE items SET status='Implemented (→ Fixed.md)', current_location='Fixed' WHERE atm_id=?", (a,))
        self.set_links(a, [f"{KEY}-999"])
        self.assertTrue(self.errors_containing(f"{a}: composes_with"), wi.validate(self.db))
        self.db.execute("UPDATE items SET status='Queued', current_location='Issues' WHERE atm_id=?", (a,))
        self.set_links(a, [b.lower()])
        self.assertTrue(self.errors_containing(f"{a}: composes_with"), wi.validate(self.db))
        self.set_links(a, [b, f"{KEY}-999"])
        self.assertTrue(self.errors_containing(f"{a}: composes_with"), wi.validate(self.db))
        self.set_links(a, [b])
        self.assertEqual(wi.validate(self.db), [])

    def test_validate_composes_with_reports_non_list_shapes_without_a_traceback(self):
        # m4: null, nested lists, dicts, strings and numbers are validation errors, never a crash or a silent pass.
        a, b = self.add(), self.add()
        for bad in (None, [[b]], {b: 1}, b, [2], [b, None]):
            self.set_links(a, bad)
            self.assertTrue(self.errors_containing(f"{a}: composes_with"), (bad, wi.validate(self.db)))

    def test_validate_composes_with_message_names_the_offending_links(self):
        # The message names the offending links for the reader (the writers' gate compares offender sets, see the gate matrix test).
        a, b = self.add(), self.add()
        self.set_links(a, [b, b])
        first = self.errors_containing(f"{a}: composes_with")
        self.set_links(a, [b, f"{KEY}-999", a])
        second = self.errors_containing(f"{a}: composes_with")
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertNotEqual(first, second)
        self.assertIn(f"{KEY}-999", second[0])
        self.assertIn(f"duplicate {b}", first[0])

    def test_import_md_cannot_worsen_composes_with_under_a_dirty_baseline(self):
        # m1: the registry already carries a composes_with error; an import must not add unknown or self links.
        a, b = self.add(), self.add()
        self.set_links(a, [b, b])
        text = (self.docs / "Issues.md")
        wi.export(self.db, self.docs, include_pdf=False)
        body = text.read_text()
        self.assertIn(f"**Composes with:** {b}, {b}", body)
        text.write_text(body.replace(f"**Composes with:** {b}, {b}", f"**Composes with:** {b}, {KEY}-999, {a}"))
        with self.assertRaises(ValueError) as caught:
            wi.import_markdown(self.db, self.docs, allow_overwrite=True, actor="AI", reason="probe")
        self.assertIn("refused", str(caught.exception))
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [b, b])

    def import_links(self, atm, before, after):
        """Export, edit the composes line of one open item in Issues.md, import with --allow-overwrite semantics."""
        wi.export(self.db, self.docs, include_pdf=False)
        text = self.docs / "Issues.md"
        body = text.read_text()
        start = body.index(f"[{atm}]")
        line = re.compile(r"\*\*Composes with:\*\* [^\n]*").search(body, start)
        self.assertEqual(line.group(0), "**Composes with:** " + (", ".join(before) if before else "None recorded"))
        text.write_text(body[:line.start()] + "**Composes with:** " + after + body[line.end():])
        return wi.import_markdown(self.db, self.docs, allow_overwrite=True, actor="AI", reason="probe")

    def test_import_md_refuses_growth_in_every_category_under_a_dirty_baseline(self):
        # I1/F1/N2: the class is "a worse offender set": a new duplicated id, more copies of a duplicated id,
        # a new unknown id, a self-link. Each is refused and leaves the stored links unchanged.
        a, b = self.add(), self.add()
        c = self.add()
        self.set_links(a, [b, b])
        for after in (f"{b}, {b}, {c}, {c}", f"{b}, {b}, {b}", f"{b}, {b}, {KEY}-999", f"{b}, {b}, {a}"):
            with self.assertRaises(ValueError, msg=after) as caught:
                self.import_links(a, [b, b], after)
            self.assertIn("refused", str(caught.exception), after)
            self.assertEqual(wi.require_item(self.db, a)["composes_with"], [b, b], after)

    def test_clean_registry_import_refuses_non_adjacent_duplicate_late_self_link_and_empty_link(self):
        # F2: class members of "detection by position or token", on a clean registry, through import-md,
        # which must keep exactly the list it read (no silent de-duplication) and let the validator refuse it.
        a, b, c = self.add(), self.add(), self.add()
        for after in (f"{b}, {c}, {b}", f"{b}, {a}", f"{b}, "):
            with self.assertRaises(ValueError, msg=after):
                self.import_links(a, [], after)
            self.assertEqual(wi.require_item(self.db, a)["composes_with"], [], after)

    def test_validate_composes_with_detects_each_member_of_the_position_and_token_class(self):
        # F2: non-adjacent duplicate, self-link in a later position, empty link, via the validator alone.
        a, b, c = self.add(), self.add(), self.add()
        for bad, word in (([b, c, b], "duplicate"), ([b, a], "self-link"), ([b, ""], "unknown"), ([a, b], "self-link")):
            self.set_links(a, bad)
            found = self.errors_containing(f"{a}: composes_with")
            self.assertEqual(len(found), 1, (bad, found))
            self.assertIn(word, found[0], (bad, found))

    def test_writes_that_improve_a_dirty_composes_with_are_accepted(self):
        # F1 (Q2, Q9, Q10): offender sets are compared per item and per category, so improving writes pass.
        a, b = self.add(), self.add()
        self.set_links(a, [f"{KEY}-003", f"{KEY}-999"])  # KEY-003 is the next id: a dangling link that an unrelated add resolves
        self.assertEqual(self.add(), f"{KEY}-003")
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [f"{KEY}-003", f"{KEY}-999"])
        self.set_links(a, [f"{KEY}-998", f"{KEY}-999"])
        self.import_links(a, [f"{KEY}-998", f"{KEY}-999"], f"{KEY}-999")  # partial repair by import
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [f"{KEY}-999"])
        self.upd(a, composes_with=b)  # full repair through update
        self.assertEqual(wi.require_item(self.db, a)["composes_with"], [b])
        self.assertEqual(wi.validate(self.db), [])

    # --- the commit gate: the whole scope derived from the code (HRD-138, PR 45 review round 4) -------------------

    def gate_template(self):
        """A clean six-item registry, built once per test: items 0..4 open Tasks, item 5 closed through the close
        command (its own type's closure, with evidence). validate() == [] is asserted."""
        if getattr(self, "_gate_template", None) is None:
            root = self.root / "gate-template"
            (root / "docs").mkdir(parents=True)
            db = wi.connect(root / "workable_items.db")
            self.addCleanup(db.close)
            self.db, self.docs = db, root / "docs"
            ids = [self.add() for _ in range(6)]
            wi.close_item(db, ns(atm_id=ids[5], status="completed", evidence="evidence/campaign-2026-11-20/core",
                                 actor="AI", reason="gate matrix fixture: a validly closed item"))
            closed = wi.require_item(db, ids[5])
            self.assertEqual((closed["type"], closed["status"], closed["current_location"]), ("Task", wi.CLOSED["Task"], "Fixed"))
            self.assertTrue(closed["evidence_path"].strip())
            self.assertEqual(wi.validate(db), [])
            self._gate_template = (db, ids)
        return self._gate_template

    def gate_registry(self, label):
        """A fresh copy of the template (own database and docs directory) as self.db / self.docs."""
        template, ids = self.gate_template()
        root = self.root / "gate" / label
        (root / "docs").mkdir(parents=True)
        copy = sqlite3.connect(root / "workable_items.db")
        template.backup(copy)
        copy.close()
        db = wi.connect(root / "workable_items.db")
        db.execute("PRAGMA synchronous=OFF")  # fixture speed only; the gate does not read it
        self.addCleanup(db.close)
        self.db, self.docs = db, root / "docs"
        return list(ids)

    def import_edits(self, edits, clones=None, rewrite=None):
        """Export, rewrite the composes line of the named items (and append clones of an item under new ids, in the
        file that holds the source), import. An empty list is written as 'None recorded'."""
        wi.export(self.db, self.docs, include_pdf=False)
        composes = lambda links: "**Composes with:** " + (", ".join(links) if links else "None recorded")
        for name in ("Issues.md", "Fixed.md"):
            path = self.docs / name
            body = path.read_text()
            for atm, links in edits.items():
                start = body.find(f"## [{atm}]")
                if start < 0:
                    continue
                line = re.compile(r"\*\*Composes with:\*\* [^\n]*").search(body, start)
                body = body[:line.start()] + composes(links) + body[line.end():]
            for new_id, (source, links) in (clones or {}).items():
                begin = body.find(f"## [{source}]")
                if begin < 0:
                    continue
                nxt = body.find("\n## [", begin + 1)
                section = body[begin:nxt if nxt > 0 else len(body)].rstrip("\n")
                section = section.replace(f"## [{source}]", f"## [{new_id}]", 1)
                section = re.sub(r"\*\*Composes with:\*\* [^\n]*", lambda _m: composes(links), section, count=1)
                body = body.rstrip("\n") + "\n\n" + section + "\n"
            path.write_text(rewrite(body) if rewrite else body)
        return wi.import_markdown(self.db, self.docs, allow_overwrite=True, actor="AI", reason="gate matrix")

    def run_gate_cell(self, cell):
        """Set up one cell, assert that it realises its scope, run the import writer and check the outcome."""
        label, relation, state, position, category = (cell[k] for k in ("label", "relation", "state", "position", "category"))
        ids = self.gate_registry(label)
        target_index, companions = GATE_POSITIONS[position]
        new_id = f"{KEY}-{len(ids) + 1:03d}"
        target = new_id if relation == "new" else ids[target_index]
        free = [ids[i] for i in range(6) if i != target_index and i not in companions]
        dup0, dupx, dups = free[0], free[1], free[2]
        u0, ux, us = f"{KEY}-997", "" if cell["token"] == "empty" else f"{KEY}-999", f"{KEY}-998"
        fresh = {"unknown": [ux], "duplicate": [dupx, dupx], "self-link": [target]}[category]
        shared = {"unknown": [us], "duplicate": [dups, dups]}.get(category)
        companion_links = lambda atm: shared if shared else [atm]
        # state of an existing target
        if relation != "new" and state == "closed-valid":
            wi.close_item(self.db, ns(atm_id=target, status="completed", evidence="evidence/campaign-2026-11-20/core", actor="AI", reason="gate cell"))
        elif relation != "new" and state == "closed-mismatched":
            self.db.execute("UPDATE items SET status='Implemented (→ Fixed.md)', current_location='Fixed', evidence_path='' WHERE atm_id=?", (target,))
            self.refresh_hash()
        # baseline links and the write
        kind, before, after = cell["kind"], {}, {}
        if relation == "same":
            before[target], after[target] = {
                "gain": ([u0], [u0, *(shared if cell["idrel"] == "shared" else fresh)]),
                "copy": ([dup0, dup0], [dup0, dup0, dup0]) if category == "duplicate" else ([target], [target, target]),
                "trade": ([u0], [ux]) if category == "unknown" else ([dup0, dup0], [dupx, dupx]),
                "improve": ([u0, *fresh], [u0]),
                "reorder": ([u0, dupx], [dupx, u0]),
            }[kind]
        elif relation == "other":
            after[target] = (shared if cell["idrel"] == "shared" else fresh) if cell["refused"] else [dupx]
        for index in companions:
            before[ids[index]] = companion_links(ids[index])
        if position == "sole-repaired":
            after[ids[companions[0]]] = []
        for atm, links in before.items():
            self.set_links(atm, links)
        clones = {}
        if relation == "new":
            source = ids[5] if state == "closed-valid" else next(atm for atm in free if atm != ids[5])
            links = (shared if cell["idrel"] == "shared" else fresh) if cell["refused"] else ([dupx] if kind == "valid-link" else [])
            clones[new_id] = (source, links)
        # --- preconditions: the cell realises its scope -------------------------------------------------------
        if relation != "new":
            item = wi.require_item(self.db, target)
            realised = {"open": item["status"] in wi.ACTIVE and item["current_location"] == "Issues",
                        "closed-valid": item["status"] == wi.CLOSED[item["type"]] and item["current_location"] == "Fixed" and bool(item["evidence_path"].strip()),
                        "closed-mismatched": item["status"] in wi.TERMINAL and item["status"] != wi.CLOSED[item["type"]] and not item["evidence_path"].strip()}[state]
            self.assertTrue(realised, (label, "target state", dict(item)))
        else:
            source_item = wi.require_item(self.db, clones[new_id][0])
            self.assertEqual(source_item["status"] == wi.CLOSED[source_item["type"]], state == "closed-valid", label)
        known = set(ids)
        stored = {atm: wi.require_item(self.db, atm)["composes_with"] for atm in ids}
        base_off = {atm: oracle_offenders(atm, links, known) for atm, links in stored.items()}
        base_dirty = sorted(atm for atm, found in base_off.items() if found)
        expected_base_dirty = sorted(([target] if relation == "same" else []) + [ids[i] for i in companions])
        self.assertEqual(base_dirty, expected_base_dirty, (label, "baseline dirty set"))
        errors = wi.validate(self.db)
        if not base_dirty and state != "closed-mismatched":
            self.assertEqual(errors, [], (label, "the registry is clean"))
        self.assertEqual(sorted({e.split(":")[0] for e in errors if ": composes_with" in e}), base_dirty, (label, errors))
        final = {**stored, **after, **{new: links for new, (_src, links) in clones.items()}}
        known_after = known | set(clones)
        after_off = {atm: oracle_offenders(atm, links, known_after) for atm, links in final.items()}
        dirty_after = sorted(atm for atm, found in after_off.items() if found)
        grown = {key: n for key, n in after_off.get(target, {}).items() if n > base_off.get(target, {}).get(key, 0)}
        if cell["refused"]:
            self.assertIn(target, dirty_after, label)
            where = dirty_after.index(target)
            self.assertTrue({"sole": len(dirty_after) == 1, "sole-repaired": len(dirty_after) == 1,
                             "first": where == 0 and len(dirty_after) >= 2,
                             "middle": 0 < where < len(dirty_after) - 1,
                             "last": where == len(dirty_after) - 1 and len(dirty_after) >= 2}[position], (label, dirty_after))
            if position == "sole-repaired":
                self.assertIn(ids[companions[0]], base_dirty, label)
            gained = [key for key in grown if key[0] == category]
            self.assertTrue(gained, (label, "the target gains a category offender", grown))
            if cell["idrel"] == "shared":
                self.assertTrue(all(any(key in base_off[ids[i]] for i in companions) for key in gained), (label, "shared id"))
                self.assertTrue(all(key not in base_off.get(target, {}) for key in gained), label)
            else:
                self.assertTrue(all(all(key not in base_off[atm] for atm in base_dirty if atm != target) for key in gained), (label, "fresh id"))
            if cell["token"] == "empty":
                self.assertIn(("unknown", ""), gained, label)
        else:
            self.assertEqual(grown, {}, (label, "accepted twin gains nothing"))
        # --- the write ---------------------------------------------------------------------------------------
        snapshot = {atm: wi.require_item(self.db, atm)["composes_with"] for atm in ids}
        if cell["refused"]:
            with self.assertRaises(ValueError, msg=label) as caught:
                self.import_edits(after, clones)
            message = str(caught.exception)
            self.assertTrue(message.startswith("refused; the change would leave the registry invalid: "), (label, message))
            segment = next((part for part in message.split(": ", 1)[1].split("; ") if part.startswith(f"{target}: composes_with gained ")), "")
            self.assertTrue(segment, (label, "the refusal is the gate's own, for the target", message))
            for gkind, glink in gained:
                self.assertIn(f"{gkind} {glink!r}", segment, (label, message))
            self.assertEqual({atm: wi.require_item(self.db, atm)["composes_with"] for atm in ids}, snapshot, label)
            self.assertEqual(self.db.execute("SELECT count(*) FROM items").fetchone()[0], len(ids), label)
        else:
            self.import_edits(after, clones)
            for atm, links in {**after, **{new: links for new, (_src, links) in clones.items()}}.items():
                self.assertEqual(wi.require_item(self.db, atm)["composes_with"], links, label)
            if relation == "new":
                self.assertEqual(wi.require_item(self.db, new_id)["current_location"], "Fixed" if state == "closed-valid" else "Issues", label)

    def test_commit_gate_matrix_item_scope_category_change_kind(self):
        """The commit gate's whole scope, generated from the dimensions derived from the code (commit_gate_cells):
        relation x state x position x category x token x id x change kind, every refused cell with its accepted twin
        per scope. Each cell asserts that it realises its scope before the write (target state, baseline dirty set,
        a clean registry where nothing is dirty, the target's position among the items still dirty at commit,
        fresh or shared id) and that a refusal is the gate's own message naming the target and the gained offender.
        Impossible combinations: COMMIT_GATE_IMPOSSIBLE."""
        cells = commit_gate_cells()
        self.assertEqual(len({cell["label"] for cell in cells}), len(cells))
        for cell in cells:
            with self.subTest(cell=cell["label"]):
                self.run_gate_cell(cell)

    def test_import_md_gap_fill_same_write_links_and_mismatched_created_item(self):
        """Writer wiring of three corrected round-4 claims, through import-md (round 5): import-md keeps the Markdown's
        ids, so an import that fills an allocation gap creates an item that sorts first or in the middle (claim 1); a
        link to an item the same import creates is a valid link, and its duplicate is a duplicate only (m2); a created
        item with a mismatched closure is refused by the closure rule and the refusal still names the gate's gained
        key (claim 2)."""
        prefix = "refused; the change would leave the registry invalid: "
        for hole in (0, 2):  # KEY-001: the created item sorts first; KEY-003: it sorts in the middle
            ids = self.gate_registry(f"gap-{hole}")
            gap, source = ids[hole], ids[3]
            self.db.execute("DELETE FROM item_history WHERE atm_id=?", (gap,))
            self.db.execute("DELETE FROM items WHERE atm_id=?", (gap,))
            self.refresh_hash()
            self.assertEqual(wi.validate(self.db), [f"{KEY} allocation contains gaps: missing {gap}"])
            with self.assertRaises(ValueError) as caught:
                self.import_edits({}, {gap: (source, [f"{KEY}-997"])})
            self.assertEqual(str(caught.exception), prefix + f"{gap}: composes_with gained unknown '{KEY}-997'")
            self.assertNotIn(gap, [i["atm_id"] for i in wi.items(self.db)])
            self.import_edits({}, {gap: (source, [ids[4]])})
            self.assertEqual([i["atm_id"] for i in wi.items(self.db)].index(gap), hole)
            self.assertEqual(wi.require_item(self.db, gap)["composes_with"], [ids[4]])
            self.assertEqual(wi.validate(self.db), [])
        ids = self.gate_registry("same-write")
        created = f"{KEY}-{len(ids) + 1:03d}"
        self.import_edits({ids[0]: [created]}, {created: (ids[1], [])})
        self.assertEqual(wi.require_item(self.db, ids[0])["composes_with"], [created])
        self.assertEqual(wi.validate(self.db), [])
        second = f"{KEY}-{len(ids) + 2:03d}"
        with self.assertRaises(ValueError) as caught:
            self.import_edits({ids[1]: [second, second]}, {second: (ids[2], [])})
        self.assertEqual(str(caught.exception), prefix + f"{ids[1]}: composes_with gained duplicate '{second}'")
        ids = self.gate_registry("mismatched-created")
        created = f"{KEY}-{len(ids) + 1:03d}"
        retype = lambda body: re.sub(rf"(## \[{created}\][\s\S]*?\*\*Type:\*\* )Task", r"\g<1>Bug", body)
        with self.assertRaises(ValueError) as caught:
            self.import_edits({}, {created: (ids[5], [f"{KEY}-997"])}, rewrite=retype)
        self.assertEqual(str(caught.exception), prefix + f"{created}: closure vocabulary does not match type; "
                         f"{created}: composes_with gained unknown '{KEY}-997'")
        self.assertNotIn(created, [i["atm_id"] for i in wi.items(self.db)])

    # --- the commit gate's key space (HRD-138, PR 45 review round 5; see GATE_KEY_ALPHABET) -----------------------

    def gate_key_templates(self):
        """One registry per layout (four open Tasks with ids GATE_KEY_LAYOUTS[layout]; the gap layouts allocate five
        ids and drop one through a raw edit, so their baseline carries the allocation-gap error)."""
        if getattr(self, "_gate_key_templates", None) is None:
            self._gate_key_templates = {}
            short = dict(title="Gate key", description="A short registry item description for gate cells.",
                         scope="gate", reproduction="gate", acceptance="gate", anchor="gate")
            for layout, numbers in GATE_KEY_LAYOUTS.items():
                root = self.root / f"gate-key-{layout}"
                (root / "docs").mkdir(parents=True)
                db = wi.connect(root / "workable_items.db")
                self.addCleanup(db.close)
                self.db, self.docs = db, root / "docs"
                for _ in range(max(numbers)):
                    self.add(**short)
                for hole in sorted(set(range(1, max(numbers) + 1)) - set(numbers)):
                    db.execute("DELETE FROM item_history WHERE atm_id=?", (wi.item_id(hole),))
                    db.execute("DELETE FROM items WHERE atm_id=?", (wi.item_id(hole),))
                self.refresh_hash()
                self.assertEqual(sorted(i["atm_id"] for i in wi.items(db)), [wi.item_id(n) for n in numbers])
                self._gate_key_templates[layout] = db
        return self._gate_key_templates

    @staticmethod
    def gate_key_copy(source):
        copy = sqlite3.connect(":memory:", isolation_level=None)
        copy.row_factory = sqlite3.Row
        source.backup(copy)
        copy.execute("PRAGMA foreign_keys=ON")
        return copy

    @staticmethod
    def gate_key_roles(cell):
        existing = GATE_KEY_LAYOUTS[cell["layout"]]
        if cell["new"]:
            t = {"next": 5, "gap-first": 1, "gap-middle": 3}[cell["layout"]]
            e1, c, e2, x = existing[0], existing[1], existing[2], 6
        else:
            t, e1, c, e2 = (1, 2, 3, 4) if cell["position"] == "first" else (3, 2, 1, 4)
            x = 5
        return dict(T=wi.item_id(t), C=wi.item_id(c), E1=wi.item_id(e1), E2=wi.item_id(e2), X=wi.item_id(x))

    @staticmethod
    def gate_key_set_state(db, atm, state):
        """Give an item a Type x Status with the records that status needs (closure evidence, reopen details and
        history, operator-block details), so that the only baseline errors are the mismatched closures."""
        kind, status = state
        db.execute("UPDATE items SET type=?, status=?, current_location=?, evidence_path=?, reopens_count=? WHERE atm_id=?",
                   (kind, status, "Issues" if status in wi.ACTIVE else "Fixed",
                    "evidence/campaign-2026-11-20/core" if status in wi.TERMINAL else "", int(status == "Reopened"), atm))
        if status == "Reopened":
            db.execute("INSERT INTO reopen_details(atm_id,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?)",
                       (atm, "AI", "2026-11-30", "test-failed", "evidence/campaign-2026-11-20/core"))
            db.execute("INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?,?)",
                       (atm, "Reopened", "AI", "2026-11-30", "gate key fixture", "evidence/campaign-2026-11-20/core"))
        if status == "Operator-blocked":
            db.execute("INSERT INTO operator_block_details(atm_id,what,why_exhausted_alternatives,unblock_condition,who) VALUES(?,?,?,?,?)",
                       (atm, "gate", "Attempted: gate key fixture", "gate", "Operator"))

    @staticmethod
    def gate_key_mismatched(state):
        return state[1] in wi.TERMINAL and state[1] != "Obsolete (→ Fixed.md)" and state[1] != wi.CLOSED[state[0]]

    def gate_key_ids(self, roles):
        return {"own": roles["T"], "existing": roles["E1"], "existing2": roles["E2"], "missing": f"{KEY}-997",
                "missing-shared": f"{KEY}-998", "empty": "", "created": roles["X"]}

    def run_gate_key_cells(self, cells):
        """Run every cell; return {space: [cells, refused, accepted]}. Cells sharing a baseline reuse it (built and
        validated once; the generators emit them consecutively); each cell writes on its own copy. Every cell runs
        even after a disagreement, and the test then fails with the number of disagreeing cells and the first ones,
        so that a mutant's reach is countable."""
        self._gate_key_cache = (None, None, None)
        counts, disagree = {}, []
        try:
            for cell in cells:
                try:
                    expected = self.run_gate_key_cell(cell)
                except AssertionError as error:
                    disagree.append(f'{cell["label"]}: {str(error)[:300]}')
                    continue
                tally = counts.setdefault(cell["space"], [0, 0, 0])
                tally[0] += 1
                tally[1 if expected else 2] += 1
        finally:
            if self._gate_key_cache[1] is not None:
                self._gate_key_cache[1].close()
        self.assertEqual(disagree[:10], [], f"{len(disagree)} of {len(cells)} cells disagree with the oracle")
        return counts

    def gate_key_baseline(self, cell, roles, ids):
        """The baseline registry of a cell (cached per baseline key), checked to realise its scope: the dirty set is
        the oracle's, the other errors are exactly the mismatched closures and the gap layouts' allocation gap."""
        key = (cell["layout"], cell["new"], cell["position"], cell["t"], cell["c"], cell["e"], cell["tb"], cell["cb"])
        if self._gate_key_cache[0] == key:
            return self._gate_key_cache[1], self._gate_key_cache[2]
        if self._gate_key_cache[1] is not None:
            self._gate_key_cache[1].close()
        self._gate_key_cache = (None, None, None)
        label = cell["label"]
        db = self.gate_key_copy(self.gate_key_templates()[cell["layout"]])
        if not cell["new"]:
            self.gate_key_set_state(db, roles["T"], cell["t"])
        self.gate_key_set_state(db, roles["C"], cell["c"])
        self.gate_key_set_state(db, roles["E1"], cell["e"])
        lists = {wi.item_id(n): [] for n in GATE_KEY_LAYOUTS[cell["layout"]]}
        self.assertFalse(cell["new"] and any(cell["tb"]), (label, "a created item has no baseline list"))
        if not cell["new"]:
            lists[roles["T"]] = gate_key_list(cell["tb"], ids, False)
        lists[roles["C"]] = gate_key_list(cell["cb"], ids, False)
        for atm, links in lists.items():
            db.execute("UPDATE items SET composes_with=? WHERE atm_id=?", (json.dumps(links), atm))
        wi.update_meta(db, "gate-key-fixture")
        known = set(lists)
        errors = wi.validate(db)
        dirty = sorted(atm for atm, links in lists.items() if oracle_offenders(atm, links, known))
        self.assertEqual(sorted(e.split(":")[0] for e in errors if ": composes_with must list" in e), dirty, (label, errors))
        other = {f"{atm}: closure vocabulary does not match type"
                 for atm, state in ((roles["T"], cell["t"]), (roles["C"], cell["c"]), (roles["E1"], cell["e"]))
                 if self.gate_key_mismatched(state) and not (atm == roles["T"] and cell["new"])}
        if cell["layout"] != "next":
            holes = sorted(set(range(1, 6)) - set(GATE_KEY_LAYOUTS[cell["layout"]]))
            other.add(f"{KEY} allocation contains gaps: missing " + ", ".join(wi.item_id(n) for n in holes))
        self.assertEqual({e for e in errors if ": composes_with must list" not in e}, other, label)
        self._gate_key_cache = (key, db, (lists, known))
        return db, (lists, known)

    def run_gate_key_cell(self, cell):
        """One cell: the write's row changes inside the writer's transaction, between the gate's two steps
        (write_baseline, commit_write); the outcome must be exactly the oracle's, and the registry must hold the write
        (accepted) or the baseline (refused). Returns the expected refusal message (None: accepted)."""
        label = cell["label"]
        roles = self.gate_key_roles(cell)
        ids = self.gate_key_ids(roles)
        before_db, (lists_before, known_before) = self.gate_key_baseline(cell, roles, ids)
        created = ([roles["T"]] if cell["new"] else []) + ([roles["X"]] if cell["create"] else [])
        lists_after = dict(lists_before)
        lists_after.update({atm: [] for atm in created})
        lists_after[roles["T"]] = gate_key_list(cell["ta"], ids, True)
        lists_after[roles["C"]] = gate_key_list(cell["ca"], ids, True)
        nongate = [f'{roles["T"]}: closure vocabulary does not match type'] if cell["new"] and self.gate_key_mismatched(cell["t"]) else []
        expected = gate_key_expected(lists_before, lists_after, known_before, known_before | set(created), nongate)
        db = self.gate_key_copy(before_db)
        try:
            db.execute("BEGIN IMMEDIATE")
            baseline = wi.write_baseline(db)
            for atm in created:
                row = dict(db.execute("SELECT * FROM items WHERE atm_id=?", (roles["E2"],)).fetchone())
                row.update(atm_id=atm, composes_with="[]")
                db.execute(f"INSERT INTO items({','.join(wi.ITEM_COLUMNS)}) VALUES({','.join('?' for _ in wi.ITEM_COLUMNS)})",
                           [row[col] for col in wi.ITEM_COLUMNS])
                self.gate_key_set_state(db, atm, cell["t"] if atm == roles["T"] else GATE_KEY_DEFAULT)
            for atm in (roles["T"], roles["C"]):
                db.execute("UPDATE items SET composes_with=? WHERE atm_id=?", (json.dumps(lists_after[atm]), atm))
            try:
                wi.commit_write(db, baseline)
                outcome = None
            except ValueError as error:
                outcome = str(error)
                db.execute("ROLLBACK")
            self.assertEqual(outcome, expected, label)
            stored = {i["atm_id"]: i["composes_with"] for i in wi.items(db)}
            self.assertEqual(stored, lists_after if outcome is None else lists_before, (label, "committed or rolled back"))
        finally:
            db.close()
        return expected

    def test_commit_gate_key_space_states_are_generated_from_the_code(self):
        """The Type and Status dimensions are the engine's own vocabularies, so a status added to the engine is a cell."""
        self.assertEqual(set(GATE_KEY_TYPES), wi.TYPES)
        self.assertEqual(set(GATE_KEY_STATUSES), wi.STATUSES)
        self.assertEqual(len(GATE_KEY_STATES), 30)

    def test_commit_gate_key_space_single_id(self):
        """K1 (exhaustive): one id of each class, T and C both varying 0..3 copies before and after, T sorting before
        and after C. Category overlaps (a duplicated unknown id, a duplicated empty id, a duplicated own id) and a
        copy or trade of an offender C also carries occur by construction (I4: V01, V02, V08)."""
        counts = self.run_gate_key_cells(gate_key_space_k1())
        self.assertEqual(counts, {"K1": [2592, 1468, 1124]})

    def test_commit_gate_key_space_id_pairs(self):
        """K2 (exhaustive): every pair of distinct ids of the alphabet, 0..3 copies of each before and after."""
        counts = self.run_gate_key_cells(gate_key_space_k2())
        self.assertEqual(counts, {"K2": [5376, 3093, 2283]})

    def test_commit_gate_key_space_created_items(self):
        """N (exhaustive): T created by the write at the next id or filling an allocation gap (sorting first or in
        the middle), with every class and C varying."""
        counts = self.run_gate_key_cells(gate_key_space_n())
        self.assertEqual(counts, {"N": [972, 744, 228]})

    def test_commit_gate_key_space_type_and_status(self):
        """S-T, S-N, S-C, S-V, S-L (exhaustive): every Type x Status of T (existing and created), of C (its own
        changes and as the holder of a key T gains) and of the link target E1 (m1)."""
        counts = self.run_gate_key_cells(gate_key_space_s())
        self.assertEqual(counts, {"S-T": [2400, 840, 1560], "S-N": [600, 432, 168], "S-C": [2400, 810, 1590],
                                  "S-V": [600, 480, 120], "S-L": [480, 150, 330]})

    def test_commit_gate_key_space_pairwise_full_space(self):
        """K3: the full product (GATE_KEY_SPACE_SIZE cells) is intractable; a 2-wise covering array over its 33
        dimensions, checked to cover every pair of values, so that dimensions interact in one write."""
        cells, levels = gate_key_space_k3()
        n = len(levels)
        need = {(i, a, j, b) for i in range(n) for j in range(i + 1, n) for a in range(levels[i]) for b in range(levels[j])}
        rows = [list(r) for r in gate_key_pairwise(levels)]
        have = {(i, r[i], j, r[j]) for r in rows for i in range(n) for j in range(i + 1, n)}
        self.assertEqual(need - have, set())
        self.assertEqual(len(cells), 137)
        counts = self.run_gate_key_cells(cells)
        self.assertEqual(counts, {"K3": [137, 78, 59]})

    def test_update_composes_with_checks_hold_on_a_dirty_baseline(self):
        # m2: with the same offender already in the baseline the validator's error string is unchanged, so
        # only update's own per-write checks can refuse these writes (single-layer, no validator help).
        a, b, c = self.add(), self.add(), self.add()
        self.set_links(a, [f"{KEY}-999"])
        with self.assertRaises(ValueError):
            self.upd(a, composes_with=f"{b},{KEY}-999")  # unknown id that is not the first link
        self.set_links(a, [a])
        with self.assertRaises(ValueError):
            self.upd(a, composes_with=f"{a}")  # self-link
        self.set_links(a, [b, b])
        with self.assertRaises(ValueError):
            self.upd(a, composes_with=f"{b},{c},{b}")  # non-adjacent duplicate

    def test_transition_sets_last_modified_and_stores_all_evidence(self):
        self.use_evidence_root()
        (self.root / "evidence" / "second.txt").write_text("more\n")
        atm = self.add()
        old = wi.utcnow
        wi.utcnow = lambda: "2031-05-06T07:08:09Z"
        self.addCleanup(setattr, wi, "utcnow", old)
        self.transition(atm, "In progress", evidence="evidence/evidence.txt; evidence/second.txt")
        self.assertEqual(wi.require_item(self.db, atm)["last_modified"], "2031-05-06T07:08:09Z")
        stored = self.db.execute("SELECT evidence_path FROM item_history WHERE event_type='Started'").fetchone()[0]
        self.assertEqual(stored, "evidence/evidence.txt; evidence/second.txt")

    def test_busy_timeout_environment_variable_is_honoured(self):
        import os
        old = os.environ.get("HELIX_WORKABLE_ITEMS_BUSY_MS")
        self.addCleanup(lambda: os.environ.__setitem__("HELIX_WORKABLE_ITEMS_BUSY_MS", old) if old is not None else os.environ.pop("HELIX_WORKABLE_ITEMS_BUSY_MS", None))
        os.environ["HELIX_WORKABLE_ITEMS_BUSY_MS"] = "123"
        self.assertEqual(wi.busy_ms(), 123)
        conn = wi.connect(self.root / "b.db")
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("PRAGMA busy_timeout").fetchone()[0], 123)
        os.environ["HELIX_WORKABLE_ITEMS_BUSY_MS"] = "junk"
        self.assertEqual(wi.busy_ms(), 30000)
        os.environ.pop("HELIX_WORKABLE_ITEMS_BUSY_MS")
        self.assertEqual(wi.busy_ms(), 30000)

    def test_only_lock_errors_are_reported_as_locked(self):
        import contextlib, io, sys
        original_connect, original_ro, original_argv = wi.connect, wi.connect_readonly, sys.argv
        def boom(_path):
            raise sqlite3.OperationalError("no such table: items")
        wi.connect = wi.connect_readonly = boom
        sys.argv = ["workable_items.py", "--db", str(self.root / "x.db"), "validate"]
        try:
            with self.assertRaises(sqlite3.OperationalError):
                with contextlib.redirect_stderr(io.StringIO()):
                    wi.main()
            wi.connect = wi.connect_readonly = lambda _p: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked"))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(wi.main(), 2)
            self.assertIn("locked", err.getvalue())
        finally:
            wi.connect, wi.connect_readonly, sys.argv = original_connect, original_ro, original_argv

    def test_outbox_timestamp_is_the_only_nondeterministic_field(self):
        self.add()
        one, two = self.root / "o1.json", self.root / "o2.json"
        wi.helixtrack_outbox(self.db, one)
        wi.helixtrack_outbox(self.db, two)
        a, b = json.loads(one.read_text()), json.loads(two.read_text())
        a.pop("generated_at"), b.pop("generated_at")
        self.assertEqual(a, b)

    # --- third review round: import laundering, rehash controls, commit gate, tiers ----

    def closed_item_docs(self):
        self.use_evidence_root()
        atm = self.add(type="Bug")
        wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="verified"))
        wi.export(self.db, self.docs, include_pdf=False)
        return atm

    def edit_doc(self, name, old, new):
        path = self.docs / name
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new, 1), encoding="utf-8")

    def test_import_refuses_silent_overwrite_of_existing_items(self):
        atm = self.closed_item_docs()
        self.edit_doc("Fixed.md", "**Severity:** High", "**Severity:** Low")
        before = self.snapshot()
        with self.assertRaises(ValueError) as ctx:
            wi.import_markdown(self.db, self.docs)
        self.assertIn(atm, str(ctx.exception))
        self.assertIn("severity", str(ctx.exception))
        self.assertEqual(self.snapshot(), before)
        plan = wi.plan_import(self.db, self.docs)
        self.assertTrue(any(atm in line and "severity" in line and "High" in line and "Low" in line for line in plan), plan)
        wi.import_markdown(self.db, self.docs, allow_overwrite=True, actor="User", reason="reviewed severity correction")
        self.assertEqual(wi.require_item(self.db, atm)["severity"], "Low")
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))

    def test_import_refuses_unconfined_evidence_even_with_overwrite(self):
        atm = self.closed_item_docs()
        for bad in ("/etc/shadow", "../../etc/passwd", "evidence/../../x"):
            self.edit_doc("Fixed.md", "**Evidence:** evidence/evidence.txt", f"**Evidence:** {bad}")
            with self.assertRaises(ValueError, msg=bad):
                wi.import_markdown(self.db, self.docs, allow_overwrite=True)
            self.edit_doc("Fixed.md", f"**Evidence:** {bad}", "**Evidence:** evidence/evidence.txt")
        fresh = wi.connect(self.root / "fresh.db")
        self.addCleanup(fresh.close)
        self.edit_doc("Fixed.md", "**Evidence:** evidence/evidence.txt", "**Evidence:** /etc/shadow")
        with self.assertRaises(ValueError):
            wi.import_markdown(fresh, self.docs)
        self.assertEqual(wi.items(fresh), [])

    def test_import_gate_rejects_control_characters_and_invalid_rows(self):
        self.add()
        wi.export(self.db, self.docs, include_pdf=False)
        fresh = wi.connect(self.root / "fresh.db")
        self.addCleanup(fresh.close)
        for old, new in (("] Registry behaviour under test", "] Registry behaviour"), ("**Severity:** High", "**Severity:** Mighty"),
                         (LONG, "short")):
            self.edit_doc("Issues.md", old, new)
            with self.assertRaises(ValueError, msg=new):
                wi.import_markdown(fresh, self.docs)
            self.assertEqual(wi.items(fresh), [], new)
            self.edit_doc("Issues.md", new, old)
        self.assertEqual(wi.import_markdown(fresh, self.docs), 1)

    def candidate(self):
        return wi.integrity(self.db)

    def rehash(self, **over):
        base = dict(actor="User", reason="reviewed manual SQL fix", confirm=self.candidate(), dry_run=False)
        base.update(over)
        return wi.rehash(self.db, ns(**base))

    def test_rehash_requires_matching_confirm_and_refuses_noop(self):
        a, b = self.tamper_all_writers()
        before = self.snapshot()
        for confirm in (None, "", "0" * 64):
            with self.assertRaises(ValueError, msg=repr(confirm)):
                self.rehash(confirm=confirm)
        dry = self.rehash(dry_run=True, confirm=None)
        self.assertEqual(dry["candidate"], self.candidate())
        self.assertEqual(dry["changed"], [a])
        self.assertEqual(self.db.execute("SELECT count(*) FROM meta WHERE key='rehash_log'").fetchone()[0], 0)
        out = self.rehash()
        self.assertEqual(out["changed"], [a])
        self.assertEqual(wi.validate(self.db), [])
        with self.assertRaises(ValueError, msg="no-op rehash accepted"):
            self.rehash()
        self.assertEqual(before[1], self.snapshot()[1])

    def test_rehash_refuses_empty_reason_and_logs_chained_appends(self):
        a, b = self.tamper_all_writers()
        for reason in ("", "   ", None):
            with self.assertRaises(ValueError, msg=repr(reason)):
                self.rehash(reason=reason)
        self.rehash(reason="first review")
        self.db.execute("UPDATE items SET title='Second tamper' WHERE atm_id=?", (b,))
        self.rehash(reason="second review")
        lines = self.db.execute("SELECT value FROM meta WHERE key='rehash_log'").fetchone()[0].split("\n")
        self.assertEqual(len(lines), 2, "log must append, not overwrite")
        entries = [json.loads(line) for line in lines]
        self.assertEqual([e["reason"] for e in entries], ["first review", "second review"])
        import hashlib
        self.assertEqual(entries[0]["prev_entry"], "")
        self.assertEqual(entries[1]["prev_entry"], hashlib.sha256(lines[0].encode()).hexdigest())
        self.assertEqual(entries[1]["changed"], [b])
        self.assertEqual(wi.validate(self.db), [])
        # The log is covered by the integrity hash and its chain is verified.
        meta = self.db.execute("SELECT value FROM meta WHERE key='rehash_log'").fetchone()[0]
        self.db.execute("UPDATE meta SET value=? WHERE key='rehash_log'", (meta.replace("first review", "forged review"),))
        self.assertTrue(self.errors_containing("integrity"), "rehash_log edit not detected")
        self.db.execute("UPDATE meta SET value=? WHERE key='rehash_log'", (meta,))
        self.assertEqual(wi.validate(self.db), [])

    def test_rehash_chain_break_is_reported(self):
        a, b = self.tamper_all_writers()
        self.rehash(reason="first")
        self.db.execute("UPDATE items SET title='Second tamper' WHERE atm_id=?", (b,))
        self.rehash(reason="second")
        lines = self.db.execute("SELECT value FROM meta WHERE key='rehash_log'").fetchone()[0].split("\n")
        broken = json.loads(lines[1])
        broken["prev_entry"] = "0" * 64
        self.db.execute("UPDATE meta SET value=? WHERE key='rehash_log'", (lines[0] + "\n" + json.dumps(broken, sort_keys=True),))
        self.refresh_hash()
        self.assertTrue(self.errors_containing("chain"), wi.validate(self.db))

    def test_every_writer_rolls_back_when_the_result_would_be_invalid(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        b = self.add()
        base = dict(title=None, description=None, scope=None, reproduction=None, acceptance=None, severity=None, actor="AI", reason="r", evidence="")
        for field, bad in (("description", "too short"), ("title", ""), ("scope", " "), ("title", "   ")):
            before = self.snapshot()
            with self.assertRaises(ValueError, msg=f"{field}={bad!r}"):
                wi.update_item(self.db, ns(atm_id=a, **{**base, field: bad}))
            self.assertEqual(self.snapshot(), before)
            self.assertFalse(self.db.in_transaction)
        writers = {
            "add": lambda: wi.add_item(self.db, new_item_args()),
            "update": lambda: wi.update_item(self.db, ns(atm_id=a, **{**base, "title": "Fine title"})),
            "transition": lambda: self.transition(b, "In progress"),
            "close": lambda: wi.close_item(self.db, ns(atm_id=a, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="v")),
            "block": lambda: wi.block_item(self.db, ns(atm_id=b, what="W", why="Attempted: x.", unblock="U", who="O")),
        }
        original = wi._validate
        for name, call in writers.items():
            calls = []
            def fake(db, check_hash, _calls=calls):
                _calls.append(1)
                return [] if len(_calls) == 1 else ["HRD-001: injected post-write defect"]
            wi._validate = fake
            before = self.snapshot()
            try:
                with self.assertRaises(ValueError, msg=name):
                    call()
            finally:
                wi._validate = original
            self.assertEqual(self.snapshot(), before, f"{name} committed an invalid registry")
            self.assertFalse(self.db.in_transaction, name)

    def test_import_gate_runs_inside_the_import_transaction(self):
        self.add()
        wi.export(self.db, self.docs, include_pdf=False)
        fresh = wi.connect(self.root / "fresh.db")
        self.addCleanup(fresh.close)
        original = wi._validate
        wi._validate = lambda db, check_hash, _n=[0]: (_n.append(1) or ([] if len(_n) == 2 else ["HRD-001: injected"]))
        try:
            with self.assertRaises(ValueError):
                wi.import_markdown(fresh, self.docs)
        finally:
            wi._validate = original
        self.assertEqual(wi.items(fresh), [])

    def test_closure_evidence_tier_is_repo_confined_and_must_exist(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        base = dict(atm_id=a, status="fixed", actor="AI", reason="v")
        for bad in ("../../../etc/passwd", "/etc/passwd", "no/such/artifact", ".", "a/../../x", "evidence/evidence.txt; ../../../etc/passwd"):
            with self.assertRaises(ValueError, msg=f"close accepted {bad!r}"):
                wi.close_item(self.db, ns(evidence=bad, **base))
        (self.root / "escape").symlink_to("/etc/passwd")
        (self.root / "escape_dir").symlink_to("/etc")
        for bad in ("escape", "escape_dir", "escape_dir/passwd"):
            with self.assertRaises(ValueError, msg=f"close accepted symlink escape {bad!r}"):
                wi.close_item(self.db, ns(evidence=bad, **base))
        self.assertEqual(wi.require_item(self.db, a)["status"], "Queued")
        wi.close_item(self.db, ns(evidence="./evidence//evidence.txt", **base))
        self.assertEqual(wi.require_item(self.db, a)["evidence_path"], "evidence/evidence.txt")
        for bad in ("../../../etc/passwd", "/etc/passwd", "no/such/artifact"):
            with self.assertRaises(ValueError, msg=f"reopen accepted {bad!r}"):
                wi.reopen_item(self.db, ns(atm_id=a, actor="AI", reason="test-failed", evidence=bad))
            with self.assertRaises(ValueError, msg=f"update accepted {bad!r}"):
                wi.update_item(self.db, ns(atm_id=a, title="New title", description=None, scope=None, reproduction=None, acceptance=None, severity=None, actor="AI", reason="r", evidence=bad))
        # Tier 2 allows any existing repo path; tier 1 (start/pause) stays inside evidence/.
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs" / "note.md").write_text("x\n")
        wi.reopen_item(self.db, ns(atm_id=a, actor="AI", reason="test-failed", evidence="docs/note.md"))
        with self.assertRaises(ValueError):
            self.transition(a, "In progress", evidence="docs/note.md")

    def test_history_field_boundary_tokens_are_refused(self):
        self.use_evidence_root()
        atm = self.add(type="Bug")
        before = self.snapshot()
        for bad in ("x; evidence: y", "x;evidence:y", "x ; EVIDENCE : y", "x; Evidence: y"):
            with self.assertRaises(ValueError, msg=bad):
                self.transition(atm, "In progress", reason=bad)
            with self.assertRaises(ValueError, msg=bad):
                wi.update_item(self.db, ns(atm_id=atm, title="T2 title", description=None, scope=None, reproduction=None, acceptance=None, severity=None, actor="AI", reason=bad, evidence=""))
            with self.assertRaises(ValueError, msg=bad):
                wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason=bad))
        self.assertEqual(self.snapshot(), before)
        wi.close_item(self.db, ns(atm_id=atm, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="mentions evidence: only inline"))
        with self.assertRaises(ValueError):
            wi.reopen_item(self.db, ns(atm_id=atm, evidence="evidence/evidence.txt", actor="AI", reason="a; Evidence: b"))
        wi.reopen_item(self.db, ns(atm_id=atm, evidence="evidence/evidence.txt", actor="AI", reason="test-failed"))
        wi.export(self.db, self.docs, include_pdf=False)
        recovered = wi.connect(self.root / "rec.db")
        self.addCleanup(recovered.close)
        wi.import_markdown(recovered, self.docs)
        rows = lambda d: [tuple(r) for r in d.execute("SELECT event_type,actor,on_date,reason,evidence_path FROM item_history ORDER BY sequence")]
        self.assertEqual(rows(recovered), rows(self.db))

    def test_validate_flags_boundary_tokens_in_stored_history(self):
        atm = self.add()
        self.db.execute("INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?,?)", (atm, "Updated", "AI", "2026-11-23", "a; evidence: b", "e"))
        self.refresh_hash()
        self.assertTrue(self.errors_containing("boundary"), wi.validate(self.db))

    def test_markdown_escaping_of_pipes_links_images_and_tags(self):
        self.assertEqual(wi.md_escape("a\\|y"), "a\\\\\\|y")
        self.assertEqual(wi.md_escape("a|b"), "a\\|b")
        self.assertNotIn("![", wi.md_escape("![x](http://e/i.png)"))
        text = LONG + " ![x](http://evil.example/i.png) <b>bold</b> <!-- c --> </div>"
        self.use_evidence_root()
        atm = self.add(description=text, title="T ![i](http://e/x) <u>t</u>")
        self.transition(atm, "In progress", reason="see ![h](http://evil/h.png) <i>why</i>")
        wi.export(self.db, self.docs, include_pdf=False)
        md = (self.docs / "Issues.md").read_text(encoding="utf-8")
        self.assertNotIn("![x](", md)
        for tag in ("<b>", "<!--", "<u>", "</div>", "<i>", "![h]("):
            self.assertNotRegex(md, r"(?<!\\)" + re.escape(tag))
        self.assertIn("\\<b>", md)
        recovered = wi.connect(self.root / "rec.db")
        self.addCleanup(recovered.close)
        wi.import_markdown(recovered, self.docs)
        item = wi.require_item(recovered, atm)
        self.assertEqual((item["description"], item["title"]), (text, "T ![i](http://e/x) <u>t</u>"))
        self.assertIn("see ![h](http://evil/h.png) <i>why</i>", [r[0] for r in recovered.execute("SELECT reason FROM item_history")])
        self.assertEqual(wi.diff(self.db, self.docs), [])

    def test_html_export_escapes_history_markup(self):  # m27
        self.use_evidence_root()
        atm = self.add()
        self.transition(atm, "In progress", reason="<img src=x onerror=alert(1)> & more")
        wi.export(self.db, self.docs, include_pdf=False)
        page = (self.docs / "Issues.html").read_text(encoding="utf-8")
        self.assertIn("&lt;img src=x onerror=alert(1)&gt; &amp; more", page)
        self.assertNotIn("<img src=x", page)

    def test_pdf_export_escapes_markup_in_values_and_history(self):  # m28
        try:
            import reportlab  # noqa: F401
        except ImportError:
            self.skipTest("reportlab unavailable")
        self.use_evidence_root()
        atm = self.add(description=LONG + " <notatag> & <b>unclosed more </i>")
        self.transition(atm, "In progress", reason="<para>x & y")
        paths = wi.pdf_documents(self.db, self.docs)
        self.assertEqual(len(paths), 4)
        self.assertTrue(all(p.stat().st_size > 500 for p in paths))

    def test_integrity_detects_history_reordering(self):  # m32
        self.use_evidence_root()
        atm = self.add()
        self.transition(atm, "In progress")
        self.transition(atm, "Queued", reason="paused")
        seqs = [r[0] for r in self.db.execute("SELECT sequence FROM item_history ORDER BY sequence")]
        self.assertEqual(len(seqs), 3)
        # Distinct dates that agree with the original order, so only the sequence column can tell a reorder.
        for seq, day in zip(seqs, ("2026-11-21", "2026-11-22", "2026-11-23")):
            self.db.execute("UPDATE item_history SET on_date=? WHERE sequence=?", (day, seq))
        self.refresh_hash()
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("UPDATE item_history SET sequence=-1 WHERE sequence=?", (seqs[1],))
        self.db.execute("UPDATE item_history SET sequence=? WHERE sequence=?", (seqs[1], seqs[2]))
        self.db.execute("UPDATE item_history SET sequence=? WHERE sequence=-1", (seqs[2],))
        self.assertTrue(self.errors_containing("integrity"), "history reorder (same dates) not detected")

    def test_validate_reports_control_characters_in_history_rows(self):  # m34
        atm = self.add()
        self.db.execute("INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?,?)", (atm, "Updated", "AI", "2026-11-23", "bad‮reason", "e"))
        self.refresh_hash()
        errors = self.errors_containing("history")
        self.assertTrue(any("control characters" in e for e in errors), wi.validate(self.db))

    def test_more_invisible_characters_are_refused(self):
        self.use_evidence_root()
        atm = self.add()
        for ch in ("᠎", "؜", "ㅤ", "⠀", "￹", "￻", "͏", "ᅟ", "⁡", "⁤", "\U000e0001", "\U000e007f"):
            with self.assertRaises(ValueError, msg=hex(ord(ch))):
                self.transition(atm, "In progress", reason="a" + ch + "b")
            with self.assertRaises(ValueError, msg=hex(ord(ch))):
                wi.add_item(self.db, new_item_args(title="a" + ch + "b"))

    def test_variation_selectors_and_size_cap_and_git_evidence_and_bad_key(self):
        self.use_evidence_root()
        atm = self.add()
        for ch in ("\ufe0f", "\ufe00", "\u180b", "\U000e0100", "\U000e01ef"):
            with self.assertRaises(ValueError, msg=hex(ord(ch))):
                wi.add_item(self.db, new_item_args(title="a" + ch + "b"))
        with self.assertRaisesRegex(ValueError, "too long"):
            wi.add_item(self.db, new_item_args(description="x" * (wi.MAX_FIELD_CHARS + 1)))
        wi.add_item(self.db, new_item_args(description=("word " * wi.MAX_FIELD_CHARS)[:wi.MAX_FIELD_CHARS]))
        (self.root / ".git").mkdir()
        (self.root / ".git" / "config").write_text("c\n")
        for bad in (".git", ".git/config", "evidence/../.git/config"):
            with self.assertRaises(ValueError, msg=bad):
                wi.repo_evidence(bad)
        (self.root / "evidence" / "gitlink").symlink_to(self.root / ".git")
        with self.assertRaises(ValueError, msg="symlink into .git"):
            wi.repo_evidence("evidence/gitlink/config")
        self.assertEqual(wi.repo_evidence("evidence/evidence.txt"), "evidence/evidence.txt")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            wi.update_item(self.db, ns(atm_id=f"{KEY}-999", title="t", description=None, scope=None, reproduction=None,
                                       acceptance=None, severity=None, actor="AI", reason="r", evidence=""))
        self.assertEqual(self.snapshot(), before)
        import subprocess, sys, os
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "workable_items.py"), "--db", str(self.root / "x.db"), "validate"],
                              env={**os.environ, "HELIX_WORKABLE_ITEMS_KEY": "hrd"}, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertTrue(done.stderr.startswith("error:"), done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_format_characters_stored_size_key_regex_registry_evidence_and_outbox_consistency(self):
        self.use_evidence_root()
        for ch in ("\u180f", "\U0001d173", "\u2061"):
            with self.assertRaises(ValueError, msg=hex(ord(ch))):
                wi.add_item(self.db, new_item_args(title="a" + ch + "b"))
        with self.assertRaises(ValueError):
            wi.set_project_key("HRD\n")
        wi.set_project_key("HRD")
        atm = self.add()
        self.db.execute("UPDATE items SET description=? WHERE atm_id=?", ("w " * wi.MAX_FIELD_CHARS, atm))
        self.assertTrue(self.errors_containing("exceeds"), wi.validate(self.db))
        self.db.execute("UPDATE items SET description=? WHERE atm_id=?", (LONG, atm))
        (self.root / "workable_items.db").touch()
        with self.assertRaises(ValueError, msg="the registry database itself as evidence"):
            wi.repo_evidence("workable_items.db")
        (self.root / "evidence" / "sub").mkdir()
        (self.root / "evidence" / "sub" / "workable_items.db").write_text("x")
        with self.assertRaises(ValueError):
            wi.repo_evidence("evidence/sub/workable_items.db")
        out = self.root / "outbox.json"
        wi.helixtrack_outbox(self.db, out)
        self.assertEqual(wi.outbox_differences(self.db, out), [])
        self.add(title="Second item for the outbox")
        stale = wi.outbox_differences(self.db, out)
        self.assertTrue(any("missing from outbox" in line for line in stale), stale)
        data = json.loads(out.read_text())
        data["records"][0]["payload"]["title"] = "tampered"
        out.write_text(json.dumps(data))
        self.assertTrue(any("differs from registry" in line for line in wi.outbox_differences(self.db, out)))
        self.assertEqual(wi.outbox_differences(self.db, self.root / "absent.json"), ["absent.json: missing"])

    def test_triggers_and_views_make_the_registry_invalid(self):
        self.use_evidence_root()
        atm = self.add()
        self.db.execute("CREATE VIEW evil AS SELECT atm_id FROM items")
        self.assertTrue(self.errors_containing("view"), wi.validate(self.db))
        with self.assertRaises(ValueError):
            self.transition(atm, "In progress")
        self.db.execute("DROP VIEW evil")
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("CREATE TRIGGER evil_t AFTER UPDATE ON items BEGIN UPDATE items SET severity='Low'; END")
        self.assertTrue(self.errors_containing("trigger"), wi.validate(self.db))
        with self.assertRaises(ValueError):
            self.transition(atm, "In progress")
        with self.assertRaises(ValueError):
            self.rehash()

    def test_lifecycle_state_rules(self):
        self.use_evidence_root()
        a = self.add(type="Bug")
        with self.assertRaises(ValueError, msg="reopen of a Queued item"):
            wi.reopen_item(self.db, ns(atm_id=a, actor="AI", reason="test-failed", evidence="evidence/evidence.txt"))
        blocked = self.add()
        wi.block_item(self.db, ns(atm_id=blocked, what="W", why="Attempted: x.", unblock="U", who="O"))
        wi.close_item(self.db, ns(atm_id=blocked, status="completed", evidence="evidence/evidence.txt", actor="AI", reason="unblocked and done"))
        self.assertEqual(self.db.execute("SELECT count(*) FROM operator_block_details WHERE atm_id=?", (blocked,)).fetchone()[0], 0)
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        with self.assertRaises(ValueError, msg="close of a closed item"):
            wi.close_item(self.db, ns(atm_id=blocked, status="completed", evidence="evidence/evidence.txt", actor="AI", reason="again"))
        with self.assertRaises(ValueError, msg="block of a closed item"):
            wi.block_item(self.db, ns(atm_id=blocked, what="W", why="Attempted: x.", unblock="U", who="O"))
        wi.reopen_item(self.db, ns(atm_id=blocked, actor="AI", reason="test-failed", evidence="evidence/evidence.txt"))
        with self.assertRaises(ValueError, msg="reopen of a Reopened item"):
            wi.reopen_item(self.db, ns(atm_id=blocked, actor="AI", reason="test-failed", evidence="evidence/evidence.txt"))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))

    def test_schema_item_hashes_baseline_is_maintained(self):
        atm = self.add()
        stored = json.loads(self.db.execute("SELECT value FROM meta WHERE key='item_hashes'").fetchone()[0])
        self.assertEqual(sorted(stored), [atm])

    # --- fourth review round ----------------------------------------------------

    def blocked_and_reopened_docs(self):
        self.use_evidence_root()
        r = self.add(type="Bug")
        wi.close_item(self.db, ns(atm_id=r, status="fixed", evidence="evidence/evidence.txt", actor="AI", reason="v"))
        wi.reopen_item(self.db, ns(atm_id=r, evidence="evidence/evidence.txt", actor="AI", reason="test-failed"))
        b = self.add()
        wi.block_item(self.db, ns(atm_id=b, what="Blocked surface", why="Attempted: all paths.", unblock="A device", who="Operator"))
        wi.export(self.db, self.docs, include_pdf=False)
        return r, b

    def test_import_plan_covers_reopen_and_block_detail_tables(self):
        r, b = self.blocked_and_reopened_docs()
        self.edit_doc("Issues.md", "Reason: test-failed;", "Reason: forged-reason;")
        self.edit_doc("Issues.md", "WHO: Operator", "WHO: Mallory")
        before = self.snapshot()
        with self.assertRaises(ValueError) as ctx:
            wi.import_markdown(self.db, self.docs)
        message = str(ctx.exception)
        self.assertIn("reopen_details", message)
        self.assertIn("operator_block_details", message)
        self.assertEqual(self.snapshot(), before)
        plan = wi.plan_import(self.db, self.docs)
        self.assertTrue(any(r in line and "reopen_details" in line and "forged-reason" in line for line in plan), plan)
        self.assertTrue(any(b in line and "operator_block_details" in line and "Mallory" in line for line in plan), plan)

    def test_import_overwrite_requires_actor_reason_and_is_logged_in_the_hash(self):
        atm = self.closed_item_docs()
        self.edit_doc("Fixed.md", "**Severity:** High", "**Severity:** Low")
        for kw in ({}, {"actor": "User"}, {"reason": "r"}, {"actor": "User", "reason": "  "}, {"actor": "AI\n", "reason": "r"}):
            with self.assertRaises(ValueError, msg=str(kw)):
                wi.import_markdown(self.db, self.docs, allow_overwrite=True, **kw)
        self.assertEqual(wi.require_item(self.db, atm)["severity"], "High")
        wi.import_markdown(self.db, self.docs, allow_overwrite=True, actor="User", reason="severity corrected after review")
        log = self.db.execute("SELECT value FROM meta WHERE key='import_log'").fetchone()[0]
        entry = json.loads(log.split("\n")[-1])
        self.assertEqual((entry["actor"], entry["reason"]), ("User", "severity corrected after review"))
        self.assertTrue(any(atm in c and "severity" in c for c in entry["changes"]))
        self.assertEqual(wi.validate(self.db), [])
        self.db.execute("UPDATE meta SET value=? WHERE key='import_log'", (log.replace("corrected", "forged"),))
        self.assertTrue(self.errors_containing("integrity"), "import_log is not covered by the hash")

    def test_import_confines_reopen_and_history_evidence_and_rejects_bad_markdown(self):
        r, b = self.blocked_and_reopened_docs()
        fresh = wi.connect(self.root / "fresh.db")
        self.addCleanup(fresh.close)
        def attempt(name, old, new, count=1):
            self.edit_doc(name, old, new)
            try:
                with self.assertRaises(ValueError, msg=new):
                    wi.import_markdown(fresh, self.docs)
                self.assertEqual(wi.items(fresh), [], new)
            finally:
                self.edit_doc(name, new, old)

        text = (self.docs / "Issues.md").read_text(encoding="utf-8")
        reopened_line = next(l for l in text.split("\n") if l.startswith("**Reopened-Details:**"))
        attempt("Issues.md", reopened_line, reopened_line.rsplit("Evidence: ", 1)[0] + "Evidence: /etc/shadow")
        history_line = next(l for l in text.split("\n") if l.startswith("- ") and "Reopened by" in l)
        attempt("Issues.md", history_line, history_line.rsplit("evidence: ", 1)[0] + "evidence: ../../etc/passwd")
        attempt("Issues.md", history_line, "- 2026-01-01 — Hacked by AI: nope; evidence: none recorded\n" + history_line)
        # Duplicate identifiers in the Markdown.
        section = text[text.index("## [" + r + "]"):]
        section = section[:section.index("\n## [")] if "\n## [" in section[3:] else section
        path = self.docs / "Issues.md"
        path.write_text(text + "\n" + section, encoding="utf-8")
        with self.assertRaises(ValueError, msg="duplicate id accepted"):
            wi.import_markdown(fresh, self.docs)
        path.write_text(text, encoding="utf-8")
        self.assertEqual(wi.import_markdown(fresh, self.docs), 2)

    def test_attribution_and_block_labels_cannot_shift_field_boundaries(self):
        atm = self.add()
        for field in ("created_by", "assigned_to"):
            for bad in ("x; assigned to y", "x;assigned  to y", "X; ASSIGNED TO y"):
                with self.assertRaises(ValueError, msg=f"{field}={bad!r}"):
                    wi.add_item(self.db, new_item_args(**{field: bad}))
        for field in ("what", "why", "unblock", "who"):
            for label in (" WHY: ", " UNBLOCK CONDITION: ", " WHO: "):
                args = dict(atm_id=atm, what="W", why="Attempted: x.", unblock="U", who="O")
                args[field] = args[field] + "a" + label + "b"
                with self.assertRaises(ValueError, msg=f"{field} {label!r}"):
                    wi.block_item(self.db, ns(**args))
        self.assertEqual(wi.require_item(self.db, atm)["status"], "Queued")
        b = self.add(created_by="User", assigned_to="Reviewer team")
        wi.block_item(self.db, ns(atm_id=b, what="Why not who: plain", why="Attempted: all, recorded.", unblock="When ready", who="Operator"))
        wi.export(self.db, self.docs, include_pdf=False)
        rec = wi.connect(self.root / "rec.db")
        self.addCleanup(rec.close)
        wi.import_markdown(rec, self.docs)
        for table in ("operator_block_details",):
            self.assertEqual([tuple(r) for r in rec.execute(f"SELECT * FROM {table}")], [tuple(r) for r in self.db.execute(f"SELECT * FROM {table}")])
        self.assertEqual([(i["created_by"], i["assigned_to"]) for i in wi.items(rec)], [(i["created_by"], i["assigned_to"]) for i in wi.items(self.db)])

    def test_stored_attribution_and_block_labels_are_flagged_by_validate(self):
        atm = self.add()
        self.db.execute("UPDATE items SET created_by=? WHERE atm_id=?", ("x; assigned to y", atm))
        self.refresh_hash()
        self.assertTrue(self.errors_containing("boundary"), wi.validate(self.db))

    def test_integrity_covers_item_hashes_baseline(self):
        self.add()
        raw = self.db.execute("SELECT value FROM meta WHERE key='item_hashes'").fetchone()[0]
        self.db.execute("UPDATE meta SET value=? WHERE key='item_hashes'", (raw.replace("0", "1", 1) if "0" in raw else raw + " ",))
        self.assertTrue(self.errors_containing("integrity"), "item_hashes edit not detected")

    def test_item_snapshot_covers_history(self):
        self.use_evidence_root()
        a = self.add()
        b = self.add()
        self.db.execute("INSERT INTO item_history(atm_id,event_type,actor,on_date,reason,evidence_path) VALUES(?,?,?,?,?,?)", (b, "Updated", "AI", "2026-11-23", "sneaky", "e"))
        dry = wi.rehash(self.db, ns(actor="User", reason="r", confirm=None, dry_run=True))
        self.assertEqual(dry["changed"], [b])

    def test_export_rechecks_tampering_after_building_documents(self):
        self.use_evidence_root()
        atm = self.add()
        wi.export(self.db, self.docs, include_pdf=False)
        before = self.db.execute("SELECT value FROM meta WHERE key='integrity_hash'").fetchone()[0]
        original = wi.html_documents
        def tamper_then_build(db):
            db.execute("UPDATE items SET title='Concurrent tamper' WHERE atm_id=?", (atm,))
            return original(db)
        wi.html_documents = tamper_then_build
        try:
            with self.assertRaises(ValueError) as ctx:
                wi.export(self.db, self.docs, include_pdf=False)
        finally:
            wi.html_documents = original
        self.assertIn("tampered", str(ctx.exception))
        self.assertEqual(self.db.execute("SELECT value FROM meta WHERE key='integrity_hash'").fetchone()[0], before, "export blessed concurrent tampering")

    def test_validate_errors_name_the_affected_ids(self):
        for _ in range(4):
            self.add()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute("DELETE FROM items WHERE atm_id IN (?,?)", (f"{KEY}-002", f"{KEY}-003"))
        self.refresh_hash()
        gap = [e for e in wi.validate(self.db) if "allocation" in e]
        self.assertEqual(len(gap), 1)
        self.assertIn(f"{KEY}-002", gap[0])
        self.assertIn(f"{KEY}-003", gap[0])
        self.assertTrue(any("foreign key" in e and f"{KEY}-002" in e for e in wi.validate(self.db)), wi.validate(self.db))

    def test_outbox_refuses_a_tampered_registry(self):
        atm = self.add()
        self.db.execute("UPDATE items SET title='Tampered title' WHERE atm_id=?", (atm,))
        out = self.root / "outbox.json"
        with self.assertRaises(ValueError) as ctx:
            wi.helixtrack_outbox(self.db, out)
        self.assertIn("tampered", str(ctx.exception))
        self.assertFalse(out.exists())

    def test_read_only_database_validates_without_traceback(self):
        import os, stat, subprocess, sys
        self.add()
        self.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.db.close()
        path = self.root / "workable_items.db"
        os.chmod(path, 0o444)
        self.addCleanup(os.chmod, path, 0o644)
        base = [sys.executable, str(ROOT / "scripts" / "workable_items.py"), "--db", str(path)]
        done = subprocess.run(base + ["validate"], text=True, capture_output=True, cwd=ROOT)
        self.assertNotIn("Traceback", done.stderr)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout)["status"], "PASS")
        done = subprocess.run(base + ["start", "HRD-001", "--actor", "AI", "--reason", "r", "--evidence", "evidence/workable-items"], text=True, capture_output=True, cwd=ROOT)
        self.assertEqual(done.returncode, 2)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("error:", done.stderr)
        missing = subprocess.run([sys.executable, str(ROOT / "scripts" / "workable_items.py"), "--db", str(self.root / "nope.db"), "validate"], text=True, capture_output=True, cwd=ROOT)
        self.assertNotIn("Traceback", missing.stderr)
        self.assertEqual(missing.returncode, 2)
        self.db = wi.connect(self.root / "other.db")

    def test_diff_fails_without_outbox_and_stored_rows_refuse_format_characters_and_cap_boundary(self):
        import os, shutil, subprocess, sys, tempfile
        # CLI diff: a deleted outbox is a difference, never a pass (sandbox with its own empty registry).
        with tempfile.TemporaryDirectory(prefix="helix-wi-diff-") as tmp:
            top = Path(tmp)
            (top / "scripts").mkdir()
            (top / "docs" / "tracking").mkdir(parents=True)
            shutil.copyfile(ROOT / "scripts" / "workable_items.py", top / "scripts" / "workable_items.py")
            run = lambda *args: subprocess.run([sys.executable, "scripts/workable_items.py", "--db", "docs/workable_items.db", *args], cwd=top, text=True, capture_output=True)
            self.assertEqual(run("export", "--no-pdf").returncode, 0)
            self.assertEqual(run("helixtrack-outbox").returncode, 0)
            done = run("diff")
            self.assertEqual((done.returncode, json.loads(done.stdout)["status"]), (0, "PASS"), done.stdout + done.stderr)
            (top / "docs" / "tracking" / "helixtrack-outbox.json").unlink()
            done = run("diff")
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn("helixtrack-outbox.json: missing", json.loads(done.stdout)["differences"])
        # BMP format character (category Cf, not in CONTROL_RE) is refused on input and in stored rows.
        with self.assertRaises(ValueError, msg="U+0600 on input"):
            wi.add_item(self.db, new_item_args(title="a\u0600b"))
        atm = self.add()
        self.db.execute("UPDATE items SET title=? WHERE atm_id=?", ("stored\u0600title", atm))
        self.assertTrue(self.errors_containing("contains control characters"), wi.validate(self.db))
        self.db.execute("UPDATE items SET title='plain title' WHERE atm_id=?", (atm,))
        # Stored cap boundary: exactly MAX_FIELD_CHARS is fine, one more is not.
        self.db.execute("UPDATE items SET description=? WHERE atm_id=?", ("w " * (wi.MAX_FIELD_CHARS // 2), atm))
        self.assertFalse(self.errors_containing("exceeds"), wi.validate(self.db))
        self.db.execute("UPDATE items SET description=? WHERE atm_id=?", ("w " * (wi.MAX_FIELD_CHARS // 2) + "w", atm))
        self.assertTrue(self.errors_containing("exceeds"), wi.validate(self.db))

    def test_unblock_is_a_recorded_transition(self):
        self.use_evidence_root()
        atm = self.add()
        args = dict(atm_id=atm, actor="User", reason="device attached", evidence="evidence/evidence.txt")
        with self.assertRaises(ValueError, msg="unblock of a Queued item"):
            wi.unblock_item(self.db, ns(**args))
        wi.block_item(self.db, ns(atm_id=atm, what="W", why="Attempted: x.", unblock="U", who="O"))
        for bad in ({"evidence": "../outside"}, {"reason": " "}, {"reason": "a; evidence: b"}, {"actor": "AI\n"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                wi.unblock_item(self.db, ns(**{**args, **bad}))
        self.assertEqual(wi.require_item(self.db, atm)["status"], "Operator-blocked")
        wi.unblock_item(self.db, ns(**args))
        self.assertEqual(wi.require_item(self.db, atm)["status"], "Queued")
        self.assertEqual(self.db.execute("SELECT count(*) FROM operator_block_details").fetchone()[0], 0)
        last = self.db.execute("SELECT event_type,actor,reason,evidence_path FROM item_history WHERE atm_id=? ORDER BY sequence DESC", (atm,)).fetchone()
        self.assertEqual(tuple(last), ("Unblocked", "User", "device attached", "evidence/evidence.txt"))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        wi.export(self.db, self.docs, include_pdf=False)
        rec = wi.connect(self.root / "rec.db")
        self.addCleanup(rec.close)
        wi.import_markdown(rec, self.docs)
        self.assertEqual(rec.execute("SELECT count(*) FROM item_history WHERE event_type='Unblocked'").fetchone()[0], 1)
        self.transition(atm, "In progress")

    def test_operator_block_requires_exhaustion_and_details(self):
        atm = self.add()
        with self.assertRaises(ValueError):
            wi.block_item(self.db, ns(atm_id=atm, what="Blocked surface", why="Could not do it",
                                      unblock="Credentials exist", who="Operator"))
        wi.block_item(self.db, ns(atm_id=atm, what="Blocked surface",
                                  why="Attempted: three documented approaches, each recorded as failing.",
                                  unblock="A target instance exists.", who="Operator"))
        item = wi.require_item(self.db, atm)
        self.assertEqual((item["status"], item["current_location"]), ("Operator-blocked", "Issues"))
        self.assertEqual(wi.validate(self.db), [], wi.validate(self.db))
        self.db.execute("DELETE FROM operator_block_details WHERE atm_id=?", (atm,))
        self.assertTrue(self.errors_containing("incomplete operator-block details"))
        self.refresh_hash()
        wi.block_item(self.db, ns(atm_id=atm, what="Blocked surface", why="Attempted: recorded again.",
                                  unblock="A target instance exists.", who="Operator"))
        self.db.execute("UPDATE operator_block_details SET why_exhausted_alternatives='Tried some things' WHERE atm_id=?", (atm,))
        self.assertTrue(self.errors_containing("missing self-resolution exhaustion audit"))

    def test_operator_block_command_round_trip(self):
        blocked = self.add()
        wi.block_item(self.db, ns(atm_id=blocked, what="Real reader hardware is absent",
                                  why="Attempted: emulator, vendor cloud, loopback harness; all recorded as insufficient.",
                                  unblock="A device is attached to the qualification host.", who="Operator"))
        reopened = self.add(type="Feature")
        wi.close_item(self.db, ns(atm_id=reopened, status="implemented", evidence="evidence/campaign-2026-11-20/core",
                                  actor="AI", reason="verified"))
        wi.reopen_item(self.db, ns(atm_id=reopened, evidence="evidence/campaign-2026-11-20/formats",
                                   actor="User", reason="behavior regressed on the device"))
        wi.export(self.db, self.docs, include_pdf=False)
        recovered = wi.connect(self.root / "recovered.db")
        self.addCleanup(recovered.close)
        self.assertEqual(wi.import_markdown(recovered, self.docs), 2)
        self.assertEqual(wi.validate(recovered), [], wi.validate(recovered))
        detail = recovered.execute("SELECT * FROM operator_block_details WHERE atm_id=?", (blocked,)).fetchone()
        self.assertEqual(dict(detail)["why_exhausted_alternatives"],
                         "Attempted: emulator, vendor cloud, loopback harness; all recorded as insufficient.")
        self.assertEqual(dict(detail)["unblock_condition"], "A device is attached to the qualification host.")
        reopen = recovered.execute("SELECT * FROM reopen_details WHERE atm_id=?", (reopened,)).fetchone()
        self.assertEqual((reopen["actor"], reopen["reason"]), ("User", "behavior regressed on the device"))
        self.assertEqual(recovered.execute("SELECT status,current_location,reopens_count FROM items WHERE atm_id=?", (reopened,)).fetchone()[0:3],
                         ("Reopened", "Issues", 1))
        self.assertEqual([row[0] for row in recovered.execute("SELECT event_type FROM item_history WHERE atm_id=? ORDER BY sequence", (reopened,))],
                         ["Opened", "Implemented", "Reopened"])

    # --- generated documents ---------------------------------------------------

    def test_html_and_markdown_escape_content(self):
        payload = 'Pipe | break and <img src=x onerror="alert(1)">'
        self.add(title=payload, description=LONG, reproduction=payload)
        wi.export(self.db, self.docs, include_pdf=False)
        markdown = (self.docs / "Issues.md").read_text(encoding="utf-8")
        summary = (self.docs / "Issues_Summary.md").read_text(encoding="utf-8")
        page = (self.docs / "Issues.html").read_text(encoding="utf-8")
        # Only the summary is a table, so only the summary escapes pipes; the long-form
        # body keeps content verbatim, which is what the importer round-trips.
        self.assertIn("Pipe | break", markdown)
        self.assertIn("Pipe \\| break", summary, "table cells must not be splittable by content pipes")
        self.assertNotIn("<img src=x", page, "raw markup from an item field reaches the HTML")
        self.assertIn(html_module.escape(payload), page)
        self.assertIn("&lt;img src=x", page)

    def test_derived_documents_carry_history_and_lifecycle_details(self):
        # History and lifecycle details used to be rendered into Markdown only. A close
        # reason naming another identifier then reached Fixed.md but not Fixed.html or
        # Fixed.pdf, so the format-currency gate compared two documents that the
        # generator had never agreed to make equal.
        tracked = self.add()
        wi.block_item(self.db, ns(atm_id=tracked, what="Real reader hardware is absent",
                                  why="Attempted: emulator, vendor cloud, loopback harness; all recorded as insufficient.",
                                  unblock="A device is attached to the qualification host.", who="Operator"))
        closed = self.add(type="Feature")
        wi.close_item(self.db, ns(atm_id=closed, status="implemented", evidence="evidence/campaign-2026-11-20/containers",
                                  actor="AI", reason=f"residual tracked separately as {tracked}"))
        wi.export(self.db, self.docs, include_pdf=False)
        documents = wi.markdown_documents(self.db)
        self.assertIn(tracked, documents["Fixed.md"], "closure history is missing from Markdown")
        fixed_html = (self.docs / "Fixed.html").read_text(encoding="utf-8")
        self.assertIn(tracked, fixed_html, "closure history is missing from HTML")
        self.assertIn("residual tracked separately as", fixed_html, "closure reason text is missing from HTML history")
        issues_html = (self.docs / "Issues.html").read_text(encoding="utf-8")
        self.assertIn("Attempted: emulator, vendor cloud", issues_html, "operator-block exhaustion detail is missing from HTML")
        # Every field the registry holds for an item must appear in every long-form
        # format, not only the ones a previous renderer happened to enumerate.
        for label, _ in wi.long_form_fields(wi.require_item(self.db, tracked), self.db):
            self.assertIn(f"<h3>{label}</h3>", issues_html, f"Issues.html omits the {label} section")
            self.assertIn(f"**{label}:**", documents["Issues.md"], f"Issues.md omits the {label} section")

    def test_export_and_drift_detection(self):
        self.add()
        # Nothing generated yet is drift, not "no opinion": diff names every file a
        # reader would otherwise find missing.
        self.assertEqual(sorted(wi.diff(self.db, self.docs)), sorted(
            ["Issues.md", "Fixed.md", "Issues_Summary.md", "Fixed_Summary.md",
             "Issues.html", "Fixed.html", "Issues_Summary.html", "Fixed_Summary.html"]))
        written = wi.export(self.db, self.docs, include_pdf=False)
        names = sorted(path.name for path in written)
        self.assertEqual(names, sorted(["Issues.md", "Fixed.md", "Issues_Summary.md", "Fixed_Summary.md",
                                        "Issues.html", "Fixed.html", "Issues_Summary.html", "Fixed_Summary.html"]))
        self.assertEqual(wi.diff(self.db, self.docs), [])
        path = self.docs / "Issues.md"
        path.write_text(path.read_text(encoding="utf-8") + "\nHand-edited after generation.\n", encoding="utf-8")
        self.assertEqual(["Issues.md"], wi.diff(self.db, self.root / "docs"))
        # Re-exporting is the repair, and it must be byte-stable.
        first = (self.docs / "Issues.md").read_bytes()
        wi.export(self.db, self.docs, include_pdf=False)
        self.assertEqual(wi.diff(self.db, self.docs), [])
        self.assertNotEqual(first, (self.docs / "Issues.md").read_bytes())
        self.assertEqual({row["key"]: row["value"] for row in self.db.execute("SELECT key,value FROM meta")}["last_sync_direction"],
                         "db-to-docs")

    def test_markdown_database_markdown_round_trip(self):
        for kind in ("Bug", "Feature", "Task"):
            atm = self.add(type=kind, created_by="User", assigned_to="Reviewer")
            if kind == "Feature":
                self.db.execute("UPDATE items SET composes_with=? WHERE atm_id=?", (json.dumps([f"{KEY}-001"]), atm))
                self.refresh_hash()
            wi.close_item(self.db, ns(atm_id=atm, status={"Bug": "fixed", "Feature": "implemented", "Task": "completed"}[kind],
                                      evidence="evidence/workable-items", actor="AI", reason="verified"))
        wi.export(self.db, self.docs, include_pdf=False)
        recovered = wi.connect(self.root / "recovered.db")
        self.addCleanup(recovered.close)
        self.assertEqual(wi.import_markdown(recovered, self.docs), 3)
        self.assertEqual(wi.validate(recovered), [], wi.validate(recovered))
        self.assertEqual(wi.integrity(recovered), wi.integrity(self.db), "recovered registry diverges from the source")
        documents = wi.markdown_documents(recovered)
        for name, content in wi.markdown_documents(self.db).items():
            self.assertEqual(content, documents[name], name)
        self.assertEqual(sorted(documents), ["Fixed.md", "Fixed_Summary.md", "Issues.md", "Issues_Summary.md"])
        self.assertIn("created by User", documents["Fixed.md"], "attribution is lost in the round trip")
        self.assertIn(f"**Composes with:** {KEY}-001", documents["Fixed.md"])

    def test_outbox_never_claims_remote_push(self):
        self.add()
        path = self.docs / "tracking" / "helixtrack-outbox.json"
        wi.helixtrack_outbox(self.db, path)
        envelope = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(envelope["schema"], "helix.workable-items.outbox.v1")
        self.assertEqual(len(envelope["records"]), 1)
        self.assertEqual(envelope["records"][0]["remote_status"], "NOT RUN")
        self.assertEqual(envelope["records"][0]["operation"], "upsert")
        self.assertEqual(envelope["records"][0]["client_key"], f"{KEY}-001")
        self.assertIn("not", envelope["records"][0]["reason"].lower())
        for record in envelope["records"]:
            self.assertNotIn(record.get("remote_status"), {"pushed", "synced", "ok", "complete"})
        # Idempotent and keyed: regenerating with the same registry changes nothing but
        # the timestamp, so a retry can never be mistaken for a second delivery.
        again = json.loads((lambda: (wi.helixtrack_outbox(self.db, path), path.read_text(encoding="utf-8"))[1])())
        for left, right in zip(envelope["records"], again["records"]):
            self.assertEqual(left, right)
        self.assertEqual(envelope["schema"], again["schema"])


class ProjectKeyTest(unittest.TestCase):
    """No ticket-id key may be hardcoded: a different project changes ONE value."""

    def setUp(self) -> None:
        self.original = wi.PROJECT_KEY
        self.addCleanup(wi.set_project_key, self.original)
        temp = tempfile.TemporaryDirectory(prefix="helix-wi-key-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_default_key_is_hrd_and_never_atm(self):
        self.assertEqual(wi.DEFAULT_PROJECT_KEY, "HRD")
        self.assertIsNone(wi.ID_RE.match("ATM-001"))
        self.assertTrue(wi.ID_RE.match("HRD-001"))

    def test_foreign_project_key_end_to_end(self):
        wi.set_project_key("ZQX")
        db = wi.connect(self.root / "other.db")
        self.addCleanup(db.close)
        ids = [wi.add_item(db, new_item_args(title=f"Other project item {n}")) for n in range(3)]
        self.assertEqual(ids, ["ZQX-001", "ZQX-002", "ZQX-003"])
        self.assertEqual(wi.validate(db), [])
        docs = self.root / "docs"
        wi.export(db, docs, False)
        text = (docs / "Issues.md").read_text(encoding="utf-8") + (docs / "Issues_Summary.md").read_text(encoding="utf-8")
        self.assertIn("## [ZQX-001] ", text)
        self.assertIn("| ID |", text)
        for forbidden in ("HRD-", "ATM-", "ATM ID"):
            self.assertNotIn(forbidden, text)
        self.assertEqual(wi.import_markdown(db, docs), 3)
        self.assertEqual(wi.diff(db, docs), [])

    def test_foreign_key_rows_rejected_under_other_key(self):
        wi.set_project_key("ZQX")
        db = wi.connect(self.root / "mixed.db")
        self.addCleanup(db.close)
        wi.add_item(db, new_item_args())
        wi.set_project_key("HRD")
        self.assertTrue(any("invalid or duplicate HRD identifier" in e for e in wi.validate(db)))

    def test_invalid_key_rejected(self):
        for bad in ("", "a1", "X", "TOOLONGKEY", "ab"):
            with self.assertRaises(ValueError):
                wi.set_project_key(bad)


if __name__ == "__main__":
    unittest.main()
