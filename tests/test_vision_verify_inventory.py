# SPDX-License-Identifier: Apache-2.0
"""HRD-039 round 4 (§11.4.276(C)): a mechanical class inventory of scripts/vision_verify.py, read from its syntax tree.

1. UNDETERMINED sites: every `raise Undetermined(...)`, every reply problem (rec["problem"] = ...) and every reason string
   incomplete_reason() returns, keyed by its message text with each {placeholder} written as "{}". Each key must be listed
   in TESTS (a test of tests/test_vision_verify.py whose own source contains the literal given as a constant - the
   tests pass it to assertIn / assert_undetermined; this checks the mapping, it does not measure line coverage) or in
   UNTESTED (with why).
   A site that is in neither, or a row whose site no longer exists, FAILs.
2. FILE-SYSTEM WRITES: every call that changes the file system goes through a directory file descriptor (dir_fd /
   src_dir_fd + dst_dir_fd); os.replace / os.remove / shutil / os.symlink are not used; builtin open() only reads; os.open
   with O_CREAT / O_WRONLY uses dir_fd; os.makedirs appears once (creating --out itself); the one os.open for writing without dir_fd is os.devnull (stdout
   could not be written).
3. EXIT CODES: every int returned by main() / run() / _judge_and_write() / preflight() is in {0, 1, 2, 3, 4}.
4. llmctl REPLY CONTRACT (only when HRD_LLMCTL_JUDGE names llmctl's lib/validate_judge.py; skipped otherwise, never
   faked): the message / choice keys read by llmctl ask() equal the ones read here; MAX_RESPONSE_BYTES equals
   MAX_REPLY_BYTES; the HTTP status tuple that llmctl treats as a verdict equals ours.
Every extractor is control-needled (§11.4.201(7)(b), §11.4.273): a known-present item must be found and a fabricated one
must not, so an extractor that sees nothing cannot pass vacuously. Run with -v to print the inventory.
Evidence class: UNIT-CLASS (static analysis; §11.4.289(C)(2))."""
import ast, os, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scripts" / "vision_verify.py"
TSRC = ROOT / "tests" / "test_vision_verify.py"

