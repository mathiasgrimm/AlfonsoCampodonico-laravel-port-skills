"""Regression tests for compare.py, routes.py and mutate.py.

Run with: python3 -m unittest discover tests
Only one copy is exercised; test_copies.py checks that the others are identical.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PARITY = Path(__file__).resolve().parent.parent / "skills/port-go-to-rust/scripts/parity"


class ScriptTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def write(self, name, data):
        (self.dir / name).write_text(data if isinstance(data, str) else json.dumps(data))
        return name

    def run_script(self, script, *args):
        run = subprocess.run(
            [sys.executable, "-I", str(PARITY / script), *args], cwd=self.dir, capture_output=True, text=True
        )
        self.assertNotIn("Traceback", run.stderr)
        return run.returncode, run.stdout + run.stderr


def result(req="GET /a", status=200, body="{}", **extra):
    return {"req": req, "status": status, "body": body, **extra}


class CompareTest(ScriptTest):
    def compare(self, source, port):
        return self.run_script("compare.py", self.write("source.json", source), self.write("port.json", port))

    def test_identical_files_pass(self):
        results = [result(content_type="application/json"), result("GET /b", 404)]
        code, output = self.compare(results, results)
        self.assertEqual(code, 0, output)
        self.assertIn("2 requests, 0 differ", output)

    def test_different_body_fails(self):
        code, output = self.compare([result(body='{"a":1}')], [result(body='{"a":2}')])
        self.assertEqual(code, 1, output)
        self.assertIn("#0 BODY GET /a", output)

    def test_different_request_counts_fail(self):
        for source, port in (
            ([result(), result("GET /b")], [result()]),
            ([result()], [result(), result("GET /b")]),
        ):
            with self.subTest(source=len(source), port=len(port)):
                code, output = self.compare(source, port)
                self.assertEqual(code, 1, output)
                self.assertIn("request count differs", output)
                self.assertIn("1 differ", output)

    def test_empty_files_fail(self):
        # null is what the Go template writes when requests.json is empty.
        for source, port in (([], []), ([], [result()]), ([result()], []), (None, None)):
            with self.subTest(source=source, port=port):
                code, output = self.compare(source, port)
                self.assertEqual(code, 1, output)
                self.assertIn("nothing to compare", output)

    def test_different_request_at_the_same_position_fails(self):
        code, output = self.compare([result("GET /a")], [result("GET /b")])
        self.assertEqual(code, 1, output)
        self.assertIn("#0 REQUEST", output)

    def test_header_missing_on_one_side_fails(self):
        code, output = self.compare([result(content_type=None)], [result(content_type="text/html")])
        self.assertEqual(code, 1, output)
        self.assertIn("#0 TYPE GET /a", output)

    def test_header_missing_on_both_sides_passes(self):
        code, output = self.compare([result(content_type=None)], [result(content_type="")])
        self.assertEqual(code, 0, output)

    def test_unrecorded_content_type_passes(self):
        code, output = self.compare([result()], [result(content_type="text/html")])
        self.assertEqual(code, 0, output)


def route(uri, methods=("GET", "HEAD")):
    return {"methods": list(methods), "uri": uri, "middleware": []}


class RoutesTest(ScriptTest):
    def diff(self, source, port, *args):
        return self.run_script(
            "routes.py", "diff", self.write("source.json", source), self.write("port.json", port), *args
        )

    def test_same_routes_pass(self):
        php = [{"method": "GET|HEAD", "uri": "posts/{post}", "middleware": []}]
        code, output = self.diff(php, [route("/posts/{post}")])
        self.assertEqual(code, 0, output)

    def test_missing_route_fails(self):
        code, output = self.diff([route("/a"), route("/b")], [route("/a")])
        self.assertEqual(code, 1, output)
        self.assertIn("MISSING in port: GET /b", output)

    def test_no_routes_on_either_side_fails(self):
        for routes, args in (([], ()), ([route("/up")], ("--ignore", "^/up$"))):
            with self.subTest(routes=routes):
                code, output = self.diff(routes, routes, *args)
                self.assertEqual(code, 1, output)
                self.assertIn("nothing to compare", output)

    def test_go_and_rust_catch_alls_match(self):
        code, output = self.diff(
            [route("/files/{path...}"), route("/{fallback...}")], [route("/files/{*path}"), route("/{fallback}")]
        )
        self.assertEqual(code, 0, output)

    def test_catch_all_ported_as_a_plain_parameter_fails(self):
        code, output = self.diff([route("/files/{path...}")], [route("/files/{path}")])
        self.assertEqual(code, 1, output)

    def test_php_catch_alls_match_go_and_rust(self):
        php = [{"method": "GET|HEAD", "uri": "files/{path}", "middleware": []}]
        for uri in ("/files/{path...}", "/files/{*path}"):
            with self.subTest(uri=uri):
                code, output = self.diff(php, [route(uri)])
                self.assertEqual(code, 0, output)


# Stands in for `go test` and `cargo test`: reads app.txt and fails the way they do.
SUITE = """
import sys
app = open("app.txt").read()
if "broken" in app:
    sys.exit("error: could not compile `app`")
