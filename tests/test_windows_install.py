"""Windows installer, launcher and uninstaller tests.

These run only on Windows; they install into a throwaway profile (LOCALAPPDATA,
APPDATA and USERPROFILE are redirected), so the real user profile is untouched.
"""

import http.client
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
INSTALL_CMD = REPO / "platforms" / "windows" / "install.cmd"


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def bridge_health(port):
    try:
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        connection.request("GET", "/health")
        response = connection.getresponse()
        body = response.read().decode("utf-8", "replace")
        connection.close()
        return (response.status, body) if response.status == 200 else None
    except OSError:
        return None


def wait_for(predicate, timeout=8.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.15)
    return predicate()


@unittest.skipUnless(sys.platform == "win32", "Windows installer")
class WindowsInstallTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="voicecode-test-"))
        self.addCleanup(self.cleanup)
        self.local = self.root / "local"
        self.roaming = self.root / "roaming"
        self.home = self.root / "home"
        self.desktop = self.root / "desktop"
        for folder in (self.local, self.roaming, self.home, self.desktop):
            folder.mkdir()
        self.fake_opencode = self.root / "opencode.exe"
        self.fake_opencode.write_bytes(b"")
        self.port = free_port()
        self.env = dict(
            os.environ,
            LOCALAPPDATA=str(self.local),
            APPDATA=str(self.roaming),
            USERPROFILE=str(self.home),
            VOICE_DESKTOP_DIR=str(self.desktop),
            VOICE_NO_PATH="1",
            VOICE_PORT=str(self.port),
            VOICE_OPENCODE=str(self.fake_opencode),
        )
        self.install_dir = self.local / "Programs" / "my_voiceCode"
        self.state_dir = self.local / "my_voiceCode"
        self.log = self.root / "commands.log"
        self.start_menu = self.roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "my voiceCode"
        self.startup = self.roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
        self.config_dir = self.home / ".config" / "opencode"
        self.plugin = self.config_dir / "plugins" / "tts.ts"
        self.dummy = None

    def cleanup(self):
        if self.dummy is not None and self.dummy.poll() is None:
            self.dummy.kill()
            self.dummy.wait()
        stop = self.install_dir / "voice-web-stop.cmd"
        if stop.exists():
            try:
                subprocess.run(
                    ["cmd.exe", "/c", str(stop)],
                    env=self.env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                )
            except Exception:  # noqa: BLE001
                pass

        def remove_root():
            if not self.root.exists():
                return True
            shutil.rmtree(self.root, ignore_errors=True)
            return not self.root.exists()

        wait_for(remove_root, timeout=5.0)

    def run_cmd(self, args, timeout=45):
        start = self.log.stat().st_size if self.log.exists() else 0
        with open(self.log, "ab") as handle:
            proc = subprocess.run(
                args,
                env=self.env,
                cwd=str(REPO),
                stdout=handle,
                stderr=subprocess.STDOUT,
                timeout=timeout,
            )
        with open(self.log, "rb") as handle:
            handle.seek(start)
            output = handle.read().decode("utf-8", "replace")
        return proc.returncode, output

    def install(self, *args):
        return self.run_cmd(["cmd.exe", "/c", str(INSTALL_CMD), *args])

    def installed(self, name, *args):
        return self.run_cmd(["cmd.exe", "/c", str(self.install_dir / name), *args])

    def test_installer_copies_files_creates_shortcuts_and_keeps_jsonc(self):
        self.config_dir.mkdir(parents=True)
        (self.config_dir / "opencode.jsonc").write_text("{ }\n", encoding="utf-8")
        (self.config_dir / "auth.json").write_text("{}", encoding="utf-8")
        code, output = self.install("--desktop", "--tts", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)

        for name in (
            "index.html", "app.js", "mic-worklet.js", "sw.js", "manifest.webmanifest",
            "server.py", "runner.py", "whisper.py", "bridge_platform.py", "icons/icon.ico",
            "icons/icon-192.png", "python-path.txt", "voice-web.cmd", "voice-web.ps1",
            "voice-web-stop.cmd", "voice-web-stop.ps1", "voice-common.ps1",
            "uninstall.cmd", "uninstall.ps1", "tts-plugin.ts", "tts-on.cmd", "tts-off.cmd",
            "whisper-setup.cmd", "whisper-setup.ps1", "THIRD_PARTY_NOTICES.md",
        ):
            with self.subTest(name=name):
                self.assertTrue((self.install_dir / name).is_file(), name)

        python = (self.install_dir / "python-path.txt").read_text(encoding="utf-8").strip()
        self.assertTrue(Path(python).is_file())
        self.assertNotIn("windowsapps", python.lower())
        self.assertTrue((self.start_menu / "my voiceCode.lnk").is_file())
        self.assertTrue((self.start_menu / "Uninstall my voiceCode.lnk").is_file())
        self.assertTrue((self.startup / "my voiceCode bridge.lnk").is_file())
        self.assertTrue((self.desktop / "my voiceCode.lnk").is_file())

        # opencode.jsonc was there first, so no second opencode.json appears.
        self.assertFalse((self.config_dir / "opencode.json").exists())
        self.assertEqual((self.config_dir / "opencode.jsonc").read_text(encoding="utf-8"), "{ }\n")
        self.assertTrue((self.config_dir / "auth.json").is_file())
        self.assertTrue(self.plugin.is_file())
        self.assertEqual(
            self.plugin.read_bytes(),
            (self.install_dir / "tts-plugin.ts").read_bytes(),
        )
        self.assertTrue(self.state_dir.is_dir())
        self.assertTrue((self.install_dir / "extension" / "manifest.json").is_file())
        self.assertTrue((self.install_dir / "extension" / "sidepanel.html").is_file())
        self.assertTrue((self.install_dir / "extension" / "app.js").is_file())

    def test_installer_options_and_tts_backup(self):
        code, output = self.install("--no-desktop", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        self.assertTrue((self.start_menu / "my voiceCode.lnk").is_file())
        self.assertFalse((self.desktop / "my voiceCode.lnk").exists())
        self.assertFalse((self.startup / "my voiceCode bridge.lnk").exists())
        self.assertFalse(self.plugin.exists())
        # No OpenCode config existed, so the example is written as opencode.json.
        self.assertTrue((self.config_dir / "opencode.json").is_file())
        self.assertTrue((self.install_dir / "extension" / "manifest.json").is_file())

        # A different existing plugin is backed up before being replaced.
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.plugin.parent.mkdir(parents=True, exist_ok=True)
        self.plugin.write_text("// my own plugin\n", encoding="utf-8")
        code, output = self.install("--tts", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        backups = list(self.plugin.parent.glob("tts.ts.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "// my own plugin\n")
        self.assertEqual(self.plugin.read_bytes(), (self.install_dir / "tts-plugin.ts").read_bytes())

    def test_tts_on_and_off_commands(self):
        code, output = self.install("--tts", "--no-desktop", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        marker = self.config_dir / "tts-off"
        code, output = self.run_cmd(["cmd.exe", "/c", str(self.install_dir / "tts-off.cmd")])
        self.assertEqual(code, 0, output)
        self.assertIn("Spoken replies: OFF", output)
        self.assertTrue(marker.exists())
        code, output = self.run_cmd(["cmd.exe", "/c", str(self.install_dir / "tts-on.cmd")])
        self.assertEqual(code, 0, output)
        self.assertIn("Spoken replies: ON", output)
        self.assertFalse(marker.exists())

    def test_commands_start_pair_health_and_stop(self):
        code, output = self.install("--no-desktop", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)

        code, output = self.installed("voice-web.cmd", "--pair")
        self.assertEqual(code, 0, output)
        self.assertIn(f"http://127.0.0.1:{self.port}/#pair=", output)
        self.assertIn("my voiceCode started", output)
        self.assertTrue((self.state_dir / "bridge-token").is_file())
        self.assertTrue((self.state_dir / "server.pid").is_file())
        self.assertEqual((self.state_dir / "port").read_text().strip(), str(self.port))
        health = bridge_health(self.port)
        self.assertIsNotNone(health)
        self.assertEqual(health[1], '{"ok": true, "platform": "windows"}')

        # Asking again leaves the running bridge alone and prints the same link.
        code, again = self.installed("voice-web.cmd", "--pair")
        self.assertEqual(code, 0, again)
        self.assertIn("already running", again)
        first_link = [line for line in output.splitlines() if "/#pair=" in line][-1]
        second_link = [line for line in again.splitlines() if "/#pair=" in line][-1]
        self.assertEqual(first_link, second_link)

        code, output = self.installed("voice-web-stop.cmd")
        self.assertEqual(code, 0, output)
        self.assertIn("Stopped my voiceCode", output)
        self.assertFalse((self.state_dir / "server.pid").exists())
        self.assertTrue(wait_for(lambda: bridge_health(self.port) is None))

        # --start starts without a pairing link; --stop is an alias for stop.
        code, output = self.installed("voice-web.cmd", "--start")
        self.assertEqual(code, 0, output)
        self.assertIn("my voiceCode started", output)
        self.assertNotIn("/#pair=", output)
        self.assertIsNotNone(bridge_health(self.port))
        code, output = self.installed("voice-web.cmd", "--stop")
        self.assertEqual(code, 0, output)
        self.assertIn("Stopped my voiceCode", output)
        self.assertTrue(wait_for(lambda: bridge_health(self.port) is None))

    def test_stale_pid_file_never_kills_another_program(self):
        code, output = self.install("--no-desktop", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        (self.state_dir / "server.pid").write_text(str(self.dummy.pid), encoding="ascii")
        code, output = self.installed("voice-web-stop.cmd")
        self.assertEqual(code, 0, output)
        self.assertIn("was not running", output)
        self.assertFalse((self.state_dir / "server.pid").exists())
        time.sleep(0.3)
        self.assertIsNone(self.dummy.poll(), "the unrelated process was stopped")

    def test_uninstall_removes_everything_and_keeps_user_config(self):
        self.config_dir.mkdir(parents=True)
        (self.config_dir / "opencode.jsonc").write_text("{ }\n", encoding="utf-8")
        (self.config_dir / "auth.json").write_text("{}", encoding="utf-8")
        code, output = self.install("--desktop", "--tts", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        # A marker file made by tts-off.cmd is removed too.
        self.run_cmd(["cmd.exe", "/c", str(self.install_dir / "tts-off.cmd")])
        self.assertTrue((self.config_dir / "tts-off").exists())

        code, output = self.installed("voice-web.cmd", "--pair")
        self.assertEqual(code, 0, output)
        self.assertIsNotNone(bridge_health(self.port))

        code, output = self.run_cmd(
            ["cmd.exe", "/c", str(self.install_dir / "uninstall.cmd"), "--yes", "--quiet"]
        )
        self.assertEqual(code, 0, output)
        self.assertTrue(wait_for(lambda: not self.install_dir.exists() and not self.state_dir.exists()))
        self.assertTrue(wait_for(lambda: bridge_health(self.port) is None))
        self.assertFalse(self.start_menu.exists())
        self.assertFalse((self.startup / "my voiceCode bridge.lnk").exists())
        self.assertFalse((self.desktop / "my voiceCode.lnk").exists())
        self.assertFalse(self.plugin.exists())
        self.assertFalse((self.config_dir / "tts-off").exists())
        # The user's own OpenCode files are left alone.
        self.assertEqual((self.config_dir / "opencode.jsonc").read_text(encoding="utf-8"), "{ }\n")
        self.assertTrue((self.config_dir / "auth.json").is_file())
        self.assertFalse((self.config_dir / "opencode.json").exists())


if __name__ == "__main__":
    unittest.main()