# key -> [(test in test_vision_verify.T, a literal that test's own source asserts)]
TESTS = {
    "usage: {}": [("test_usage_error_is_undetermined", "usage:")],
    "usage: --{} must not be empty": [("test_mi_empty_arguments_are_refused", "must not be empty")],
    "interrupted by {}": [("test_m3a_signal_during_a_model_call_is_undetermined_and_leaves_nothing", "interrupted by "),
                          ("test_m3a_signal_during_the_write_phase_cleans_up_and_is_undetermined", "interrupted by SIGINT")],
    "cannot run llmctl {}: {}: {}": [("test_undetermined_llmctl_absent", "cannot run llmctl")],
    "cannot read image {}: {}": [("test_G4_image_unreadable_after_preflight_is_undetermined", "cannot read image")],
    "image {} was replaced after the pre-flight check": [("test_G4_image_replaced_after_preflight_is_undetermined",
                                                           "was replaced after the pre-flight check")],
    "LLMCTL_VALIDATE_TIMEOUT is not an integer": [("test_undetermined_bad_timeout_setting", "not an integer")],
    "model call for {} failed: HTTP {}": [("test_G4_http_error_transport_error_and_unreadable_replies_are_undetermined",
                                           "failed: HTTP 503")],
    "model call for {} failed: {}: {}": [("test_G4_http_error_transport_error_and_unreadable_replies_are_undetermined",
                                          "failed: URLError")],
    "model call for {} failed: reply too large (> {} bytes)": [("test_R31_reply_larger_than_llmctl_cap_is_undetermined",
                                                                 "too large")],
    "model call for {} failed: reply is not JSON: {}": [
        ("test_G4_http_error_transport_error_and_unreadable_replies_are_undetermined", "reply is not JSON")],
    "model call for {} failed: reply is not a JSON object": [
        ("test_G4_http_error_transport_error_and_unreadable_replies_are_undetermined", "reply is not a JSON object")],
    "malformed reply for {}: {}": [("test_G4_http_error_transport_error_and_unreadable_replies_are_undetermined",
                                    "malformed reply for")],
    "model answer for {} is not text: {}": [("test_G4_non_text_reply_values_name_the_field", "model answer for")],
    "finish_reason for {} is not text: {}": [("test_G4_non_text_reply_values_name_the_field", "finish_reason for")],
    "{} for {} is not text: {}": [("test_G4_non_text_reply_values_name_the_field", "reasoning for"),
                                  ("test_R31_reasoning_key_selection_and_typing_follow_llmctl", "reasoning_content for")],
    "<r['problem']>": [("test_G4_non_text_reply_values_name_the_field", "model answer for")],
    "was cut off (finish_reason length) while reasoning": [("test_G4_incomplete_reply_reasons", "while reasoning")],
    "is empty but the model produced {} reasoning characters": [("test_G4_incomplete_reply_reasons",
                                                                 "is empty but the model produced")],
    "answer for {} {}": [("test_G4_incomplete_reply_reasons", "while reasoning")],
    "answer for {} was cut off (finish_reason length) and would be {}; a cut-off pass is not trusted": [
        ("test_G4_incomplete_reply_reasons", "a cut-off pass is not trusted")],
    "image {} changed on disk between two model calls": [
        ("test_ma_image_changed_between_two_calls_is_undetermined", "between two model calls")],
    "control {} looks vacuous but its golden's answer was cut off or unreadable": [
        ("test_I2_control_vacuous_only_because_its_golden_was_cut_is_not_judged_vacuous", "golden's answer was cut off"),
        ("test_R31_http_shape_refusal_is_a_defect_other_http_errors_are_undetermined", "vision_verify: INCOMPLETE - control")],
    "image {} changed on disk after it was judged": [("test_I1_defect_then_image_changed_after_judging_exits_1",
                                                      "changed on disk after it was judged")],
    "a VISION_SHA256SUMS path would contain a newline or a backslash": [
        ("test_V5_backslash_in_the_shots_path_is_undetermined_with_nothing_written", "newline or a backslash")],
    "cannot read manifest {}: {}: {}": [("test_undetermined_manifest_not_json", "cannot read manifest")],
    "--shots {} is not a directory": [("test_G4_shots_and_out_that_are_not_directories", "UNDETERMINED - --shots ")],
    "--out {} exists and is not a directory": [("test_G4_shots_and_out_that_are_not_directories",
                                                "exists and is not a directory")],
    "image {} resolves outside --shots ({}); refusing to read it": [("test_mf_image_link_escaping_shots_is_refused",
                                                                      "resolves outside --shots")],
    "image {} not found or unreadable under --shots {}": [("test_undetermined_missing_image_before_any_model_call",
                                                           "not found or unreadable")],
    "--out {} cannot be opened as a directory: {}": [("test_G4_out_that_cannot_be_opened_is_undetermined",
                                                      "cannot be opened as a directory")],
    "output directory {} is a link or a file; refusing to write through it": [
        ("test_I3_symlinked_output_subdirectory_is_never_followed", "link or a file")],
    "output directory {} was replaced while the tool was writing": [
        ("test_R32_C7_swap_of_an_output_subdirectory_during_writing_never_reaches_outside",
         "was replaced while the tool was writing")],
    "cannot remove the previous run's output {}: {}": [
        ("test_R32_V13_owned_file_that_cannot_be_removed_is_refused_and_the_ledger_kept", "cannot remove")],
    "a file at {} is not this tool's and could not be put back ({}); it is kept as {}": [
        ("test_G4_mismatched_file_that_cannot_be_put_back_is_kept_under_its_private_name", "could not be put back")],
    "{} is not a regular file (link or directory); refusing to use it ({})": [
        ("test_G4_ledger_that_is_a_link_or_a_directory_is_refused", "refusing to use it (")],
    "{} is not a regular file (link or directory); refusing to use it": [
        ("test_G4_ledger_that_is_a_link_or_a_directory_is_refused", "refusing to use it\n")],
    "{} ({})": [("test_G4_ledger_shapes_name_the_fault", "by hand (JSONDecodeError)"),
                ("test_G4_ledger_shapes_name_the_fault", "by hand (UnicodeDecodeError)")],
    "<bad>": [("test_G4_ledger_shapes_name_the_fault", "remove it by hand\n")],
    "{} (entry {})": [("test_G4_ledger_shapes_name_the_fault", "(entry ")],
    "{} (duplicate entry {})": [("test_G4_ledger_shapes_name_the_fault", "(duplicate entry ")],
    "the ownership ledger changed while it was read ({}); nothing more was removed": [
        ("test_G4_ledger_changed_while_it_is_read_removes_nothing_more", "the ownership ledger changed while it was read")],
    "output path {} is occupied by a file, link or directory this tool does not own; remove it or choose another --out": [
        ("test_I3_unowned_file_at_an_output_name_is_kept_and_refused", "this tool does not own")],
    "output path {} was occupied by another writer while the tool was running; it was not overwritten": [
        ("test_R32_C6_file_created_at_an_output_name_during_judging_is_never_clobbered", "occupied by another writer")],
    "cannot write outputs to {}: {}": [("test_undetermined_output_not_writable", "cannot write outputs")],
}
UNTESTED = {
    "cannot stat manifest {}: {}": "defensive: the manifest was opened and parsed a moment earlier in the same call; only a "
                                   "concurrent delete or rename between the two reaches it",
}
EXIT_FUNCS = ("main", "run", "_judge_and_write", "preflight")


