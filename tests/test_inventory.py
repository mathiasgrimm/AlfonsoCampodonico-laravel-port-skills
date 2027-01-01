"""Regression tests for the Go/Rust inventory.sh, with a stub `go` so no toolchain is needed."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = "skills/port-go-to-rust/scripts/inventory.sh"
GO_STUB = """#!/bin/sh
[ "$1" = run ] && echo '[{"methods":["GET","HEAD"],"uri":"/posts","name":"posts.index"}]'
"""


class InventoryTest(unittest.TestCase):
    def inventory(self, script, go_mod):
        with tempfile.TemporaryDirectory() as temp:
            app, stubs = Path(temp, "app"), Path(temp, "bin")
            app.mkdir()
            stubs.mkdir()
            (app / "go.mod").write_text(go_mod)
            (stubs / "go").write_text(GO_STUB)
            (stubs / "go").chmod(0o755)
            env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}"}
            run = subprocess.run(["bash", script, str(app)], cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def test_routes_are_listed_by_absolute_and_relative_path(self):
        for script in (str(ROOT / SCRIPT), SCRIPT):
            with self.subTest(script=script):
                output = self.inventory(script, "module app\n\nrequire go.laravel.com v0.7.0\n")
                self.assertIn("| GET | /posts | posts.index |", output)

    def test_require_block_is_read(self):
        output = self.inventory(
            SCRIPT,
            "module app\n\nrequire (\n\tgo.laravel.com v0.7.0\n\n\t// pinned\n\texample.com/a v1.0.0\n"
            "\texample.com/b v1.0.0 // indirect\n)\n",
        )
        self.assertIn("go.laravel.com v0.7.0", output)
        self.assertIn("- example.com/a v1.0.0", output)
        self.assertNotIn("example.com/b", output)
        self.assertNotRegex(output, r"(?m)^- (//.*| *)$")

    def test_single_line_requires_are_read(self):
        output = self.inventory(
            SCRIPT,
            "module app\n\nrequire go.laravel.com v0.7.0\n\nrequire example.com/a v1.0.0\n\n"
            "require example.com/b v1.0.0 // indirect\n",
        )
        self.assertIn("go.laravel.com v0.7.0", output)
        self.assertIn("- example.com/a v1.0.0", output)
        self.assertNotIn("example.com/b", output)

    def test_only_the_indirect_comment_hides_a_dependency(self):
        output = self.inventory(
            SCRIPT,
            "module app\n\nrequire\tgo.laravel.com v0.7.0\n\nrequire\texample.com/a v1.0.0\n\n"
            "require example.com/indirect v1.0.0\n\nrequire (\n\texample.com/indirect2 v1.0.0\n"
            "\texample.com/b v1.0.0 // indirect; pinned\n)\n",
        )
        self.assertRegex(output, r"- require\s+go\.laravel\.com v0\.7\.0")
        self.assertIn("- example.com/a v1.0.0", output)
        self.assertIn("- example.com/indirect v1.0.0", output)
        self.assertIn("- example.com/indirect2 v1.0.0", output)
        self.assertNotIn("example.com/b", output)


if __name__ == "__main__":
    unittest.main()
