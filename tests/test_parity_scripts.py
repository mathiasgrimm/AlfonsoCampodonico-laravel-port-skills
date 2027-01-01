"""Regression tests for compare.py, routes.py and mutate.py.

Run with: python3 -m unittest discover tests
Only one copy is exercised; test_copies.py checks that the others are identical.
"""
import json
import os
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


def route(uri, methods=("GET", "HEAD"), **extra):
    return {"methods": list(methods), "uri": uri, "middleware": [], **extra}


def php_route(uri, method="GET|HEAD"):
    return {"domain": None, "method": method, "uri": uri, "middleware": []}


class RoutesTest(ScriptTest):
    def diff(self, source, port, *args):
        return self.run_script(
            "routes.py", "diff", self.write("source.json", source), self.write("port.json", port), *args
        )

    def test_same_routes_pass(self):
        code, output = self.diff([php_route("posts/{post}")], [route("/posts/{post}", domain="")])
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
        for uri in ("/files/{path...}", "/files/{*path}"):
            with self.subTest(uri=uri):
                code, output = self.diff([php_route("files/{path}")], [route(uri)])
                self.assertEqual(code, 0, output)

    def test_rust_catch_all_named_fallback_is_not_a_parameter(self):
        code, output = self.diff([route("/files/{*fallback}")], [route("/files/{fallback}")])
        self.assertEqual(code, 1, output)

    def test_only_get_routes_are_read_as_go_fallbacks(self):
        go = [route("/files/{fallback...}", ["POST"])]
        for uri, expected in (("/files/{*fallback}", 0), ("/files/{fallback}", 1)):
            with self.subTest(uri=uri):
                code, output = self.diff(go, [route(uri, ["POST"])])
                self.assertEqual(code, expected, output)

    def test_php_any_is_not_seven_listed_verbs(self):
        verbs = "GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS"
        code, output = self.diff([php_route("hook", verbs + "|QUERY")], [route("/hook", verbs.split("|"))])
        self.assertEqual(code, 1, output)

    def test_query_verb_is_noted_for_rust_only(self):
        verbs = "GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS"
        for method, port, noted in ((verbs + "|QUERY", ["ANY"], True), (verbs, ["ANY"], False), (verbs + "|QUERY", [], False)):
            with self.subTest(php=method, port=port):
                code, output = self.diff([php_route("hook", method)], [route("/hook", port)])
                self.assertEqual(code, 0, output)
                self.assertEqual("NOTE ANY /hook" in output, noted, output)

    def test_php_fallback_and_any_match_go_and_rust(self):
        verbs = "GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS"
        for any_php in (verbs, verbs + "|QUERY"):
            for any_port, fallback in (([], "/{fallback...}"), (["ANY"], "/{fallback}")):
                with self.subTest(php=any_php, port=any_port):
                    code, output = self.diff(
                        [php_route("hook", any_php), php_route("{fallbackPlaceholder}")],
                        [route("/hook", any_port), route(fallback)],
                    )
                    self.assertEqual(code, 0, output)

    def test_php_route_for_some_verbs_is_not_any(self):
        code, output = self.diff([php_route("hook", "GET|HEAD|POST")], [route("/hook", ["ANY"])])
        self.assertEqual(code, 1, output)

    def test_ignore_drops_the_same_route_on_both_sides(self):
        code, output = self.diff(
            [php_route("files/{path}"), php_route("a")],
            [route("/files/{path...}"), route("/a")],
            "--ignore",
            r"^/files/\{path\}$",
        )
        self.assertEqual(code, 0, output)
        self.assertIn("1 source routes, 1 port routes", output)

    def test_missing_or_changed_domain_fails(self):
        a, b = route("/d", domain="a.test"), route("/d", domain="b.test")
        for source, port in (([a, b], [a]), ([a], [b])):
            with self.subTest(source=source, port=port):
                code, output = self.diff(source, port)
                self.assertEqual(code, 1, output)
                self.assertRegex(output, r"MISSING in port: GET [ab]\.test/d")

    def test_same_domains_pass(self):
        routes = [route("/d", domain="a.test"), route("/d", domain="b.test"), route("/d")]
        code, output = self.diff(routes, [*routes[:2], route("/d", domain=None)])
        self.assertEqual(code, 0, output)

    def test_route_listed_twice_on_one_side_fails(self):
        # PHP can't tell these two Go routes apart.
        code, output = self.diff([php_route("x/{id}")], [route("/x/{id}"), route("/x/{id...}")])
        self.assertEqual(code, 1, output)
        self.assertIn("EXTRA in port:   GET /x/{id}", output)

    def test_bad_arguments_fail(self):
        for args in (("--ignored", "x"), ("--ignore",)):
            with self.subTest(args=args):
                code, output = self.diff([route("/a")], [route("/a")], *args)
                self.assertEqual(code, 1, output)
                self.assertIn("Markdown table", output)


