#!/usr/bin/env python3
"""Mutation check: prove the ported tests can fail.

Usage: python3 -I mutate.py <mutants.json> -- <test command...>
  e.g. python3 -I mutate.py mutants.json -- go test ./tests/... -count=1
       python3 -I mutate.py mutants.json -- cargo test --quiet

mutants.json: [{"file": "handlers/posts/posts.go", "old": "exact text", "new": "replacement",
                "label": "policy allows all"}, ...]
The command first runs once without mutants and must pass, or nothing it says about a mutant
counts. Then each mutant replaces `old`, which must occur exactly once in the file, runs the
command from the current directory, and restores the file (always, even on Ctrl-C).

Verdicts:
  KILLED <tests>  the command failed with test failures; lists the failing tests
  SURVIVED        the command passed: no test covers this behaviour (or the mutant is
                  equivalent; say which in the report)
  NO-BUILD        the mutant didn't compile. It is NOT a survivor: rewrite it so it compiles.
  SKIPPED         the mutant was not applied: `old` is missing or not unique, or equals `new`
Exit 1 when the list is empty, the unmutated command fails, or any mutant isn't KILLED.
"""
import json
import re
import subprocess
import sys

if "--" not in sys.argv or sys.argv.index("--") != 2:
    sys.exit(__doc__)
mutants = json.load(open(sys.argv[1]))
command = sys.argv[3:]

# Go: "--- FAIL: TestX", "[build failed]", "[setup failed]".
# Rust: "test tests::x ... FAILED" ("tests::x --- FAILED" with --quiet), "error[E0", "could not compile".
FAIL_RE = re.compile(r"--- FAIL: (\S+)|^test (\S+) \.\.\. FAILED|^(\S.*) --- FAILED$", re.M)
BUILD_RE = re.compile(r"\[build failed\]|\[setup failed\]|could not compile|^error\[E\d+\]", re.M)


def run_command():
    """Run the test command; return its exit code, output and failing test names."""
    try:
        run = subprocess.run(command, capture_output=True, text=True)
    except OSError as error:
        sys.exit(f"can't run the test command: {error}")
    output = run.stdout + run.stderr
    return run.returncode, output, sorted({"".join(names) for names in FAIL_RE.findall(output)})


if not mutants:
    sys.exit("no mutants to check")
code, output, failed = run_command()
if code != 0 or failed:
    sys.exit(f"{output[-2000:]}\nthe test command must pass before mutating (exit {code}); no mutant was run")

bad = 0
for m in mutants:
    path, old, new = m["file"], m["old"], m["new"]
    label = m.get("label", f"{path}: {old[:30]}")
    original = open(path).read()
    count = original.count(old)
    if count != 1 or old == new:
        reason = "old and new are the same" if old == new else f"text found {count} times in {path}, expected 1"
        print(f"{label:32s} -> SKIPPED ({reason})")
        bad += 1
        continue
    try:
        open(path, "w").write(original.replace(old, new))
        code, output, failed = run_command()
        if failed:
            print(f"{label:32s} -> KILLED {', '.join(failed)}")
        elif BUILD_RE.search(output):
            print(f"{label:32s} -> NO-BUILD (rewrite the mutant)")
            bad += 1
        elif code != 0:
            print(f"{label:32s} -> KILLED (exit {code}, no test names parsed)")
        else:
            print(f"{label:32s} -> SURVIVED")
            bad += 1
    finally:
        open(path, "w").write(original)

sys.exit(1 if bad else 0)
