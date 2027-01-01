"""Regression tests for compare.py, routes.py and mutate.py.

Run with: python3 -m unittest discover tests
Only one copy is exercised; test_copies.py checks that the others are identical.
"""
import json
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PARITY = Path(__file__).resolve().parent.parent / "skills/port-go-to-rust/scripts/parity"


class ScriptTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)

    def run_script(self, expected_code, script, *args):
        run = subprocess.run(
            [sys.executable, "-I", str(PARITY / script), *args], cwd=self.dir, capture_output=True, text=True
        )
        output = run.stdout + run.stderr
        self.assertNotIn("Traceback", output)  # a crash exits 1 too
        self.assertEqual(run.returncode, expected_code, output)
        return output

    def write_pair(self, source, port):
        (self.dir / "source.json").write_text(json.dumps(source))
        (self.dir / "port.json").write_text(json.dumps(port))
        return "source.json", "port.json"


def result(req="GET /a", body="{}", **extra):
    return {"req": req, "status": 200, "body": body, **extra}


class CompareTest(ScriptTest):
    def compare(self, expected_code, source, port):
        return self.run_script(expected_code, "compare.py", *self.write_pair(source, port))

    def test_identical_files_pass(self):
        results = [result(content_type="application/json"), result("GET /b")]
        self.assertIn("2 requests, 0 differ", self.compare(0, results, results))

    def test_different_body_fails(self):
        self.assertIn("#0 BODY GET /a", self.compare(1, [result(body="1")], [result(body="2")]))

    def test_different_request_counts_fail(self):
        self.assertIn("request count differs", self.compare(1, [result(), result("GET /b")], [result()]))

    def test_empty_files_fail(self):
        for empty in ([], None):  # the Go template writes null when requests.json is empty
            with self.subTest(empty=empty):
                self.assertIn("nothing to compare", self.compare(1, empty, empty))

    def test_different_request_at_the_same_position_fails(self):
        self.assertIn("#0 REQUEST", self.compare(1, [result("GET /a")], [result("GET /b")]))

    def test_content_type_sent_by_one_side_only_fails(self):
        self.assertIn("#0 TYPE", self.compare(1, [result(content_type=None)], [result(content_type="text/html")]))

    def test_content_type_missing_on_both_sides_or_not_recorded_passes(self):
        self.compare(
            0,
            [result(content_type=None), result("GET /b")],
            [result(content_type=""), result("GET /b", content_type="text/html")],
        )


PHP_ANY = "GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS"


def route(uri, methods=("GET", "HEAD"), domain=""):
    return {"domain": domain, "methods": list(methods), "uri": uri}


def php_route(uri, method="GET|HEAD"):
    return {"domain": None, "method": method, "uri": uri}


class RoutesTest(ScriptTest):
    def diff(self, expected_code, source, port, *args):
        return self.run_script(expected_code, "routes.py", "diff", *self.write_pair(source, port), *args)

    def test_same_routes_pass(self):
        # PHP doesn't mark catch-alls, so {path} has to match {*path}.
        self.diff(
            0,
            [php_route("posts/{post}"), php_route("files/{path}")],
            [route("/posts/{post}"), route("/files/{*path}")],
        )

    def test_missing_route_fails(self):
        self.assertIn("MISSING in port: GET /b", self.diff(1, [route("/a"), route("/b")], [route("/a")]))

    def test_no_routes_on_either_side_fails(self):
        self.assertIn("nothing to compare", self.diff(1, [], []))

    def test_go_and_rust_catch_alls_and_fallbacks_match(self):
        self.diff(
            0, [route("/files/{path...}"), route("/{fallback...}")], [route("/files/{*path}"), route("/{fallback}")]
        )

    def test_catch_all_named_fallback_is_not_a_framework_fallback(self):
        self.diff(1, [route("/files/{fallback...}", ["POST"])], [route("/files/{fallback}", ["POST"])])

    def test_changed_domain_fails(self):
        output = self.diff(1, [route("/d", domain="a.test")], [route("/d", domain="b.test")])
        self.assertIn("MISSING in port: GET a.test/d", output)

    def test_route_listed_twice_on_one_side_fails(self):
        # PHP can't tell these two Go routes apart.
        self.diff(1, [php_route("x/{id}")], [route("/x/{id}"), route("/x/{id...}")])

    def test_php_fallback_and_any_match_go_and_rust(self):
        fallback = php_route("{fallbackPlaceholder}")
        self.diff(0, [php_route("hook", PHP_ANY), fallback], [route("/hook", []), route("/{fallback...}")])
        # Newer PHP releases add QUERY, which Rust's `any` doesn't answer.
        output = self.diff(
            0, [php_route("hook", PHP_ANY + "|QUERY"), fallback], [route("/hook", ["ANY"]), route("/{fallback}")]
        )
        self.assertIn("NOTE ANY /hook", output)

    def test_php_any_ported_to_a_list_of_verbs_fails(self):
        self.diff(1, [php_route("hook", PHP_ANY + "|QUERY")], [route("/hook", PHP_ANY.split("|"))])

    def test_ignore_drops_the_same_route_on_both_sides(self):
        output = self.diff(
            0,
            [php_route("files/{path}"), php_route("a")],
            [route("/files/{path...}"), route("/a")],
            "--ignore",
            r"^/files/\{path\}$",
        )
        self.assertIn("1 source routes, 1 port routes", output)

    def test_middleware_names_drop_their_type_parameters(self):
        source = {**route("/a"), "middleware": ["auth:api"]}
        port = {**route("/a"), "middleware": ["laravel::auth::AuthenticateVia<app::http::guards::SanctumTokens>"]}
        self.assertIn("port ['AuthenticateVia']", self.diff(0, [source], [port]))

    def test_unknown_argument_fails(self):
        self.diff(1, [route("/a")], [route("/a")], "--ignored", "x")


