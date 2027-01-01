"""versions.json and the README table must name the same versions."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class VersionsTest(unittest.TestCase):
    def test_readme_and_versions_json_agree(self):
        rows = re.findall(r"^\| `(port-[\w-]+)` \| .* ([\d.]+) \| .* ([\d.]+) \|$",
                          (ROOT / "README.md").read_text(), re.M)
        readme = {skill: {"from": source, "to": target} for skill, source, target in rows}
        self.assertEqual(json.loads((ROOT / "versions.json").read_text()), readme)


if __name__ == "__main__":
    unittest.main()
