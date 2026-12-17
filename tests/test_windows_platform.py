"""Windows platform tests. OS calls are faked; path rules run on real paths.

Run: python -m unittest discover -s tests
"""

import importlib.util
import json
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

spec = importlib.util.spec_from_file_location("bridge_for_windows_tests", BRIDGE_DIR / "server.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

APPS = [
    {"Name": "Google Chrome", "AppID": "Chrome"},
    {"Name": "Microsoft Edge", "AppID": "MSEdge"},
    {"Name": "Notepad", "AppID": "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"},
    {"Name": "App One", "AppID": "App.One"},
    {"Name": "App Two", "AppID": "App.Two"},
    {"Name": "Uninstall Tool", "AppID": "Uninstall.Tool"},
    {"Name": "Ace Player", "AppID": r"C:\Program Files\Ace\ace.exe"},
]


class WindowsWordingTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")
        self.android = bridge.load_platform("android")

    def test_wording_is_for_windows(self):
        self.assertEqual(self.windows.NAME, "windows")
        self.assertIn("Windows PC", self.windows.DEVICE)
        self.assertEqual(self.windows.VERB, "click")
        self.assertNotIn("Termux", self.windows.NOT_PAIRED)
        self.assertIn("default browser", self.windows.TOOL_DESCRIPTIONS["open_url"])
        self.assertIn("default browser", self.windows.OPEN_MAPS_GUIDANCE)
        self.assertIn("Explorer", self.windows.TOOL_DESCRIPTIONS["open_file"])
        self.assertIn("Windows", self.windows.OPEN_APP_GUIDANCE)
        self.assertNotIn("Android", self.windows.TOOL_DESCRIPTIONS["open_app"])
        self.assertNotIn("package", self.windows.OPEN_APP_PARAM.lower())

    def test_android_wording_is_unchanged(self):
        self.assertIn("Android phone", self.android.DEVICE)
        self.assertEqual(self.android.VERB, "tap")
        self.assertIn("Termux", self.android.NOT_PAIRED)
        self.assertEqual(
            self.android.TOOL_DESCRIPTIONS["open_url"],
            "Open an http(s) URL in the phone's browser.",
        )

    def test_state_folder_is_in_local_app_data(self):
        with mock.patch.dict(self.windows.os.environ, {"LOCALAPPDATA": str(Path("C:/Users/me/AppData/Local"))}, clear=False):
            self.assertEqual(
                self.windows.state_dir(None),
                Path("C:/Users/me/AppData/Local") / "my_voiceCode",
            )

    def test_platform_modules_offer_the_same_names(self):
        for name in (
            "open_url", "open_maps", "open_app", "open_file", "open_folder",
            "notify_call", "opencode", "resolve_path", "state_dir", "configure",
        ):
            self.assertTrue(callable(getattr(self.windows, name, None)), name)
            self.assertTrue(callable(getattr(self.android, name, None)), name)

    def test_media_control_is_windows_only(self):
        self.assertTrue(callable(getattr(self.windows, "media_control", None)))
        self.assertFalse(callable(getattr(self.android, "media_control", None)))


class WindowsOpencodeTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")

    def test_override_must_be_an_exe(self):
        with tempfile.TemporaryDirectory() as folder:
            shim = Path(folder) / "opencode.cmd"
            shim.write_text("@echo off")
            with mock.patch.dict(self.windows.os.environ, {"VOICE_OPENCODE": str(shim)}, clear=False):
                with self.assertRaises(RuntimeError) as caught:
                    self.windows.opencode()
            self.assertIn("opencode.exe", str(caught.exception))
            exe = Path(folder) / "opencode.exe"
            exe.write_bytes(b"")
            with mock.patch.dict(self.windows.os.environ, {"VOICE_OPENCODE": str(exe)}, clear=False):
                self.assertEqual(self.windows.opencode(), str(exe))

    def test_finds_exe_on_path_or_in_the_npm_install(self):
        def which(name):
            return "C:/tools/opencode.exe" if name == "opencode.exe" else None

        with mock.patch.dict(self.windows.os.environ, {"VOICE_OPENCODE": ""}, clear=False), mock.patch.object(
            self.windows.shutil, "which", side_effect=which
        ):
            self.assertEqual(self.windows.opencode(), "C:/tools/opencode.exe")

        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            exe = base / "npm" / "node_modules" / "@opencode" / "cli" / "bin" / "opencode.exe"
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"")
            with mock.patch.dict(
                self.windows.os.environ,
                {"VOICE_OPENCODE": "", "APPDATA": str(base), "LOCALAPPDATA": str(base / "local")},
                clear=False,
            ), mock.patch.object(self.windows.shutil, "which", return_value=None):
                self.assertEqual(self.windows.opencode(), str(exe))

    def test_refuses_cmd_shim_with_a_clear_message(self):
        def which(name):
            return "C:/npm/opencode.cmd" if name == "opencode.cmd" else None

        with tempfile.TemporaryDirectory() as empty:
            with mock.patch.dict(
                self.windows.os.environ,
                {"VOICE_OPENCODE": "", "APPDATA": empty, "LOCALAPPDATA": empty},
                clear=False,
            ), mock.patch.object(self.windows.shutil, "which", side_effect=which):
                with self.assertRaises(RuntimeError) as caught:
                    self.windows.opencode()
        message = str(caught.exception)
        self.assertIn("opencode.exe", message)
        self.assertIn("cmd.exe", message)

    def test_not_found_has_a_clear_message(self):
        with mock.patch.dict(self.windows.os.environ, {"VOICE_OPENCODE": "", "APPDATA": "", "LOCALAPPDATA": ""}, clear=False), mock.patch.object(
            self.windows.shutil, "which", return_value=None
        ):
            with self.assertRaises(RuntimeError) as caught:
                self.windows.opencode()
        self.assertIn("OpenCode was not found", str(caught.exception))


class WindowsBrowserTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")

    def test_only_http_urls_open_in_the_default_browser(self):
        with mock.patch.object(self.windows.os, "startfile", create=True) as start:
            self.assertEqual(self.windows.open_url("javascript:alert(1)"), (False, "Only http(s) URLs are allowed."))
            self.assertFalse(self.windows.open_url("file:///C:/x.exe")[0])
            self.assertFalse(self.windows.open_url("x" * 2001)[0])
            self.assertEqual(self.windows.open_url("https://example.com"), (True, "Opened in the default browser."))
            start.assert_called_once_with("https://example.com")

    def test_maps_opens_a_route_in_the_default_browser(self):
        with mock.patch.object(self.windows.os, "startfile", create=True) as start:
            self.assertEqual(self.windows.open_maps(""), (False, "No destination specified."))
            ok, message = self.windows.open_maps("Birmingham New Street")
            self.assertEqual((ok, message), (True, "Sent the route to Birmingham New Street."))
        url = start.call_args[0][0]
        self.assertTrue(url.startswith("https://www.google.com/maps/dir/?api=1&origin=Current+Location&destination="))
        self.assertIn("Birmingham%20New%20Street", url)
        self.assertIn("travelmode=driving", url)


class WindowsAppsTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "state"
        self.windows.configure(self.state)
        self.commands = []
        self.apps = list(APPS)

        def fake(command, timeout, cwd=None):
            self.commands.append(command)
            if command[0] == "powershell.exe":
                return subprocess.CompletedProcess(command, 0, json.dumps(self.apps), "")
            if command[0] == "explorer.exe":
                # explorer.exe exits with 1 even when it worked.
                return subprocess.CompletedProcess(command, 1, "", "")
            raise AssertionError(command)

        patch = mock.patch.object(self.windows, "run_cmd", fake)
        patch.start()
        self.addCleanup(patch.stop)

    def powershell_calls(self):
        return [c for c in self.commands if c[0] == "powershell.exe"]

    def explorer_calls(self):
        return [c for c in self.commands if c[0] == "explorer.exe"]

    def test_opens_an_app_by_name_and_caches_the_list(self):
        self.assertEqual(self.windows.open_app("Edge"), (True, "Opened Microsoft Edge."))
        self.assertEqual(self.explorer_calls(), [["explorer.exe", "shell:AppsFolder\\MSEdge"]])
        self.assertEqual(self.windows.open_app("Chrome"), (True, "Opened Google Chrome."))
        self.assertEqual(self.explorer_calls()[-1], ["explorer.exe", "shell:AppsFolder\\Chrome"])
        self.assertEqual(len(self.powershell_calls()), 1)
        self.assertTrue((self.state / "start-apps-cache.json").is_file())

    def test_several_matches_returns_the_names_and_opens_nothing(self):
        ok, message = self.windows.open_app("App")
        self.assertFalse(ok)
        self.assertIn("Several installed apps match", message)
        self.assertIn("App One", message)
        self.assertIn("App Two", message)
        self.assertEqual(self.explorer_calls(), [])

    def test_uninstallers_are_skipped(self):
        ok, message = self.windows.open_app("Uninstall Tool")
        self.assertFalse(ok)
        self.assertIn("could not find", message)
        self.assertEqual(self.explorer_calls(), [])

    def test_a_newly_installed_app_refreshes_a_cached_list_on_a_miss(self):
        self.assertEqual(self.windows.open_app("Edge"), (True, "Opened Microsoft Edge."))
        self.assertEqual(len(self.powershell_calls()), 1)
        self.apps = APPS + [
            {"Name": "Spotify", "AppID": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"}
        ]
        self.assertEqual(self.windows.open_app("Spotify"), (True, "Opened Spotify."))
        self.assertEqual(
            self.explorer_calls()[-1],
            ["explorer.exe", "shell:AppsFolder\\SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"],
        )
        self.assertEqual(len(self.powershell_calls()), 2)
        # The refreshed list is cached, so later opens do not list apps again.
        self.assertEqual(self.windows.open_app("Spotify"), (True, "Opened Spotify."))
        self.assertEqual(len(self.powershell_calls()), 2)
        cached = json.loads((self.state / "start-apps-cache.json").read_text(encoding="utf-8"))
        self.assertIn("Spotify", [item["name"] for item in cached["apps"]])

    def test_paths_and_arguments_are_refused_before_anything_runs(self):
        for bad in (r"C:\Windows\System32\cmd.exe", "notepad /a", "chrome; calc", "  "):
            with self.subTest(bad=bad):
                ok, _ = self.windows.open_app(bad)
                self.assertFalse(ok)
        self.assertEqual(self.commands, [])

    def test_single_item_json_and_empty_listing(self):
        with mock.patch.object(
            self.windows,
            "run_cmd",
            return_value=subprocess.CompletedProcess(["powershell.exe"], 0, json.dumps({"Name": "Solo", "AppID": "Solo.App"}), ""),
        ):
            self.assertEqual(self.windows._list_start_apps(), [{"name": "Solo", "id": "Solo.App"}])
        with mock.patch.object(
            self.windows, "run_cmd", return_value=subprocess.CompletedProcess(["powershell.exe"], 0, "", "")
        ):
            self.assertEqual(self.windows._list_start_apps(), [])

    def test_notify_call_is_a_no_op(self):
        self.assertIsNone(self.windows.notify_call(True, True))
        self.assertIsNone(self.windows.notify_call(False))
        self.assertEqual(self.commands, [])


class WindowsMediaTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")

    def test_media_actions_run_the_smtc_script(self):
        calls = []

        def fake(command, timeout, cwd=None):
            calls.append((command, timeout))
            return subprocess.CompletedProcess(
                command, 0, json.dumps({"ok": True, "message": "Paused Spotify."}), ""
            )

        with mock.patch.object(self.windows, "run_cmd", fake):
            self.assertEqual(
                self.windows.media_control("pause", "Spotify"),
                (True, "Paused Spotify."),
            )
        self.assertEqual(len(calls), 1)
        command, timeout = calls[0]
        self.assertEqual(command[0], "powershell.exe")
        self.assertEqual(command[1:3], ["-NoProfile", "-NonInteractive"])
        self.assertEqual(timeout, 20)

    def test_media_control_errors_and_validation(self):
        with mock.patch.object(self.windows, "run_cmd") as run:
            self.assertEqual(self.windows.media_control("dance"), (False, "Unknown media action: dance."))
            self.assertEqual(self.windows.media_control(3), (False, "Invalid media action."))
            self.assertEqual(self.windows.media_control("play", 7), (False, "Invalid app name."))
            self.assertEqual(self.windows.media_control("play", "Spotify\ncalc"), (False, "Invalid app name."))
            run.assert_not_called()

        with mock.patch.object(
            self.windows,
            "run_cmd",
            return_value=subprocess.CompletedProcess(["powershell.exe"], 0, json.dumps({"ok": False, "error": "No active media session found."}), ""),
        ):
            self.assertEqual(self.windows.media_control("next"), (False, "No active media session found."))

        with mock.patch.object(self.windows, "run_cmd", side_effect=RuntimeError("boom")):
            ok, message = self.windows.media_control("play")
            self.assertFalse(ok)
            self.assertIn("Media control failed", message)

        with mock.patch.object(
            self.windows,
            "run_cmd",
            return_value=subprocess.CompletedProcess(["powershell.exe"], 1, "", "shell failed"),
        ):
            self.assertEqual(self.windows.media_control("previous"), (False, "shell failed"))


class WindowsFileKindTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")

    def test_fixed_file_rule(self):
        cases = {
            "note.txt": "text",
            "README.md": "text",
            "app.js": "text",
            "main.py": "text",
            "doc.pdf": "document",
            "photo.png": "document",
            "song.mp3": "document",
            "movie.mp4": "document",
            "run.bat": "other",
            "run.cmd": "other",
            "script.ps1": "other",
            "program.exe": "other",
            "shortcut.lnk": "other",
            "unknown.xyz": "other",
            "noextension": "other",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(self.windows.file_kind(name), expected)

    def test_raw_path_rules_refuse_network_and_device_paths_before_disk(self):
        bad_paths = (
            r"\\server\share\x.txt",
            r"\\?\C:\Windows\x.txt",
            r"\\.\pipe\x",
            "//server/share/x.txt",
            r"C:\a:b.txt",
            "C:relative.txt",
            r"\\?\UNC\server\share\x.txt",
        )
        with mock.patch.object(self.windows.Path, "resolve", side_effect=AssertionError("touched disk")):
            for raw in bad_paths:
                with self.subTest(raw=raw):
                    resolved, error = self.windows.resolve_path(raw, base_dir=None)
                    self.assertIsNone(resolved)
                    self.assertIsNotNone(error)
                    self.assertIn("Invalid path", error)


class WindowsOpenFileTest(unittest.TestCase):
    def setUp(self):
        self.windows = bridge.load_platform("windows")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home = self.root / "home"
        self.project = self.root / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.windows.configure(self.root / "state")
        for patch in (
            mock.patch.object(self.windows.Path, "home", lambda: self.home),
            mock.patch.object(self.windows, "OPEN_TIMEOUT", 5),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        patches = [
            mock.patch.object(self.windows, "_launch_editor"),
            mock.patch.object(self.windows, "_launch_default_app"),
            mock.patch.object(
                self.windows,
                "_launch_explorer",
                return_value=subprocess.CompletedProcess(["explorer.exe"], 1, "", ""),
            ),
        ]
        started = []
        for patch in patches:
            started.append(patch.start())
            self.addCleanup(patch.stop)
        self.editor, self.default, self.explorer = started

    def test_text_and_code_open_in_the_editor(self):
        note = self.home / "note.txt"
        note.write_text("hello")
        ok, message, resolved = self.windows.open_file(str(note))
        self.assertTrue(ok)
        self.assertEqual(resolved, note.resolve())
        self.assertIn("note.txt", message)
        self.editor.assert_called_once_with(note.resolve())
        self.default.assert_not_called()
        self.explorer.assert_not_called()

    def test_documents_open_in_their_default_app(self):
        doc = self.home / "doc.pdf"
        doc.write_bytes(b"%PDF")
        ok, message, resolved = self.windows.open_file(str(doc))
        self.assertTrue(ok)
        self.assertIn("default app", message)
        self.default.assert_called_once_with(doc.resolve())
        self.editor.assert_not_called()

    def test_bat_and_other_types_are_only_shown_in_explorer(self):
        for name in ("run.bat", "program.exe", "unknown.xyz"):
            script = self.home / name
            script.write_text("x")
            with self.subTest(name=name):
                self.editor.reset_mock()
                self.default.reset_mock()
                self.explorer.reset_mock()
                ok, message, resolved = self.windows.open_file(str(script))
                self.assertTrue(ok)
                self.assertEqual(resolved, script.resolve())
                self.assertIn("Explorer", message)
                self.assertIn("not run", message)
                self.editor.assert_not_called()
                self.default.assert_not_called()
                self.explorer.assert_called_once_with(["/select,", str(script.resolve())])

    def test_folders_open_in_explorer_ignoring_its_exit_code(self):
        folder = self.home / "sub"
        folder.mkdir()
        ok, message, resolved = self.windows.open_file(str(folder))
        self.assertEqual((ok, resolved), (True, folder.resolve()))
        self.assertIn("Opened sub in Explorer", message)
        self.explorer.assert_called_once_with([str(folder.resolve())])

    def test_relative_paths_use_the_session_folder(self):
        file = self.project / "src.txt"
        file.write_text("x")
        ok, _, resolved = self.windows.open_file("src.txt", str(self.project))
        self.assertTrue(ok)
        self.assertEqual(resolved, file.resolve())
        self.editor.assert_called_once_with(file.resolve())

    def test_files_outside_home_and_session_folder_are_refused(self):
        outside = self.root / "outside.txt"
        outside.write_text("x")
        ok, message, resolved = self.windows.open_file(str(outside))
        self.assertEqual((ok, resolved), (False, None))
        self.assertIn("Only files", message)
        self.editor.assert_not_called()
        self.default.assert_not_called()
        self.explorer.assert_not_called()

    def test_network_paths_are_refused_without_opening_anything(self):
        ok, message, resolved = self.windows.open_file(r"\\server\share\x.txt")
        self.assertEqual((ok, resolved), (False, None))
        self.assertIn("Invalid path", message)
        self.editor.assert_not_called()
        self.explorer.assert_not_called()

    def test_missing_files_are_not_found(self):
        ok, message, resolved = self.windows.open_file(str(self.home / "gone.txt"))
        self.assertEqual((ok, message, resolved), (False, "File not found.", None))

    @unittest.skipUnless(sys.platform == "win32", "Windows path rules")
    def test_a_whole_drive_is_never_an_allowed_project_folder(self):
        resolved, error = self.windows.resolve_path(r"C:\Windows\win.ini", base_dir="C:\\")
        self.assertIsNone(resolved)
        self.assertIn("Only files", error)


if __name__ == "__main__":
    unittest.main()