if "allow = all" in app:
    print("--- FAIL: TestPolicy (0.00s)")
    sys.exit(1)
if "limit = 99" in app:
    print("posts::limit --- FAILED")
    sys.exit(101)
if "crash" in app:
    sys.exit(2)
"""
APP = "allow = owner\nlimit = 10\nunused = 1\nsame\nsame\n"


class MutateTest(ScriptTest):
    def mutate(self, *mutants, app=APP, command=(sys.executable, "suite.py")):
        self.write("suite.py", SUITE)
        self.write("app.txt", app)
        self.write("mutants.json", [{"file": "app.txt", "old": old, "new": new} for old, new in mutants])
        code, output = self.run_script("mutate.py", "mutants.json", "--", *command)
        self.assertEqual((self.dir / "app.txt").read_text(), app, "the file was not restored")
        return code, output

    def test_killed_mutant_passes(self):
        code, output = self.mutate(("allow = owner", "allow = all"))
        self.assertEqual(code, 0, output)
        self.assertIn("KILLED TestPolicy", output)

    def test_failure_without_a_test_name_is_killed(self):
        code, output = self.mutate(("unused = 1", "crash"))
        self.assertEqual(code, 0, output)
        self.assertIn("KILLED (exit 2", output)

    def test_survivor_and_build_failure_fail(self):
        for new, verdict in (("unused = 2", "SURVIVED"), ("broken", "NO-BUILD")):
            with self.subTest(verdict=verdict):
                code, output = self.mutate(("unused = 1", new))
                self.assertEqual(code, 1, output)
                self.assertIn(verdict, output)

    def test_cargo_quiet_failures_are_named(self):
        code, output = self.mutate(("limit = 10", "limit = 99"))
        self.assertEqual(code, 0, output)
        self.assertIn("KILLED posts::limit", output)

    def test_broken_command_kills_nothing(self):
        for command in ((sys.executable, "no-such-suite.py"), ("no-such-command",)):
            with self.subTest(command=command):
                code, output = self.mutate(("unused = 1", "unused = 2"), command=command)
                self.assertEqual(code, 1, output)
                self.assertNotIn("KILLED", output)

    def test_already_failing_suite_kills_nothing(self):
        masked = f'"{sys.executable}" suite.py || true'  # a wrapper that hides the exit code
        for command in ((sys.executable, "suite.py"), ("sh", "-c", masked)):
            with self.subTest(command=command):
                code, output = self.mutate(
                    ("unused = 1", "unused = 2"), app=APP.replace("owner", "all"), command=command
                )
                self.assertEqual(code, 1, output)
                self.assertNotIn("KILLED", output)

    def test_empty_list_fails(self):
        code, output = self.mutate()
        self.assertEqual(code, 1, output)

    def test_mutants_that_cannot_be_applied_are_skipped(self):
        for old, new in (("absent", "x"), ("same", "crash"), ("limit = 10", "limit = 10")):
            with self.subTest(old=old, new=new):
                code, output = self.mutate((old, new))
                self.assertEqual(code, 1, output)
                self.assertIn("SKIPPED", output)


if __name__ == "__main__":
    unittest.main()
