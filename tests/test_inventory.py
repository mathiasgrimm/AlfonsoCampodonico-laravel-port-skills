"""Regression tests for the Go/Rust inventory.sh, with a stub `go` so no toolchain is needed."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GO_STUB = """#!/bin/sh
[ "$1" = run ] && echo '[{"methods":["GET","HEAD"],"uri":"/posts","name":"posts.index"}]'
"""
GO_MOD = """module app

require go.laravel.com v0.7.0

require\texample.com/single v1.0.0

require (
\texample.com/block v1.0.0

\t// a comment
\texample.com/indirect v1.0.0
\texample.com/hidden v1.0.0 // indirect
)
"""


class InventoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as temp:
            Path(temp, "go.mod").write_text(GO_MOD)
            Path(temp, "go").write_text(GO_STUB)
            Path(temp, "go").chmod(0o755)
            env = {**os.environ, "PATH": f"{temp}{os.pathsep}{os.environ['PATH']}"}
            script = "skills/port-go-to-rust/scripts/inventory.sh"  # relative: it used to lose the routes
            run = subprocess.run(["bash", script, temp], cwd=ROOT, env=env, capture_output=True, text=True, check=True)
        cls.output = run.stdout

    def test_routes_are_listed_with_a_relative_script_path(self):
        self.assertIn("| GET | /posts | posts.index |", self.output)

    def test_go_mod_requires_are_read(self):
        self.assertIn("- require go.laravel.com v0.7.0", self.output)
        dependencies = self.output.split("## Non-framework dependencies")[1].splitlines()
        self.assertEqual(
            [line for line in dependencies if line.startswith("-")],
            ["- example.com/single v1.0.0", "- example.com/block v1.0.0", "- example.com/indirect v1.0.0"],
        )


if __name__ == "__main__":
    unittest.main()
