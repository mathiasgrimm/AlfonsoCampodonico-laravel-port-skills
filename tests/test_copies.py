"""Each skill folder is self-contained, so shared files are duplicated. Keep the copies identical."""
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"
ALL = ("port-go-to-rust", "port-laravel-to-go", "port-laravel-to-rust", "port-rust-to-go")
GO_RUST = ("port-go-to-rust", "port-rust-to-go")
SHARED = {
    "scripts/parity/compare.py": ALL,
    "scripts/parity/mutate.py": ALL,
    "scripts/parity/routes.py": ALL,
    "scripts/parity/replay_test.go": ("port-laravel-to-go", *GO_RUST),
    "scripts/parity/replay_test.rs": ("port-laravel-to-rust", *GO_RUST),
    "scripts/parity/replay.php": ("port-laravel-to-go", "port-laravel-to-rust"),
    "scripts/parity/token_check.php": ("port-laravel-to-go", "port-laravel-to-rust"),
    "scripts/parity/php_app.php": ("port-laravel-to-go", "port-laravel-to-rust"),
    "scripts/inventory.sh": GO_RUST,
    "references/go-rust-map.md": GO_RUST,
}


class CopiesTest(unittest.TestCase):
    def test_copies_are_identical(self):
        for path, skills in SHARED.items():
            first = (SKILLS / skills[0] / path).read_bytes()
            for skill in skills[1:]:
                with self.subTest(path=path, skill=skill):
                    self.assertTrue((SKILLS / skill / path).read_bytes() == first, f"differs from {skills[0]}")


if __name__ == "__main__":
    unittest.main()