def _text(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)
    return "<" + ast.unparse(node).replace('"', "'") + ">"


def undetermined_sites(tree):
    """[(key, lineno)] for every raise Undetermined, reply problem and incomplete_reason() reason."""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and getattr(n.exc.func, "id", "") == "Undetermined":
            out.append((_text(n.exc.args[0]) if n.exc.args else "<no message>", n.lineno))
        elif (isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Subscript)
              and isinstance(n.targets[0].slice, ast.Constant) and n.targets[0].slice.value == "problem"):
            out.append((_text(n.value), n.lineno))
        elif isinstance(n, ast.FunctionDef) and n.name == "incomplete_reason":
            for r in ast.walk(n):
                if isinstance(r, ast.Return) and r.value is not None and not (
                        isinstance(r.value, ast.Constant) and r.value.value is None):
                    out.append((_text(r.value), r.lineno))
    return out


def _kw(call, *names):
    return {k.arg for k in call.keywords} >= set(names)


def write_findings(tree):
    """[(lineno, problem)] for every file-system change that is not made through a directory descriptor."""
    bad, makedirs = [], 0
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        name = (f.value.id + "." + f.attr) if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else \
            (f.id if isinstance(f, ast.Name) else None)
        if name in ("os.replace", "os.remove", "os.removedirs", "os.symlink", "os.chmod", "os.chown", "os.truncate") or \
                (name or "").startswith("shutil."):
            bad.append((n.lineno, f"{name} is not allowed"))
        elif name in ("os.unlink", "os.rmdir", "os.mkdir") and not _kw(n, "dir_fd"):
            bad.append((n.lineno, f"{name} without dir_fd"))
        elif name in ("os.rename", "os.link") and not _kw(n, "src_dir_fd", "dst_dir_fd"):
            bad.append((n.lineno, f"{name} without src_dir_fd and dst_dir_fd"))
        elif name == "os.open" and len(n.args) > 1 and ast.unparse(n.args[0]) != "os.devnull" and any(
                isinstance(x, ast.Attribute) and x.attr in ("O_CREAT", "O_WRONLY", "O_RDWR", "O_TRUNC", "O_APPEND")
                for x in ast.walk(n.args[1])) and not _kw(n, "dir_fd"):
            bad.append((n.lineno, "os.open for writing without dir_fd"))
        elif name == "open":
            mode = n.args[1] if len(n.args) > 1 else next((k.value for k in n.keywords if k.arg == "mode"), None)
            if mode is not None and not (isinstance(mode, ast.Constant) and mode.value in ("r", "rb")):
                bad.append((n.lineno, "open() for writing"))
        elif name == "os.makedirs":
            makedirs += 1
    if makedirs != 1:
        bad.append((0, f"os.makedirs used {makedirs} times (expected once: creating --out itself)"))
    return bad


def returned_ints(tree):
    found = []
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in EXIT_FUNCS):
        for r in ast.walk(fn):
            if isinstance(r, ast.Return) and r.value is not None:
                v = r.value.elts[0] if isinstance(r.value, ast.Tuple) else r.value
                if isinstance(v, ast.Constant) and isinstance(v.value, int):
                    found.append((fn.name, v.value, r.lineno))
                elif isinstance(v, ast.IfExp):
                    found += [(fn.name, x.value, r.lineno) for x in (v.body, v.orelse) if isinstance(x, ast.Constant)]
    return found


def reply_keys(fn):
    """Keys read with msg.get(...) / ch.get(...) inside a function."""
    keys = set()
    for n in ast.walk(fn):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get"
                and isinstance(n.func.value, ast.Name) and n.func.value.id in ("msg", "ch")
                and n.args and isinstance(n.args[0], ast.Constant)):
            keys.add(n.args[0].value)
    return keys


def _product(node):
    """Value of an int constant or a product of int constants (no eval)."""
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        return _product(node.left) * _product(node.right)
    raise ValueError(f"not a constant product: {ast.unparse(node)}")


def _func(tree, name):
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == name)


