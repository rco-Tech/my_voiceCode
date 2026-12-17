"""macOS platform tests. OS calls are faked; path rules run on real paths.

These tests run on every OS; the real macOS installer is tested in
test_macos_install.py on macOS runners.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
BRIDGE_DIR = REPO / "shared" / "bridge"
if str(BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(BRIDGE_DIR))

spec = importlib.util.spec_from_file_location("bridge_for_macos_tests", BRIDGE_DIR / "server.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def completed(args=None, code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args or ["/usr/bin/open"], code, stdout, stderr)


class MacWordingTest(unittest.TestCase):
    def setUp(self):
        self.macos = bridge.load_platform("macos")
        self.android = bridge.load_platform("android")

    def test_wording_is_for_macos(self):
        self.assertEqual(self.macos.NAME, "macos")
        self.assertIn("Mac", self.macos.DEVICE)
        self.assertEqual(self.macos.VERB, "click")
        self.assertNotIn("Termux", self.macos.NOT_PAIRED)
        self.assertIn("default browser", self.macos.TOOL_DESCRIPTIONS["open_url"])
        self.assertIn("default browser", self.macos.OPEN_MAPS_GUIDANCE)
        self.assertIn("Finder", self.macos.TOOL_DESCRIPTIONS["open_file"])
        self.assertIn("Mac", self.macos.OPEN_APP_GUIDANCE)
        self.assertNotIn("Android", self.macos.TOOL_DESCRIPTIONS["open_app"])
        self.assertNotIn("package", self.macos.OPEN_APP_PARAM.lower())
        self.assertIn("session-relative", self.macos.OPEN_FILE_PARAM.lower())

    def test_android_wording_is_unchanged(self):
        self.assertIn("Android phone", self.android.DEVICE)
        self.assertEqual(self.android.VERB, "tap")
        self.assertIn("Termux", self.android.NOT_PAIRED)

    def test_state_folder_is_in_application_support(self):
        with mock.patch.object(self.macos.Path, "home", lambda: Path("/Users/me")):
            self.assertEqual(
                self.macos.state_dir(None),
                Path("/Users/me") / "Library" / "Application Support" / "my_voiceCode",
            )

    def test_platform_modules_offer_the_same_names(self):
        for name in (
            "open_url", "open_maps", "open_app", "open_file", "open_folder",
            "notify_call", "opencode", "resolve_path", "state_dir", "configure",
        ):
            self.assertTrue(callable(getattr(self.macos, name, None)), name)
            self.assertTrue(callable(getattr(self.android, name, None)), name)
        self.assertTrue(self.macos.PATHS_USE_SESSION_DIR)

    def test_media_control_is_not_advertised_on_macos_yet(self):
        self.assertFalse(callable(getattr(self.macos, "media_control", None)))

    def test_notify_call_is_a_no_op(self):
        self.assertIsNone(self.macos.notify_call(True, True))
        self.assertIsNone(self.macos.notify_call(False))


class MacOpencodeTest(unittest.TestCase):
    def setUp(self):
        self.macos = bridge.load_platform("macos")

    def test_override_must_be_an_existing_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "missing"
            with mock.patch.dict(self.macos.os.environ, {"VOICE_OPENCODE": str(missing)}, clear=False):
                with self.assertRaises(RuntimeError) as caught:
                    self.macos.opencode()
            self.assertIn("does not exist", str(caught.exception))

            found = Path(folder) / "opencode"
            found.write_text("#!/bin/sh\n")
            with mock.patch.dict(self.macos.os.environ, {"VOICE_OPENCODE": str(found)}, clear=False):
                with mock.patch.object(self.macos.os, "access", return_value=False):
                    with self.assertRaises(RuntimeError) as caught:
                        self.macos.opencode()
                self.assertIn("not executable", str(caught.exception))
                with mock.patch.object(self.macos.os, "access", return_value=True):
                    self.assertEqual(self.macos.opencode(), str(found))

    def test_finds_opencode_on_path_or_in_common_install_folders(self):
        with mock.patch.dict(self.macos.os.environ, {"VOICE_OPENCODE": ""}, clear=False), mock.patch.object(
            self.macos.shutil, "which", return_value="/opt/homebrew/bin/opencode"
        ):
            self.assertEqual(self.macos.opencode(), "/opt/homebrew/bin/opencode")

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            candidate = home / ".opencode" / "bin" / "opencode"
            candidate.parent.mkdir(parents=True)
            candidate.write_text("#!/bin/sh\n")
            with mock.patch.dict(self.macos.os.environ, {"VOICE_OPENCODE": ""}, clear=False), mock.patch.object(
                self.macos.shutil, "which", return_value=None
            ), mock.patch.object(self.macos.Path, "home", lambda: home), mock.patch.object(
                self.macos.os, "access", return_value=True
            ):
                self.assertEqual(self.macos.opencode(), str(candidate))

    def test_not_found_has_a_clear_message(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.dict(self.macos.os.environ, {"VOICE_OPENCODE": ""}, clear=False), mock.patch.object(
                self.macos.shutil, "which", return_value=None
            ), mock.patch.object(self.macos.Path, "home", lambda: Path(folder)), mock.patch.object(
                self.macos, "_is_executable", return_value=False
            ):
                with self.assertRaises(RuntimeError) as caught:
                    self.macos.opencode()
        message = str(caught.exception)
        self.assertIn("OpenCode was not found", message)
        self.assertIn("VOICE_OPENCODE", message)


class MacBrowserTest(unittest.TestCase):
    def setUp(self):
        self.macos = bridge.load_platform("macos")

    def test_only_http_urls_open_in_the_default_browser(self):
        with mock.patch.object(self.macos, "_run_open", return_value=completed()) as opened:
            self.assertEqual(self.macos.open_url("javascript:alert(1)"), (False, "Only http(s) URLs are allowed."))
            self.assertFalse(self.macos.open_url("file:///Users/me/x.app")[0])
            self.assertFalse(self.macos.open_url("x" * 2001)[0])
            self.assertEqual(self.macos.open_url("https://example.com"), (True, "Opened in the default browser."))
            opened.assert_called_once_with(["https://example.com"], 20)

    def test_maps_opens_a_route_in_the_default_browser(self):
        with mock.patch.object(self.macos, "_run_open", return_value=completed()) as opened:
            self.assertEqual(self.macos.open_maps(""), (False, "No destination specified."))
            ok, message = self.macos.open_maps("Birmingham New Street")
            self.assertEqual((ok, message), (True, "Sent the route to Birmingham New Street."))
        url = opened.call_args[0][0][0]
        self.assertTrue(url.startswith("https://www.google.com/maps/dir/?api=1&origin=Current+Location&destination="))
        self.assertIn("Birmingham%20New%20Street", url)
        self.assertIn("travelmode=driving", url)

    def test_open_errors_are_reported(self):
        with mock.patch.object(self.macos, "_run_open", return_value=completed(code=1, stderr="open failed\n")):
            self.assertEqual(self.macos.open_url("https://example.com"), (False, "open failed"))
        with mock.patch.object(self.macos, "_run_open", side_effect=OSError("no open")):
            self.assertEqual(self.macos.open_url("https://example.com"), (False, "no open"))


class MacAppsTest(unittest.TestCase):
    def setUp(self):
        self.macos = bridge.load_platform("macos")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.apps_dir = self.root / "Applications"
        self.user_apps = self.root / "UserApplications"
        for folder in (self.apps_dir, self.user_apps, self.apps_dir / "Utilities", self.apps_dir / "Vendor"):
            folder.mkdir(parents=True)
        for app in (
            "Google Chrome.app", "Spotify.app", "App One.app", "App Two.app",
            "Uninstall Tool.app", "Visual Studio Code.app",
        ):
            (self.apps_dir / app).mkdir()
        (self.apps_dir / "Utilities" / "Terminal.app").mkdir()
        (self.apps_dir / "Vendor" / "Photos Pro.app").mkdir()
        (self.apps_dir / "Vendor" / "Group" / "Deep.app").mkdir(parents=True)
        (self.user_apps / "Notes.app").mkdir()
        self.state = self.root / "state"
        self.macos.configure(self.state)
        self.commands = []
        self.scans = 0
        real_scan = self.macos._scan_apps

        def scan(app_dirs):
            self.scans += 1
            return real_scan(app_dirs)

        def run_open(arguments, timeout=20):
            self.commands.append(list(arguments))
            return completed()

        for patch in (
            mock.patch.object(self.macos, "_app_dirs", lambda: [self.apps_dir, self.user_apps]),
            mock.patch.object(self.macos, "_scan_apps", side_effect=scan),
            mock.patch.object(self.macos, "_run_open", side_effect=run_open),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_opens_an_app_by_name_and_caches_the_list(self):
        self.assertEqual(self.macos.open_app("Chrome"), (True, "Opened Google Chrome."))
        self.assertEqual(self.commands, [[str(self.apps_dir / "Google Chrome.app")]])
        self.assertEqual(self.macos.open_app("Notes"), (True, "Opened Notes."))
        self.assertEqual(self.commands[-1], [str(self.user_apps / "Notes.app")])
        self.assertEqual(self.scans, 1)
        self.assertTrue((self.state / "apps-cache.json").is_file())
        # Utilities and vendor folders are searched one level down.
        self.assertEqual(self.macos.open_app("Terminal"), (True, "Opened Terminal."))
        self.assertEqual(self.macos.open_app("Photos Pro"), (True, "Opened Photos Pro."))
        # A folder nested deeper than one level is not treated as an app.
        self.assertFalse(self.macos.open_app("Deep")[0])
        # The common short name for Visual Studio Code works.
        self.assertEqual(self.macos.open_app("vscode"), (True, "Opened Visual Studio Code."))

    def test_several_matches_returns_the_names_and_opens_nothing(self):
        ok, message = self.macos.open_app("App")
        self.assertFalse(ok)
        self.assertIn("Several installed apps match", message)
        self.assertIn("App One", message)
        self.assertIn("App Two", message)
        self.assertEqual(self.commands, [])

    def test_uninstallers_are_skipped(self):
        ok, message = self.macos.open_app("Uninstall Tool")
        self.assertFalse(ok)
        self.assertIn("could not find", message)
        self.assertEqual(self.commands, [])

    def test_a_newly_installed_app_refreshes_a_cached_list_on_a_miss(self):
        self.assertEqual(self.macos.open_app("Chrome"), (True, "Opened Google Chrome."))
        self.assertEqual(self.scans, 1)
        (self.apps_dir / "Spotify Two.app").mkdir()
        self.assertEqual(self.macos.open_app("Spotify Two"), (True, "Opened Spotify Two."))
        self.assertEqual(self.scans, 2)
        self.assertEqual(self.macos.open_app("Spotify Two"), (True, "Opened Spotify Two."))
        self.assertEqual(self.scans, 2)
        cached = json.loads((self.state / "apps-cache.json").read_text(encoding="utf-8"))
        self.assertIn("Spotify Two", [item["name"] for item in cached["apps"]])
        self.assertNotIn("Uninstall Tool", [item["name"] for item in cached["apps"]])

    def test_paths_and_arguments_are_refused_before_anything_runs(self):
        for bad in (
            "/Applications/Calculator.app",
            r"..\Calculator",
            "app; rm -rf ~",
            "app & echo hi",
            "-a Calculator",
            "  ",
            "Bad\nName",
        ):
            with self.subTest(bad=bad):
                ok, _ = self.macos.open_app(bad)
                self.assertFalse(ok)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.scans, 0)

    def test_launch_failure_is_reported(self):
        with mock.patch.object(
            self.macos, "_run_open", return_value=completed(code=1, stderr="Unable to find application")
        ):
            ok, message = self.macos.open_app("Chrome")
        self.assertFalse(ok)
        self.assertIn("Unable to find application", message)

    def test_corrupt_cache_is_ignored(self):
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "apps-cache.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self.macos.open_app("Chrome"), (True, "Opened Google Chrome."))
        self.assertEqual(self.scans, 1)


class MacFileKindTest(unittest.TestCase):
    def setUp(self):
        self.macos = bridge.load_platform("macos")
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.macos.configure(self.root / "state")
        home_patch = mock.patch.object(self.macos.Path, "home", lambda: self.home)
        home_patch.start()
        self.addCleanup(home_patch.stop)
        editor_patch = mock.patch.object(self.macos, "_launch_editor")
        self.editor = editor_patch.start()
        self.addCleanup(editor_patch.stop)
        default_patch = mock.patch.object(self.macos, "_launch_default_app")
        self.default = default_patch.start()
        self.addCleanup(default_patch.stop)
        opened_patch = mock.patch.object(self.macos, "_run_open", return_value=completed())
        self.opened = opened_patch.start()
        self.addCleanup(opened_patch.stop)

    def test_fixed_file_rule(self):
        cases = {
            "note.txt": "text",
            "README.md": "text",
            "app.js": "text",
            "main.py": "text",
            "run.sh": "text",
            "doc.pdf": "document",
            "photo.png": "document",
            "song.mp3": "document",
            "movie.mp4": "document",
            "pages.pages": "document",
            "keynote.keynote": "document",
            "run.command": "other",
            "install.pkg": "other",
            "disk.dmg": "other",
            "script.scpt": "other",
            "profile.terminal": "other",
            "unknown.xyz": "other",
            "noextension": "other",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.macos.file_kind(name), expected)

    def test_text_and_code_open_in_the_editor(self):
        note = self.home / "note.txt"
        note.write_text("hello")
        ok, message, resolved = self.macos.open_file(str(note))
        self.assertTrue(ok)
        self.assertEqual(resolved, note.resolve())
        self.assertIn("note.txt", message)
        self.assertIn("TextEdit", message)
        self.editor.assert_called_once_with(note.resolve())
        self.default.assert_not_called()
        self.opened.assert_not_called()

    def test_voice_editor_overrides_the_editor_label(self):
        code = self.home / "main.py"
        code.write_text("print('hi')\n")
        with mock.patch.dict(self.macos.os.environ, {"VOICE_EDITOR": "code -n"}, clear=False):
            ok, message, _ = self.macos.open_file(str(code))
        self.assertTrue(ok)
        self.assertIn("in code.", message)
        self.editor.assert_called_once_with(code.resolve())

    def test_documents_open_in_their_default_app(self):
        doc = self.home / "doc.pdf"
        doc.write_bytes(b"%PDF")
        ok, message, resolved = self.macos.open_file(str(doc))
        self.assertTrue(ok)
        self.assertEqual(resolved, doc.resolve())
        self.assertIn("default app", message)
        self.default.assert_called_once_with(doc.resolve())
        self.editor.assert_not_called()
        self.opened.assert_not_called()

    def test_other_files_are_only_shown_in_finder(self):
        for name in ("run.command", "install.pkg", "unknown.xyz", "tool"):
            script = self.home / name
            script.write_text("#!/bin/sh\necho hi\n")
            with self.subTest(name=name):
                self.editor.reset_mock()
                self.default.reset_mock()
                self.opened.reset_mock()
                ok, message, resolved = self.macos.open_file(str(script))
                self.assertTrue(ok)
                self.assertEqual(resolved, script.resolve())
                self.assertIn("Finder", message)
                self.assertIn("not opened", message)
                self.editor.assert_not_called()
                self.default.assert_not_called()
                self.opened.assert_called_once_with(["-R", str(script.resolve())], 20)

    def test_app_bundles_are_only_shown_in_finder(self):
        bundle = self.home / "Fake.app"
        bundle.mkdir()
        ok, message, resolved = self.macos.open_file(str(bundle))
        self.assertTrue(ok)
        self.assertEqual(resolved, bundle.resolve())
        self.assertIn("Finder", message)
        self.assertIn("not opened", message)
        self.opened.assert_called_once_with(["-R", str(bundle.resolve())], 20)
        self.default.assert_not_called()

    def test_folders_open_in_finder(self):
        folder = self.home / "sub"
        folder.mkdir()
        ok, message, resolved = self.macos.open_file(str(folder))
        self.assertEqual((ok, resolved), (True, folder.resolve()))
        self.assertIn("Opened sub in Finder", message)
        self.opened.assert_called_once_with([str(folder.resolve())], 20)

    def test_relative_and_tilde_paths(self):
        src = self.project / "src.txt"
        src.write_text("x")
        ok, _, resolved = self.macos.open_file("src.txt", str(self.project))
        self.assertTrue(ok)
        self.assertEqual(resolved, src.resolve())
        self.editor.assert_called_once_with(src.resolve())

        self.editor.reset_mock()
        note = self.home / "note.txt"
        note.write_text("x")
        ok, _, resolved = self.macos.open_file("~/note.txt")
        self.assertTrue(ok)
        self.assertEqual(resolved, note.resolve())
        self.editor.assert_called_once_with(note.resolve())

    def test_files_outside_home_and_session_folder_are_refused(self):
        outside = self.root / "outside.txt"
        outside.write_text("x")
        ok, message, resolved = self.macos.open_file(str(outside))
        self.assertEqual((ok, resolved), (False, None))
        self.assertIn("Only files", message)
        self.editor.assert_not_called()
        self.default.assert_not_called()
        self.opened.assert_not_called()

    def test_network_paths_are_refused_without_touching_disk(self):
        with mock.patch.object(self.macos.Path, "resolve", side_effect=AssertionError("touched disk")):
            for raw in ("//server/share/x.txt", "bad\x00path", "x" * 4097):
                with self.subTest(raw=raw):
                    resolved, error = self.macos.resolve_path(raw, base_dir=None)
                    self.assertIsNone(resolved)
                    self.assertIn("Invalid path", error)

    def test_missing_files_are_not_found(self):
        ok, message, resolved = self.macos.open_file(str(self.home / "gone.txt"))
        self.assertEqual((ok, message, resolved), (False, "File not found.", None))

    def test_a_filesystem_root_is_never_an_allowed_project_folder(self):
        root = Path("/").resolve()
        resolved, error = self.macos.resolve_path(str(root / "etc" / "hosts"), base_dir=str(root))
        self.assertIsNone(resolved)
        self.assertIn("Only files", error)

    def test_launch_errors_are_reported(self):
        note = self.home / "note.txt"
        note.write_text("x")
        self.editor.side_effect = OSError("editor missing")
        ok, message, resolved = self.macos.open_file(str(note))
        self.assertEqual((ok, resolved), (False, None))
        self.assertIn("Could not start the editor", message)
        doc = self.home / "doc.pdf"
        doc.write_bytes(b"%PDF")
        self.default.side_effect = OSError("no app")
        ok, message, resolved = self.macos.open_file(str(doc))
        self.assertEqual((ok, resolved), (False, None))
        self.assertIn("Could not open doc.pdf", message)


if __name__ == "__main__":
    unittest.main()