# Stands in for `go test` and `cargo test`: prints app.txt, and fails unless it says "pass".
# So each mutant below is the output that the tool would print.
SUITE = """
import subprocess, sys
app = open("app.txt").read()
print(app)
if "hang" in app:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    open("started", "w").close()
    child.wait()
sys.exit("pass" not in app)
"""
APP = b"pass\r\n"  # CRLF, to notice a restore that translates newlines


class MutateTest(ScriptTest):
    def prepare(self, *mutants, app=APP):
        (self.dir / "suite.py").write_text(SUITE)
        (self.dir / "app.txt").write_bytes(app)
        mutants = [{"file": "app.txt", "old": old, "new": new} for old, new in mutants]
        (self.dir / "mutants.json").write_text(json.dumps(mutants))
        return "mutants.json", "--", sys.executable, "suite.py"

    def assert_restored(self):
        self.assertEqual((self.dir / "app.txt").read_bytes(), APP)

    def test_verdicts(self):
        for tool_output, verdict in (
            ("--- FAIL: TestPolicy (0.00s)", "KILLED TestPolicy"),
            ("posts::limit --- FAILED", "KILLED posts::limit"),
            ("FAIL\tapp/a\t0.006s", "UNCLEAR"),  # also printed when no test ran
            ("--- FAIL: TestV (0.00s)\nFAIL\tapp/b [build failed]", "NO-BUILD"),
            ("error: could not compile `app` (lib) due to 1 previous error", "NO-BUILD"),
            ("src/lib.rs - two (line 1) --- FAILED\nCouldn't compile the test.", "NO-BUILD"),
            ("--- FAIL: TestCompiler (0.00s)\n    x_test.go:3: got [build failed]", "KILLED TestCompiler"),
            ("pass anyway", "SURVIVED"),
        ):
            with self.subTest(tool_output=tool_output):
                expected_code = 0 if verdict.startswith("KILLED") else 1
                output = self.run_script(expected_code, "mutate.py", *self.prepare(("pass", tool_output)))
                self.assertIn(f"-> {verdict}", output)
                self.assert_restored()

    def test_already_failing_suite_kills_nothing(self):
        args = self.prepare(("TestOld", "TestNew"), app=b"--- FAIL: TestOld")
        self.assertNotIn("KILLED", self.run_script(1, "mutate.py", *args))

    def test_empty_list_fails(self):
        self.run_script(1, "mutate.py", *self.prepare())

    def test_text_that_is_missing_or_not_unique_is_skipped(self):
        for old in ("absent", "s"):
            with self.subTest(old=old):
                output = self.run_script(1, "mutate.py", *self.prepare((old, "--- FAIL: TestX")))
                self.assertIn("SKIPPED", output)

    def test_sigterm_stops_the_tests_and_restores_the_file(self):
        args = self.prepare(("pass", "hang"))
        run = subprocess.Popen(
            [sys.executable, "-I", str(PARITY / "mutate.py"), *args], cwd=self.dir, stderr=subprocess.DEVNULL
        )
        self.addCleanup(run.wait)
        self.addCleanup(run.kill)
        deadline = time.monotonic() + 10
        while not (self.dir / "started").exists():
            self.assertLess(time.monotonic(), deadline, "the mutant never ran")
            time.sleep(0.01)
        run.terminate()
        # The suite's child holds the output open, so this times out unless it is stopped too.
        self.assertEqual(run.wait(10), 128 + signal.SIGTERM)
        self.assert_restored()


if __name__ == "__main__":
    unittest.main()