class Inventory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = ast.parse(SRC.read_text())
        ttree = ast.parse(TSRC.read_text())
        cls.tests = {n.name: n for n in ast.walk(ttree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test")}

    def test_every_undetermined_site_is_tested_or_listed(self):
        sites = undetermined_sites(self.tree)
        keys = {k for k, _ in sites}
        # control needles: the extractor sees a known site and does not invent a fabricated one
        self.assertIn("model call for {} failed: reply too large (> {} bytes)", keys)
        self.assertNotIn("zz fabricated site {}", keys)
        self.assertGreaterEqual(len(sites), 40, "extractor found too few sites to be trusted")
        self.assertFalse(set(TESTS) & set(UNTESTED))
        self.assertEqual(sorted(keys - set(TESTS) - set(UNTESTED)), [], "undetermined site(s) with no test and no reason")
        self.assertEqual(sorted((set(TESTS) | set(UNTESTED)) - keys), [], "inventory row(s) whose site no longer exists")
        for key, rows in TESTS.items():
            for test, lit in rows:
                with self.subTest(key=key, test=test):
                    self.assertIn(test, self.tests, "test does not exist")
                    consts = {c.value for c in ast.walk(self.tests[test]) if isinstance(c, ast.Constant)}
                    self.assertIn(lit, consts, "the test does not assert this literal")
        if os.environ.get("HRD_INVENTORY_PRINT"):
            for k, ln in sorted(sites, key=lambda x: x[1]):
                print(f"UNDETERMINED line {ln:4d}  {k!r}  ->  " +
                      ("; ".join(f"{t} asserts {lit!r}" for t, lit in TESTS[k]) if k in TESTS else "UNTESTED: " + UNTESTED[k]))

    def test_needle_the_test_literal_check_rejects_an_unasserted_literal(self):
        consts = {c.value for c in ast.walk(self.tests["test_usage_error_is_undetermined"]) if isinstance(c, ast.Constant)}
        self.assertIn("usage:", consts)
        self.assertNotIn("zz fabricated literal", consts)

    def test_every_file_system_change_goes_through_a_directory_descriptor(self):
        self.assertEqual(write_findings(self.tree), [])
        calls = [n for n in ast.walk(self.tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr in ("unlink", "rename", "link", "mkdir")]
        self.assertGreaterEqual(len(calls), 6, "positive needle: the extractor must see the descriptor-based calls")
        for snippet, expect in (("os.replace(a, b)", "os.replace is not allowed"), ("os.unlink(p)", "os.unlink without dir_fd"),
                                ("os.link(a, b, dst_dir_fd=d)", "os.link without src_dir_fd and dst_dir_fd"),
                                ("open(p, 'w')", "open() for writing"), ("shutil.rmtree(p)", "shutil.rmtree is not allowed"),
                                ("os.open(p, os.O_WRONLY | os.O_CREAT)", "os.open for writing without dir_fd")):
            with self.subTest(needle=snippet):  # negative needles: each forbidden shape is reported
                got = [p for _, p in write_findings(ast.parse(snippet + "\nos.makedirs(x)"))]
                self.assertIn(expect, got)

    def test_exit_codes_are_the_closed_set(self):
        found = returned_ints(self.tree)
        self.assertGreaterEqual(len(found), 8, "positive needle: the extractor must see the return codes")
        self.assertEqual({v for _, v, _ in found}, {0, 1, 2, 3, 4})
        self.assertEqual(returned_ints(ast.parse("def main():\n    return 7")), [("main", 7, 2)])  # negative needle

    def test_reply_contract_matches_llmctl(self):
        path = os.environ.get("HRD_LLMCTL_JUDGE")
        if not path or not Path(path).is_file():
            self.skipTest("HRD_LLMCTL_JUDGE does not name llmctl's lib/validate_judge.py (contract not checked here)")
        lt = ast.parse(Path(path).read_text())
        theirs, ours = reply_keys(_func(lt, "ask")), reply_keys(_func(self.tree, "ask"))
        self.assertEqual(theirs, {"content", "finish_reason", "reasoning_content", "reasoning"})  # needle on their side
        self.assertEqual(ours, theirs)
        cap = next(n.value for n in ast.walk(lt) if isinstance(n, ast.Assign)
                   and getattr(n.targets[0], "id", "") == "MAX_RESPONSE_BYTES")
        mine = next(n.value for n in ast.walk(self.tree) if isinstance(n, ast.Assign)
                    and getattr(n.targets[0], "id", "") == "MAX_REPLY_BYTES")
        self.assertEqual(_product(cap), _product(mine))

        def verdict_codes(fn):
            return [tuple(e.value for e in c.comparators[0].elts) for c in ast.walk(fn) if isinstance(c, ast.Compare)
                    and isinstance(c.left, ast.Attribute) and c.left.attr == "code" and isinstance(c.comparators[0], ast.Tuple)]
        self.assertEqual(verdict_codes(_func(lt, "http_json")), [(400, 422)])
        self.assertEqual(verdict_codes(_func(self.tree, "ask")), [(400, 422)])


if __name__ == "__main__":
    unittest.main()
