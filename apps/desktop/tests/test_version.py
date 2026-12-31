"""One version for the whole project: APP_VERSION in app.py (the bundle and the About page read it) and package.json."""

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def app_version() -> str:
    tree = ast.parse((ROOT / "apps/desktop/app.py").read_text(encoding="utf-8"))
    return next(
        n.value.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "APP_VERSION"
    )


class VersionTest(unittest.TestCase):
    def test_package_json_matches_app_version(self):
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertEqual(
            package["version"], app_version(), "bump APP_VERSION in apps/desktop/app.py and package.json together"
        )

    def test_every_other_copy_matches_app_version(self):
        version = app_version()
        copies = {
            "package-lock.json": f'"version": "{version}"',
            "apps/mcp/server.ts": f"name: 'prompta', version: '{version}'",
            "scripts/build/build-app.sh": f"<key>CFBundleShortVersionString</key><string>{version}</string>",
            "README.md": f"badge/Version-{version}-",
        }
        for path, expected in copies.items():
            with self.subTest(path=path):
                self.assertIn(expected, (ROOT / path).read_text(encoding="utf-8"))

    def test_version_is_semver(self):
        parts = app_version().split(".")
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(part.isdigit() for part in parts))


if __name__ == "__main__":
    unittest.main()
