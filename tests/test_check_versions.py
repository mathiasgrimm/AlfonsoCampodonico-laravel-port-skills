"""The nightly check, without network: fetch() and github() are replaced."""
import contextlib
import importlib.util
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parent.parent / ".github/scripts/check_versions.py"
spec = importlib.util.spec_from_file_location("check_versions", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def archive(files):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        for name, text in files.items():
            member = tarfile.TarInfo(f"package-1.0/{name}")
            member.size = len(text.encode())
            tar.addfile(member, io.BytesIO(text.encode()))
    return data.getvalue()


class CheckTest(unittest.TestCase):
    def setUp(self):
        check.releases.cache_clear()
        check.source.cache_clear()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "versions.json").write_text(json.dumps({
            "port-laravel-to-rust": {"from": "13.50.0", "to": "0.7.0"},
            "port-laravel-to-go": {"from": "13.50.0", "to": "0.7.0"},
        }))
        tags = b"003e1f0c refs/tags/v0.7.0\n"
        self.web = {
            "packagist": self.packagist("v13.50.0"),
            "index.crates.io": b'{"vers": "0.7.0", "yanked": false}\n',
            "go-framework.git": tags,
            "laravel/rust.git": tags,
            "laravel/go.git": tags,
            "static.crates.io": archive({"docs/queues.md": '<a name="job-names"></a>', "src/serve.rs": "fn serve() {}"}),
            "codeload": archive({"docs/queues.md": "", "serve.go": "func Serve() {}"}),
        }

    @staticmethod
    def packagist(*versions):
        return json.dumps({"packages": {"laravel/framework": [{"version": v} for v in versions]}}).encode()

    def skill(self, text):
        folder = self.root / "skills/port-laravel-to-rust"
        folder.mkdir(parents=True)
        (folder / "map.md").write_text(text)

    def run_check(self, expected_code):
        """Run with --issue on a repo without issues. Returns the text and the calls to GitHub."""
        def fetch(url):
            answer = next(answer for part, answer in self.web.items() if part in url)
            if isinstance(answer, Exception):
                raise answer
            return answer

        github = mock.Mock(side_effect=lambda path, *_, **__: [] if path.startswith("/issues?") else {"has_issues": True})
        output = io.StringIO()
        with mock.patch.multiple(check, ROOT=self.root, fetch=fetch, github=github), \
                mock.patch("sys.argv", ["check_versions.py", "--issue"]), contextlib.redirect_stdout(output):
            self.assertEqual(check.main(), expected_code, output.getvalue())
        return output.getvalue(), github.mock_calls

    def test_a_newer_patch_is_drift(self):
        self.web["packagist"] = self.packagist("v13.50.1", "v13.50.0")
        text, calls = self.run_check(1)
        self.assertIn("## Patch\n\n- Laravel PHP, checked against 13.50.0: [13.50.1]", text)
        self.assertEqual(calls[-1].args, ("/issues", "POST"))

    def test_an_older_line_a_prerelease_and_a_lagging_skeleton_are_not_drift(self):
        self.web["packagist"] = self.packagist("v14.0.0-beta.1", "v12.99.0", "v13.50.0")
        self.web["laravel/go.git"] = b"003e1f0c refs/tags/v0.6.0\n"
        self.run_check(0)

    def test_an_outage_or_nonsense_is_an_error_and_leaves_the_issue_alone(self):
        self.web["packagist"] = self.packagist("v14.0.0", "v13.50.0")  # drift must not hide it
        for server, answer in (("go-framework.git", OSError("down")), ("go-framework.git", b"<html>"),
                               ("go-framework.git", b"refs/tags/v0.1.0\n"), ("static.crates.io", archive({}))):
            with self.subTest(server=server, answer=answer), mock.patch.dict(self.web, {server: answer}):
                check.releases.cache_clear()
                check.source.cache_clear()
                text, calls = self.run_check(2)
                self.assertIn("Couldn't check", text)
                self.assertNotIn("14.0.0", text)
                self.assertEqual(calls, [])

    def test_citations_that_are_gone_are_found(self):
        self.skill("# Queues (docs: queues.md, gone.md)\n"
                   "`rust:crate/laravel-rust/src/serve.rs` `serve`, `vanished`; "
                   "rust:docs/queues.md #job-names, #no-heading; `rust:crate/laravel-rust/src/gone.rs` `x`")
        text, _ = self.run_check(1)
        self.assertEqual([line for line in text.splitlines() if line.startswith("- ")], [
            "- `vanished` in `rust:crate/laravel-rust/src/serve.rs` (port-laravel-to-rust)",
            "- `#no-heading` in `rust:docs/queues.md` (port-laravel-to-rust)",
            "- `rust:crate/laravel-rust/src/gone.rs` (port-laravel-to-rust)",
            "- `rust:docs/gone.md` (port-laravel-to-rust)",
        ])

    def test_a_crate_that_the_newest_release_dropped_is_gone(self):
        self.web = {"laravel-rust-mail": b'{"vers": "0.6.0", "yanked": false}\n'} | self.web
        self.skill("`rust:crate/laravel-rust-mail/src/serve.rs` `serve`")
        text, _ = self.run_check(1)
        self.assertIn("- `rust:crate/laravel-rust-mail/src/serve.rs` (", text)

    def test_a_feature_called_missing_that_arrived_is_found(self):
        self.web["codeload"] = archive({"docs/models.md": "models.User.WithTrashed()"})
        text, _ = self.run_check(1)
        self.assertIn('see "Soft deletes" in `port-laravel-to-go`', text)

    def test_the_issue_is_written_only_when_its_text_changes(self):
        cases = [
            ("same text", "A\n\nB", "A\r\n\r\nB\r\n", None),
            ("new text", "A", "B", {"body": "A", "state": "open"}),
            ("all well again", None, "B", {"body": check.UP_TO_DATE, "state": "closed"}),
            ("still well", None, check.UP_TO_DATE, None),
        ]
        for name, text, body, expected in cases:
            with self.subTest(name):
                github = mock.Mock(side_effect=[
                    {"has_issues": True}, [{"number": 7, "title": check.TITLE, "body": body}], {}])
                with mock.patch.object(check, "github", github):
                    check.update_issue(text)
                writes = github.mock_calls[2:]
                self.assertEqual(writes, [mock.call("/issues/7", "PATCH", **expected)] if expected else [])


if __name__ == "__main__":
    unittest.main()