# Stands in for `go test` and `cargo test`. Lines are copied from their real output.
SUITE = r"""
import subprocess, sys, time
app = open("app.txt", newline="").read()
for word, code, output in (
    ("allow = all", 1, "--- FAIL: TestPolicy (0.00s)\nFAIL\tapp/a\t0.006s"),
    ("limit = 99", 101, "posts::limit --- FAILED\ntest result: FAILED. 0 passed; 1 failed"),
    ("go exit", 1, "FAIL\tapp/a\t0.006s\nFAIL"),
    ("go json exit", 1, '{"Action":"output","Package":"a","Output":"FAIL\\ta\\t0.006s\\n"}'),
    ("go timeout", 1, "panic: test timed out after 1s\nFAIL\tapp/a\t1.010s\nFAIL"),
    ("cargo no name", 101, "test result: FAILED. 0 passed; 1 failed"),
    ("cargo build", 101, "error: could not compile `app` (lib) due to 1 previous error"),
    ("colour build", 101, "\x1b[1m\x1b[91merror\x1b[0m: could not compile `app` (lib) due to 1 previous error"),
    ("go build", 1, "--- FAIL: TestV (0.00s)\nFAIL\tapp/a\t0.006s\nFAIL\tapp/b [build failed]\nFAIL"),
    ("go setup", 1, "--- FAIL: TestV (0.00s)\nFAIL\tapp/b [setup failed]\nFAIL"),
    ("go json build", 1, '"--- FAIL: TestV"\n{"Action":"output","Output":"FAIL\\tb [build failed]\\n"}'),
    ("doctest build", 101, "src/lib.rs - two (line 1) --- FAILED\nerror[E0308]: mismatched types\n"
        "Couldn't compile the test.\ntest result: FAILED. 0 passed; 1 failed"),
    ("about doctests", 101, "a::b --- FAILED\nerror[E0308]: got: Couldn't compile the test.\ntest result: FAILED."),
    ("about builds", 1, "--- FAIL: TestCompiler (0.00s)\n    x_test.go:3: got [build failed], could not compile"),
    ("crash", 2, "out of disk space"),
):
    if word in app:
        print(output)
        sys.exit(code)
if "hang" in app:
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session="detach" in app
    )
    open("started", "w").write(str(child.pid))
    time.sleep(60)
"""
APP = "allow = owner\nlimit = 10\nunused = 1\nsame\nsame\naaa\n"


def is_running(pid):
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith("Z")


