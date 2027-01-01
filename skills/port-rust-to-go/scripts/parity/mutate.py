#!/usr/bin/env python3
"""Mutation check: prove the ported tests can fail.

Usage: python3 -I mutate.py <mutants.json> -- <test command...>
  e.g. python3 -I mutate.py mutants.json -- go test ./tests/... -count=1
       python3 -I mutate.py mutants.json -- cargo test --quiet

mutants.json: [{"file": "handlers/posts/posts.go", "old": "exact text", "new": "replacement",
                "label": "policy allows all"}, ...]
The command first runs once without mutants and must pass, or nothing it says about a mutant
counts. Then each mutant replaces `old`, which must occur exactly once in the file, runs the
command from the current directory, and restores the file byte for byte. Ctrl-C, SIGTERM and
SIGHUP stop the tests and restore the file too. SIGKILL can't be handled: after one, check
the file yourself. `old` is matched as is, so a CRLF file needs "\\r\\n" in it.

Verdicts:
  KILLED <tests>  a test failed: the output names it, or has Rust's "test result: FAILED"
  SURVIVED        the command passed: no test covers this behaviour (or the mutant is
                  equivalent; say which in the report)
  NO-BUILD        the mutant, or a doctest that uses it, didn't compile. It is NOT a survivor:
                  rewrite it so it compiles.
  UNCLEAR         the command failed, but its output doesn't show that a test did, such as a Go
                  timeout or an exit in TestMain. Prints the end of the output: read it to decide.
  SKIPPED         the mutant was not applied: `old` is missing or not unique, or equals `new`
Exit 1 when the list is empty, the unmutated command fails, or any mutant isn't KILLED.
"""
import json
import os
import re
import signal
import subprocess
import sys

if len(sys.argv) < 4 or sys.argv[2] != "--":
    sys.exit(__doc__)
mutants = json.load(open(sys.argv[1]))
command = sys.argv[3:]

# Go: "--- FAIL: TestX". Rust: "test tests::x ... FAILED", or "tests::x --- FAILED" with --quiet.
NAME_RE = re.compile(r"--- FAIL: (\S+)|^test (\S+) \.\.\. FAILED|^(\S.*) --- FAILED$", re.M)
# Go's "FAIL<tab>package" is no proof: it also prints that when no test ran.
FAIL_RE = re.compile(r"^test result: FAILED", re.M)
# Whole tool lines only, so a test that talks about build failures doesn't match.
# Go (with -json the line is in the "Output" field), cargo, and rustdoc for a doctest.
BUILD_RE = re.compile(
    r'^(?:\{.*"Output":")?FAIL(?:\t|\\t)\S+ \[(?:build|setup) failed\]'
    r"|^error: could not compile `[^`]+` \("
    r"|^Couldn't compile the test\.$",
    re.M,
)

stopped = 0  # the signal that asked us to stop
tests = None  # the running test command


def kill_tests():
    if tests and tests.returncode is None:
        try:
            os.killpg(tests.pid, signal.SIGKILL)  # the whole group: go and cargo start test binaries
        except OSError:
            pass  # already gone


def stop(signum, frame):
    # Don't raise: that could interrupt the restore and leave a truncated file.
    global stopped
    stopped = stopped or signum
    kill_tests()


def exit_if_stopped():
    if stopped:
        print(f"stopped by {signal.Signals(stopped).name}; no file is left mutated", file=sys.stderr)
        sys.exit(128 + stopped)


def run_command():
    """Run the test command; return (verdict, detail, output)."""
    global tests
    try:
        tests = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace",
            start_new_session=True,
        )
    except OSError as error:
        sys.exit(f"can't run the test command: {error}")
    if stopped:  # the signal came before `tests` was set
        kill_tests()
    while True:
        try:
            output = "".join(tests.communicate(timeout=0.5))
            break
        except subprocess.TimeoutExpired:
            # A helper that left the process group can hold the pipes open. Don't wait for it.
            if stopped:
                tests.wait()
                return "UNCLEAR", "(stopped)", ""
    output = re.sub(r"\x1b\[[0-9;]*m", "", output)
    names = sorted({"".join(groups) for groups in NAME_RE.findall(output)})
    exit_code = f"exit {tests.returncode}"
    if BUILD_RE.search(output):  # first: other packages may still run, and fail
        return "NO-BUILD", "(rewrite the mutant)", output
    if names:
        return "KILLED", ", ".join(names), output
    if FAIL_RE.search(output):
        return "KILLED", f"({exit_code}, no test names parsed)", output
    if tests.returncode != 0:
        return "UNCLEAR", f"({exit_code}, the output shows no failed test)", output
    return "SURVIVED", "", output


for name in ("SIGINT", "SIGTERM", "SIGHUP"):
    signum = getattr(signal, name, None)
    if signum and signal.getsignal(signum) != signal.SIG_IGN:  # keep nohup working
        signal.signal(signum, stop)

if not mutants:
    sys.exit("no mutants to check")
verdict, _, output = run_command()
exit_if_stopped()
if verdict != "SURVIVED":
    sys.exit(f"{output[-2000:]}\nthe test command must pass before mutating (exit {tests.returncode}); no mutant was run")

bad = 0
for m in mutants:
    exit_if_stopped()
    path, old, new = m["file"], m["old"].encode(), m["new"].encode()
    label = m.get("label", f"{path}: {m['old'][:30]}")
    with open(path, "rb") as file:
        original = file.read()
    count = len(re.findall(b"(?=" + re.escape(old) + b")", original))  # counts overlaps too
    if count != 1 or old == new:
        reason = "old and new are the same" if old == new else f"text found {count} times in {path}, expected 1"
        print(f"{label:32s} -> SKIPPED ({reason})")
        bad += 1
        continue
    try:
        with open(path, "wb") as file:
            file.write(original.replace(old, new))
        verdict, detail, output = run_command()
    finally:
        with open(path, "wb") as file:
            file.write(original)
    exit_if_stopped()
    print(f"{label:32s} -> {verdict} {detail}".rstrip())
    if verdict == "UNCLEAR":
        print(output[-2000:])
    bad += verdict != "KILLED"

exit_if_stopped()
sys.exit(1 if bad else 0)
