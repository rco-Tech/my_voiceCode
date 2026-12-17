"""macOS installer, launcher and uninstaller tests.

These run only on macOS; they install into a throwaway HOME (with a fake
launchctl first on PATH), so the real user profile and launchd are untouched.
"""

import http.client
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
INSTALL = REPO / "platforms" / "macos" / "install.sh"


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


@unittest.skipUnless(sys.platform == "darwin", "macOS installer")
class MacInstallTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="voicecode-mac-test-"))
        self.addCleanup(self.cleanup)
        self.home = self.root / "home"
        self.home.mkdir()
        self.fakebin = self.root / "fakebin"
        self.fakebin.mkdir()
        self.launchctl_log = self.root / "launchctl.log"
        launchctl = self.fakebin / "launchctl"
        launchctl.write_text(
            "#!/bin/sh\n"
            f'printf "%s\\n" "$*" >> "{self.launchctl_log}"\n'
            "exit 0\n",
            encoding="utf-8",
        )
        launchctl.chmod(0o755)
        self.fake_opencode = self.root / "opencode"
        self.fake_opencode.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        self.fake_opencode.chmod(0o755)
        self.port = free_port()
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            VOICE_PORT=str(self.port),
            VOICE_OPENCODE=str(self.fake_opencode),
            VOICE_PYTHON=sys.executable,
            PATH=f"{self.fakebin}:{os.environ.get('PATH', '')}",
        )
        self.bundle = self.home / "Applications" / "my voiceCode.app"
        self.contents = self.bundle / "Contents"
        self.resources = self.contents / "Resources"
        self.appdir = self.resources / "app"
        self.bindir = self.resources / "bin"
        self.state_dir = self.home / "Library" / "Application Support" / "my_voiceCode"
        self.config_dir = self.home / ".config" / "opencode"
        self.plugin = self.config_dir / "plugins" / "tts.ts"
        self.plist = self.home / "Library" / "LaunchAgents" / "com.rco-tech.myvoicecode.plist"
        self.local_bin = self.home / ".local" / "bin"
        self.zshrc = self.home / ".zshrc"
        self.dummy = None

    def cleanup(self):
        if self.dummy is not None and self.dummy.poll() is None:
            self.dummy.kill()
            self.dummy.wait()
        stop = self.bindir / "voice-web-stop"
        if stop.is_file():
            try:
                subprocess.run(
                    [str(stop)],
                    env=self.env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=20,
                )
            except Exception:  # noqa: BLE001
                pass
        shutil.rmtree(self.root, ignore_errors=True)

    def run_cmd(self, args, timeout=45):
        proc = subprocess.run(
            [str(part) for part in args],
            env=self.env,
            cwd=str(REPO),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
        return proc.returncode, proc.stdout

    def install(self, *args):
        return self.run_cmd(["bash", INSTALL, *args])

    def installed(self, name, *args):
        return self.run_cmd([self.local_bin / name, *args])

    def test_installer_builds_app_bundle_copies_files_and_keeps_jsonc(self):
        plugin_dir = self.config_dir / "plugins"
        plugin_dir.mkdir(parents=True)
        (self.config_dir / "opencode.jsonc").write_text("{ }\n", encoding="utf-8")
        (self.config_dir / "auth.json").write_text("{}", encoding="utf-8")
        code, output = self.install("--tts", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)

        for path in (
            self.contents / "Info.plist",
            self.contents / "MacOS" / "my-voice-code",
            self.resources / "bin" / "voice-web",
            self.resources / "bin" / "voice-web-stop",
            self.resources / "bin" / "uninstall.sh",
            self.resources / "bin" / "tts-on",
            self.resources / "bin" / "tts-off",
            self.appdir / "server.py",
            self.appdir / "runner.py",
            self.appdir / "whisper.py",
            self.appdir / "bridge_platform.py",
            self.appdir / "index.html",
            self.appdir / "app.js",
            self.appdir / "mic-worklet.js",
            self.appdir / "sw.js",
            self.appdir / "manifest.webmanifest",
            self.appdir / "python-path.txt",
            self.appdir / "tts-plugin.ts",
            self.appdir / "icons" / "icon-192.png",
        ):
            with self.subTest(path=str(path)):
                self.assertTrue(path.is_file(), path)
                if path.parent in (self.contents / "MacOS", self.bindir):
                    self.assertTrue(os.access(path, os.X_OK), path)

        info = plistlib.loads((self.contents / "Info.plist").read_bytes())
        self.assertEqual(info["CFBundleExecutable"], "my-voice-code")
        self.assertEqual(info["CFBundlePackageType"], "APPL")
        self.assertTrue(info["LSUIElement"])

        if shutil.which("sips") and shutil.which("iconutil"):
            self.assertTrue((self.resources / "icon.icns").is_file())

        python = Path((self.appdir / "python-path.txt").read_text(encoding="utf-8").strip())
        self.assertTrue(python.is_file())
        coded = subprocess.run(
            [str(python), "-c", "import sys; raise SystemExit(0 if sys.version_info >= (3, 9) else 3)"],
            timeout=10,
        )
        self.assertEqual(coded.returncode, 0)

        # opencode.jsonc was there first, so no second opencode.json appears.
        self.assertFalse((self.config_dir / "opencode.json").exists())
        self.assertEqual((self.config_dir / "opencode.jsonc").read_text(encoding="utf-8"), "{ }\n")
        self.assertTrue((self.config_dir / "auth.json").is_file())
        self.assertTrue(self.plugin.is_file())
        self.assertEqual(self.plugin.read_bytes(), (self.appdir / "tts-plugin.ts").read_bytes())
        self.assertTrue(self.state_dir.is_dir())

        # The Chromium side-panel extension is built with the shared version.
        manifest = json.loads((self.appdir / "extension" / "manifest.json").read_text(encoding="utf-8"))
        index = (REPO / "shared" / "web" / "index.html").read_text(encoding="utf-8")
        version = re.search(r"app\.js\?v=(\d+)", index).group(1)
        self.assertEqual(manifest["version"], version)
        self.assertTrue((self.appdir / "extension" / "sidepanel.html").is_file())
        self.assertTrue((self.appdir / "extension" / "app.js").is_file())

        wrapper = self.local_bin / "voice-web"
        self.assertTrue(wrapper.is_file())
        self.assertTrue(os.access(wrapper, os.X_OK))
        self.assertIn("my voiceCode.app", wrapper.read_text(encoding="utf-8"))

        launchplist = plistlib.loads(self.plist.read_bytes())
        self.assertEqual(launchplist["Label"], "com.rco-tech.myvoicecode")
        self.assertEqual(launchplist["ProgramArguments"][-1], "--start")
        self.assertEqual(launchplist["ProgramArguments"][0], str(self.bindir / "voice-web"))
        self.assertTrue(launchplist["RunAtLoad"])
        self.assertFalse(launchplist["KeepAlive"])
        self.assertTrue(launchplist["AbandonProcessGroup"])
        self.assertEqual(launchplist["EnvironmentVariables"]["HOME"], str(self.home))
        log = self.launchctl_log.read_text(encoding="utf-8")
        self.assertIn("bootstrap", log)
        self.assertIn(str(self.plist), log)
        self.assertFalse(self.zshrc.exists())

    def test_installer_options_tts_backup_and_no_startup(self):
        code, output = self.install("--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        self.assertFalse(self.plist.exists())
        self.assertFalse(self.plugin.exists())
        # No OpenCode config existed, so the example is written as opencode.json.
        self.assertTrue((self.config_dir / "opencode.json").is_file())
        self.assertTrue((self.appdir / "extension" / "manifest.json").is_file())

        # A different existing plugin is backed up before being replaced.
        self.plugin.parent.mkdir(parents=True, exist_ok=True)
        self.plugin.write_text("// my own plugin\n", encoding="utf-8")
        code, output = self.install("--tts", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        backups = list(self.plugin.parent.glob("tts.ts.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "// my own plugin\n")
        self.assertEqual(self.plugin.read_bytes(), (self.appdir / "tts-plugin.ts").read_bytes())

    def test_tts_on_and_off_commands(self):
        code, output = self.install("--tts", "--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        marker = self.config_dir / "tts-off"
        code, output = self.installed("tts-off")
        self.assertEqual(code, 0, output)
        self.assertIn("Spoken replies: OFF", output)
        self.assertTrue(marker.exists())
        code, output = self.installed("tts-on")
        self.assertEqual(code, 0, output)
        self.assertIn("Spoken replies: ON", output)
        self.assertFalse(marker.exists())

    def test_commands_start_pair_health_and_stop(self):
        code, output = self.install("--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)

        code, output = self.installed("voice-web", "--pair")
        self.assertEqual(code, 0, output)
        self.assertIn(f"http://127.0.0.1:{self.port}/#pair=", output)
        self.assertIn("my voiceCode started", output)
        self.assertTrue((self.state_dir / "bridge-token").is_file())
        self.assertTrue((self.state_dir / "server.pid").is_file())
        self.assertEqual((self.state_dir / "port").read_text().strip(), str(self.port))
        health = bridge_health(self.port)
        self.assertIsNotNone(health)
        self.assertEqual(health[1], '{"ok": true, "platform": "macos"}')

        # Asking again leaves the running bridge alone and prints the same link.
        code, again = self.installed("voice-web", "--pair")
        self.assertEqual(code, 0, again)
        self.assertIn("already running", again)
        first_link = [line for line in output.splitlines() if "/#pair=" in line][-1]
        second_link = [line for line in again.splitlines() if "/#pair=" in line][-1]
        self.assertEqual(first_link, second_link)

        code, output = self.installed("voice-web-stop")
        self.assertEqual(code, 0, output)
        self.assertIn("Stopped my voiceCode", output)
        self.assertFalse((self.state_dir / "server.pid").exists())
        self.assertTrue(wait_for(lambda: bridge_health(self.port) is None))

        # The app bundle launcher and --start start without opening a browser.
        code, output = self.run_cmd([self.contents / "MacOS" / "my-voice-code", "--start"])
        self.assertEqual(code, 0, output)
        self.assertIn("my voiceCode started", output)
        self.assertNotIn("/#pair=", output)
        self.assertIsNotNone(bridge_health(self.port))
        code, output = self.installed("voice-web", "--stop")
        self.assertEqual(code, 0, output)
        self.assertIn("Stopped my voiceCode", output)
        self.assertTrue(wait_for(lambda: bridge_health(self.port) is None))

    def test_stale_pid_file_never_kills_another_program(self):
        code, output = self.install("--no-startup", "--no-path", "--quiet")
        self.assertEqual(code, 0, output)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.dummy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        (self.state_dir / "server.pid").write_text(str(self.dummy.pid), encoding="ascii")
        code, output = self.installed("voice-web-stop")
        self.assertEqual(code, 0, output)
        self.assertIn("was not running", output)
        self.assertFalse((self.state_dir / "server.pid").exists())
        time.sleep(0.3)
        self.assertIsNone(self.dummy.poll(), "the unrelated process was stopped")

    def test_path_setup_and_uninstall_removes_everything(self):
        self.config_dir.mkdir(parents=True)
        (self.config_dir / "opencode.jsonc").write_text("{ }\n", encoding="utf-8")
        (self.config_dir / "auth.json").write_text("{}", encoding="utf-8")
        # A foreign command with the same name is backed up, not silently lost.
        self.local_bin.mkdir(parents=True)
        (self.local_bin / "voice-web").write_text("#!/bin/sh\necho mine\n", encoding="utf-8")
        code, output = self.install("--tts", "--no-startup", "--quiet")
        self.assertEqual(code, 0, output)
        backups = list(self.local_bin.glob("voice-web.bak.*"))
        self.assertEqual(len(backups), 1)
        self.assertIn("echo mine", backups[0].read_text(encoding="utf-8"))
        self.assertIn("my voiceCode.app", (self.local_bin / "voice-web").read_text(encoding="utf-8"))
        self.assertTrue(self.zshrc.is_file())
        text = self.zshrc.read_text(encoding="utf-8")
        self.assertEqual(text.count("# >>> my voiceCode >>>"), 1)
        self.assertIn(".local/bin", text)
        # Reinstalling does not add a second PATH block.
        code, output = self.install("--tts", "--no-startup", "--quiet")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.zshrc.read_text(encoding="utf-8").count("# >>> my voiceCode >>>"), 1)

        # A marker file made by tts-off is removed with the app.
        self.installed("tts-off")
        self.assertTrue((self.config_dir / "tts-off").exists())

        code, output = self.installed("voice-web", "--pair")
        self.assertEqual(code, 0, output)
        self.assertIsNotNone(bridge_health(self.port))

        code, output = self.run_cmd([self.bindir / "uninstall.sh", "--yes", "--quiet"])
        self.assertEqual(code, 0, output)
        self.assertTrue(wait_for(lambda: not self.bundle.exists() and not self.state_dir.exists()))
        self.assertTrue(wait_for(lambda: bridge_health(self.port) is None))
        self.assertFalse(self.plist.exists())
        self.assertFalse((self.local_bin / "voice-web").exists())
        self.assertFalse((self.local_bin / "tts-on").exists())
        self.assertFalse((self.local_bin / "tts-off").exists())
        self.assertFalse(self.plugin.exists())
        self.assertFalse((self.config_dir / "tts-off").exists())
        # The backup of the user's own command is left alone.
        self.assertTrue(backups[0].exists())
        rc = self.zshrc.read_text(encoding="utf-8")
        self.assertNotIn("# >>> my voiceCode >>>", rc)
        self.assertNotIn("# <<< my voiceCode <<<", rc)
        # The user's own OpenCode files are left alone.
        self.assertEqual((self.config_dir / "opencode.jsonc").read_text(encoding="utf-8"), "{ }\n")
        self.assertTrue((self.config_dir / "auth.json").is_file())
        self.assertFalse((self.config_dir / "opencode.json").exists())


if __name__ == "__main__":
    unittest.main()
