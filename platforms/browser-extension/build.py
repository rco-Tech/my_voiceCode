#!/usr/bin/env python3
"""Build the Chromium side-panel extension into an unpacked folder.

Copies the shared web page/client into the extension and rewrites the page to
load extension-boot.js (which supplies the bridge URL/token header) instead of
the PWA's relative-URL setup. No third-party packages are needed.

  python platforms/browser-extension/build.py
  python platforms/browser-extension/build.py --out some/folder
"""

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SHARED = REPO / "shared"
WEB = SHARED / "web"
MANIFEST = HERE / "manifest.json"


def build(out_dir):
    out_dir = Path(out_dir).resolve()
    index_path = WEB / "index.html"
    index = index_path.read_text(encoding="utf-8")
    match = re.search(r'<script src="/app\.js\?v=(\d+)"></script>', index)
    if not match:
        raise SystemExit("Could not find the /app.js?v=N script tag in shared/web/index.html")
    version = match.group(1)

    page = index
    page = re.sub(r'^\s*<link rel="manifest"[^>]*>\s*$\n?', "", page, count=1, flags=re.M)
    page = page.replace('href="/icons/', 'href="icons/')
    page = page.replace(match.group(0), '<script src="extension-boot.js"></script>')
    page = page.replace("</head>", '<link rel="stylesheet" href="extension.css" />\n</head>', 1)
    if "/manifest.webmanifest" in page or "/app.js" in page:
        raise SystemExit("Extension page still has a PWA-only absolute reference")

    if out_dir.exists():
        shutil.rmtree(out_dir)
    (out_dir / "icons").mkdir(parents=True)

    for name in (
        "background.js", "extension-boot.js", "extension.css",
        "mic.html", "mic.js", "mic.css",
    ):
        shutil.copy2(HERE / name, out_dir / name)
    shutil.copy2(WEB / "app.js", out_dir / "app.js")
    shutil.copy2(WEB / "mic-worklet.js", out_dir / "mic-worklet.js")
    (out_dir / "sidepanel.html").write_text(page, encoding="utf-8")

    for icon in (HERE / "icons").glob("*.png"):
        shutil.copy2(icon, out_dir / "icons" / icon.name)
    for icon in ("icon-180.png", "icon-192.png"):
        source = WEB / "icons" / icon
        if source.is_file():
            shutil.copy2(source, out_dir / "icons" / icon)

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["version"] = version
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return out_dir, version


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(HERE / "dist"), help="output folder (default: platforms/browser-extension/dist)")
    args = parser.parse_args(argv)
    out_dir, version = build(args.out)
    print(f"Built my voiceCode extension v{version} at {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
