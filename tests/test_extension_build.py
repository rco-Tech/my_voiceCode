"""Browser extension build tests. No browser needed.

Run: python -m unittest discover -s tests
"""

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUILD = REPO / "platforms" / "browser-extension" / "build.py"


class ExtensionBuildTest(unittest.TestCase):
    def test_build_bundles_the_shared_page_and_manifest(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "extension"
            proc = subprocess.run(
                [sys.executable, str(BUILD), "--out", str(out)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            index = (REPO / "shared" / "web" / "index.html").read_text(encoding="utf-8")
            version = re.search(r'app\.js\?v=(\d+)', index).group(1)
            manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["manifest_version"], 3)
            self.assertEqual(manifest["version"], version)
            self.assertEqual(manifest["side_panel"]["default_path"], "sidepanel.html")
            self.assertEqual(manifest["background"]["service_worker"], "background.js")
            for permission in ("sidePanel", "storage", "cookies", "tabs"):
                self.assertIn(permission, manifest["permissions"])
            self.assertIn("http://127.0.0.1/*", manifest["host_permissions"])
            self.assertIn("toggle-call", manifest["commands"])
            self.assertIn("toggle-mute", manifest["commands"])

            page = (out / "sidepanel.html").read_text(encoding="utf-8")
            self.assertIn('src="extension-boot.js"', page)
            self.assertIn('href="extension.css"', page)
            self.assertIn('id="version"', page)
            self.assertNotIn("/app.js", page)
            self.assertNotIn("/manifest.webmanifest", page)
            self.assertNotIn('href="/icons/', page)
            css = (out / "extension.css").read_text(encoding="utf-8")
            self.assertNotRegex(css, r"#version\s*\{[^}]*display\s*:\s*none")
            self.assertEqual(
                (out / "app.js").read_bytes(),
                (REPO / "shared" / "web" / "app.js").read_bytes(),
            )
            self.assertEqual(
                (out / "mic-worklet.js").read_bytes(),
                (REPO / "shared" / "web" / "mic-worklet.js").read_bytes(),
            )
            for name in (
                "background.js", "extension-boot.js", "extension.css",
                "mic.html", "mic.js", "mic.css",
                "icons/icon-16.png", "icons/icon-32.png", "icons/icon-48.png",
                "icons/icon-128.png", "icons/icon-180.png", "icons/icon-192.png",
            ):
                self.assertTrue((out / name).is_file(), name)
            mic_page = (out / "mic.html").read_text(encoding="utf-8")
            self.assertIn('src="mic.js"', mic_page)
            self.assertIn('id="mic-allow"', mic_page)


if __name__ == "__main__":
    unittest.main()
