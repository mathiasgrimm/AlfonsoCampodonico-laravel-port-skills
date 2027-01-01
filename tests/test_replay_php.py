"""Regression tests for replay.php, against a stub PHP app that answers with the body it received."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPLAY = Path(__file__).resolve().parent.parent / "skills/port-laravel-to-rust/scripts/parity/replay.php"
AUTOLOAD = """<?php
namespace Illuminate\\Http;

class Request
{
    public static function create($uri, $method, $parameters, $cookies, $files, $server, $content)
    {
        return $content;
    }
}
"""
APP = """<?php
return new class {
    public $headers;
    private $content;

    public function make() { return $this; }
    public function instance() {}
    public function afterBootstrapping() {}
    public function bootstrap() { fwrite(STDERR, 'booted'); }
    public function connection() { return $this; }
    public function getConfig($key) { return $key === 'database' ? '/copy.sqlite' : null; }
    public function handle($content) { $this->content = $content; $this->headers = $this; return $this; }
    public function get() { return 'application/json'; }
    public function getStatusCode() { return 200; }
    public function getContent() { return $this->content; }
    public function terminate() {}
};
"""


# In CI a missing PHP has to fail.
@unittest.skipUnless(shutil.which("php") or "CI" in os.environ, "needs php")
class ReplayPhpTest(unittest.TestCase):
    def replay(self, body, parity_env):
        with tempfile.TemporaryDirectory() as temp:
            for path, content in {
                "vendor/autoload.php": AUTOLOAD,
                "bootstrap/app.php": APP,
                "requests.json": f'[{{"m":"POST","u":"/a","b":{body}}}]',
            }.items():
                Path(temp, path).parent.mkdir(exist_ok=True)
                Path(temp, path).write_text(content)
            return subprocess.run(
                ["php", "-d", "display_errors=stderr", REPLAY, temp, Path(temp, "requests.json")],
                capture_output=True, text=True,
                env={"PATH": os.environ["PATH"], "PARITY_ENV": parity_env},
            )

    def test_body_is_sent_as_recorded(self):
        body = '{"empty":{},"nested":{"list":[],"object":{}},"price":10.0,"path":"a/é"}'
        run = self.replay(body, "DB_DATABASE=/copy.sqlite")
        self.assertEqual(json.loads(run.stdout)[0]["body"], body)

    def test_another_database_than_the_copy_is_refused(self):
        run = self.replay("{}", "DB_DATABASE=/other.sqlite")
        self.assertEqual((run.returncode, run.stdout), (1, ""))
        self.assertIn("/copy.sqlite", run.stderr)

    def test_a_missing_database_is_refused(self):
        run = self.replay("{}", "")
        self.assertEqual((run.returncode, run.stdout), (1, ""))
        self.assertIn("DB_DATABASE", run.stderr)
        self.assertNotIn("booted", run.stderr)


if __name__ == "__main__":
    unittest.main()
