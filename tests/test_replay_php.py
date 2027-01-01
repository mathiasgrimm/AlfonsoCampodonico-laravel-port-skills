"""Regression test for replay.php, against a stub PHP app that answers with the body it received."""
import json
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
    public function handle($content) { $this->content = $content; $this->headers = $this; return $this; }
    public function get() { return 'application/json'; }
    public function getStatusCode() { return 200; }
    public function getContent() { return $this->content; }
    public function terminate() {}
};
"""


@unittest.skipUnless(shutil.which("php"), "needs php")
class ReplayPhpTest(unittest.TestCase):
    def test_body_is_sent_as_recorded(self):
        body = '{"empty":{},"nested":{"list":[],"object":{}},"price":10.0}'
        with tempfile.TemporaryDirectory() as temp:
            for path, content in {
                "vendor/autoload.php": AUTOLOAD,
                "bootstrap/app.php": APP,
                "requests.json": f'[{{"m":"POST","u":"/a","b":{body}}}]',
            }.items():
                Path(temp, path).parent.mkdir(exist_ok=True)
                Path(temp, path).write_text(content)
            run = subprocess.run(
                ["php", "-d", "display_errors=stderr", REPLAY, temp, Path(temp, "requests.json")],
                capture_output=True, text=True, check=True,
            )
        self.assertEqual(json.loads(run.stdout)[0]["body"], body)


if __name__ == "__main__":
    unittest.main()