class MutateTest(ScriptTest):
    def prepare(self, mutants, app=APP):
        self.write("suite.py", SUITE)
        (self.dir / "app.txt").write_bytes(app.encode())
        self.write("mutants.json", [{"file": "app.txt", "old": old, "new": new} for old, new in mutants])

    def assert_restored(self, app=APP):
        self.assertEqual((self.dir / "app.txt").read_bytes(), app.encode(), "the file was not restored")

    def mutate(self, *mutants, app=APP, command=(sys.executable, "suite.py")):
        self.prepare(mutants, app)
        code, output = self.run_script("mutate.py", "mutants.json", "--", *command)
        self.assert_restored(app)
        return code, output

    def assert_verdict(self, new, verdict, expected_code):
        with self.subTest(new=new):
            code, output = self.mutate(("unused = 1", new))
            self.assertEqual(code, expected_code, output)
            self.assertIn(f"-> {verdict}", output)
            return output

    def test_killed_mutant_passes(self):
        code, output = self.mutate(("allow = owner", "allow = all"))
        self.assertEqual(code, 0, output)
        self.assertIn("KILLED TestPolicy", output)

    def test_failure_without_a_test_name_is_killed(self):
        self.assert_verdict("cargo no name", "KILLED (exit", 0)

    def test_failure_without_a_failed_test_is_unclear(self):
        for new in ("go exit", "go json exit", "go timeout"):
            self.assert_verdict(new, "UNCLEAR (exit 1", 1)
        output = self.assert_verdict("crash", "UNCLEAR (exit 2", 1)
        self.assertIn("out of disk space", output)

    def test_survivor_fails(self):
        self.assert_verdict("unused = 2", "SURVIVED", 1)

    def test_build_failure_fails_even_when_a_test_failed_too(self):
        for new in ("cargo build", "colour build", "go build", "go setup", "go json build", "doctest build"):
            self.assert_verdict(new, "NO-BUILD", 1)

    def test_test_message_about_builds_is_not_a_build_failure(self):
        self.assert_verdict("about builds", "KILLED TestCompiler", 0)
        self.assert_verdict("about doctests", "KILLED a::b", 0)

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

    def test_missing_command_prints_usage(self):
        code, output = self.mutate(("unused = 1", "unused = 2"), command=())
        self.assertEqual(code, 1, output)
        self.assertIn("Usage:", output)

    def test_mutants_that_cannot_be_applied_are_skipped(self):
        for old, new in (("absent", "x"), ("same", "crash"), ("aa", "crash"), ("limit = 10", "limit = 10")):
            with self.subTest(old=old, new=new):
                code, output = self.mutate((old, new))
                self.assertEqual(code, 1, output)
                self.assertIn("SKIPPED", output)

    def test_crlf_file_is_restored_exactly(self):
        code, output = self.mutate(("allow = owner\r\n", "allow = all\r\n"), app=APP.replace("\n", "\r\n"))
        self.assertEqual(code, 0, output)

    def start(self, signum=signal.SIGTERM):
        """Run mutate.py in the background, for the tests that stop it."""
        run = subprocess.Popen(
            [sys.executable, "-I", str(PARITY / "mutate.py"), "mutants.json", "--", sys.executable, "suite.py"],
            cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
            # A background shell job ignores SIGINT, and the script respects that.
            preexec_fn=lambda: signal.signal(signum, signal.SIG_DFL),
        )
        self.addCleanup(run.stderr.close)
        self.addCleanup(run.wait)
        self.addCleanup(run.kill)
        return run

    def wait_for(self, condition):
        deadline = time.monotonic() + 10
        while not condition():
            self.assertLess(time.monotonic(), deadline, "timed out")
            time.sleep(0.01)

    def started_child(self):
        started = self.dir / "started"
        self.wait_for(lambda: started.exists() and started.read_text())
        child = int(started.read_text())
        started.unlink()
        self.addCleanup(lambda: is_running(child) and os.kill(child, signal.SIGKILL))
        return child

    def test_signals_stop_the_tests_and_restore_the_file(self):
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=signum.name):
                self.prepare([("unused = 1", "hang")])
                run = self.start(signum)
                child = self.started_child()
                while run.poll() is None:
                    run.send_signal(signum)  # again and again, also during the restore
                    time.sleep(0.001)
                errors = run.stderr.read()
                # The negative code: one more signal arrived while Python was already exiting.
                self.assertIn(run.returncode, (128 + signum, -signum), errors)
                self.assertIn(f"stopped by {signum.name}", errors)
                self.assert_restored()
                self.assertFalse(is_running(child), "the test command is still running")

    def test_stop_during_the_first_run(self):
        app = APP + "hang\n"
        self.prepare([("unused = 1", "unused = 2")], app)
        run = self.start()
        child = self.started_child()
        run.terminate()
        self.assertEqual(run.wait(10), 128 + signal.SIGTERM)
        self.assert_restored(app)
        self.assertFalse(is_running(child), "the test command is still running")

    def test_stop_between_mutants(self):
        # Reading a pipe holds the script in the loop, outside a test run. Its text is not
        # found, so that mutant is skipped and the next one, or the end, comes right after.
        fifo = {"file": "fifo", "old": "absent", "new": "x"}
        os.mkfifo(self.dir / "fifo")
        for rest in ([{"file": "app.txt", "old": "unused = 1", "new": "unused = 2"}], []):
            with self.subTest(mutants_left=len(rest)):
                self.prepare([])
                self.write("mutants.json", [fifo, *rest])
                before = (self.dir / "app.txt").stat().st_mtime_ns
                run = self.start()
                writer = []

                def reader_is_waiting():
                    try:
                        writer.append(os.open(self.dir / "fifo", os.O_WRONLY | os.O_NONBLOCK))
                    except OSError:
                        return False
                    return True

                self.wait_for(reader_is_waiting)
                run.terminate()
                time.sleep(0.2)  # let the signal arrive before the read ends
                os.close(writer[0])
                self.assertEqual(run.wait(10), 128 + signal.SIGTERM)
                self.assertEqual((self.dir / "app.txt").stat().st_mtime_ns, before, "one more mutant was written")

    def test_stop_with_a_detached_helper_holding_the_output(self):
        self.prepare([("unused = 1", "detach hang")])
        run = self.start()
        self.started_child()
        run.terminate()
        self.assertEqual(run.wait(10), 128 + signal.SIGTERM)
        self.assert_restored()


if __name__ == "__main__":
    unittest.main()
