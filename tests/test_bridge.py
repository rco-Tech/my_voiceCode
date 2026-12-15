"""Bridge tests. OpenCode and Android commands are faked; HTTP is real.

Run: python -m unittest discover -s tests
"""

import http.client
import importlib.util
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bridge_server", REPO / "shared" / "bridge" / "server.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)
REAL_RUN_CMD = bridge.run_cmd


def assistant(text):
    return {"id": "a", "type": "assistant", "content": [{"type": "text", "text": text}]}


PROMPT = {"id": "msg_new", "type": "user"}


class BridgeTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.commands = []
        self.sessions = [{"id": "ses_1", "location": {"directory": "/p"}}]
        self.active = ["ses_1"]
        self.switches = []
        self.permissions = []
        self.working = None  # set to an Event to keep OpenCode busy
        bridge.jobs.clear()
        bridge.last_target_id = None
        bridge.call_seen = None
        self.agent = "voice-readonly"
        self.context = [PROMPT, assistant("done")]
        self.history = []
        for patch in (
            mock.patch.object(bridge, "run_cmd", self.fake_command),
            mock.patch.object(bridge, "TOKEN_FILE", self.home / "bridge-token"),
            mock.patch.object(bridge, "MEMORY_FILE", self.home / "memory.md"),
            mock.patch.object(bridge.Path, "home", lambda: self.home),
            mock.patch.object(bridge.Handler, "log_message", lambda *args: None),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.cookie = f"{bridge.COOKIE_NAME}={bridge.load_token()}"

    def fake_command(self, command, timeout, cwd=None):
        self.commands.append(command)
        data = {}
        if command[:2] == ["opencode", "api"]:
            path = command[3]
            if path.endswith("/wait"):
                if self.working and not self.working.wait(timeout=5):
                    raise subprocess.TimeoutExpired(command, timeout)
            elif path.startswith("/api/permission/request?"):
                data = self.permissions
            elif path == "/api/session/active":
                data = {session_id: {} for session_id in self.active}
            elif path.startswith("/api/session?"):
                data = [{"agent": self.agent, **row} for row in self.sessions]
            elif path.endswith("/prompt"):
                data = {"id": "msg_new"}
            elif path.endswith("/context"):
                data = self.context
            elif "type=agent-switched" in path:
                data = self.switches
            elif "/message?" in path:
                data = list(reversed(self.history))
            elif path == "/api/session/ses_1":
                data = {"id": "ses_1", "agent": self.agent, "location": {"directory": "/p"}}
            elif path == "/api/session/ses_child":
                data = {"id": "ses_child", "parentID": "ses_1", "agent": "explore"}
        return subprocess.CompletedProcess(command, 0, json.dumps({"data": data}), "")

    def request(self, method, path, body=None, paired=True, **headers):
        headers = {name.replace("_", "-"): value for name, value in headers.items()}
        headers.setdefault("Host", f"127.0.0.1:{self.port}")
        if paired:
            headers["Cookie"] = self.cookie
        if method == "POST":
            headers.setdefault("X-Voice", "1")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        data = json.dumps(body or {}) if method == "POST" else None
        connection.request(method, path, data, headers)
        response = connection.getresponse()
        return response.status, response.read().decode(), response

    def ask(self, **changes):
        body = {"request": "hi", "sessionID": "ses_1", "agent": "voice-readonly", **changes}
        status, text, _ = self.request("POST", "/ask", body)
        data = json.loads(text)
        while status == 200 and data["state"] == "running":
            data = self.follow(data)
        return status, data

    def follow(self, job):
        status, text, _ = self.request("GET", f"/ask?job={job['job']}&seen={job['version']}")
        self.assertEqual(status, 200)
        return json.loads(text)

    def prompts(self):
        return [c for c in self.commands if len(c) > 3 and c[3].endswith("/prompt")]

    # Access

    def test_unpaired_requests_reach_nothing(self):
        secret = self.home / "auth.json"
        secret.write_text("SECRET-KEY")
        for method, path in (
            ("GET", f"/view?path={secret}"),
            ("GET", f"/open-file?path={secret}"),
            ("GET", "/target"),
            ("GET", "/state"),
            ("POST", "/ask"),
            ("POST", "/session"),
            ("POST", "/open-file"),
            ("POST", "/permission"),
            ("POST", "/call"),
        ):
            with self.subTest(path=path):
                status, text, _ = self.request(method, path, paired=False)
                self.assertEqual(status, 401)
                self.assertNotIn("SECRET-KEY", text)
        self.assertEqual(self.commands, [])

    def test_app_shell_loads_unpaired(self):
        for path in ("/", "/app.js", "/mic-worklet.js", "/sw.js", "/manifest.webmanifest", "/health"):
            status, _, response = self.request("GET", path, paired=False)
            self.assertEqual(status, 200, path)
            self.assertIsNone(response.getheader("Set-Cookie"), path)

    def test_pairing_gives_a_protected_cookie_that_works(self):
        status, _, _ = self.request("POST", "/pair", {"token": "wrong"}, paired=False)
        self.assertEqual(status, 401)
        status, _, response = self.request("POST", "/pair", {"token": bridge.load_token()}, paired=False)
        self.assertEqual(status, 200)
        cookie = response.getheader("Set-Cookie")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        status, _, _ = self.request("GET", "/target", paired=False, Cookie=cookie.split(";")[0])
        self.assertEqual(status, 200)

    def test_foreign_host_and_origin_are_refused_even_when_paired(self):
        self.assertEqual(self.request("GET", "/target", Host="evil.example:8787")[0], 403)
        self.assertEqual(self.request("GET", "/", Host="evil.example")[0], 403)
        self.assertEqual(self.request("POST", "/ask", Host="evil.example")[0], 403)
        self.assertEqual(self.request("POST", "/ask", Origin="http://127.0.0.1:1")[0], 403)
        self.assertEqual(self.request("GET", "/target", Host=f"localhost:{self.port}")[0], 200)

    def test_token_is_stable(self):
        self.assertEqual(bridge.load_token(), bridge.load_token())
        self.assertGreaterEqual(len(bridge.load_token()), 40)

    def test_paired_viewer_stays_inside_home(self):
        (self.home / "a.txt").write_text("hello <b>")
        status, text, _ = self.request("GET", f"/view?path={(self.home / 'a.txt').as_posix()}")
        self.assertEqual(status, 200)
        self.assertIn("hello &lt;b&gt;", text)
        self.assertIn(f"↑ {self.home.name}/", text)
        folder = self.request("GET", f"/view?path={self.home.as_posix()}")[1]
        self.assertIn("a.txt", folder)
        self.assertNotIn("↑", folder)  # nothing above the home folder
        self.assertEqual(self.request("GET", f"/view?path={REPO.as_posix()}/README.md")[0], 400)

    # Target

    def test_prompt_goes_to_the_displayed_session(self):
        status, data = self.ask()
        self.assertEqual((status, data["state"], data["text"]), (200, "done", "done"))
        self.assertEqual(self.prompts()[0][3], "/api/session/ses_1/prompt")

    def test_nothing_is_sent_if_the_target_changed(self):
        self.agent = "build"
        status, data = self.ask()
        self.assertEqual(status, 409)
        self.assertIn("build", data["error"])
        for session in ("ses_gone", None, "../x"):
            self.assertEqual(self.ask(sessionID=session)[0], 409)
        self.assertEqual(self.prompts(), [])

    def target(self):
        self.commands.clear()
        return json.loads(self.request("GET", "/target")[1])

    def test_target_needs_only_three_lookups(self):
        for _ in range(2):  # first time, then with the session remembered
            target = self.target()
            self.assertEqual((target["sessionID"], target["agent"]), ("ses_1", "voice-readonly"))
            self.assertEqual(len(self.commands), 3)

    def test_target_lookups_run_together(self):
        self.target()
        together = threading.Barrier(3, timeout=5)  # breaks unless all 3 overlap
        fake = self.fake_command

        def waiting(*args, **kwargs):
            together.wait()
            return fake(*args, **kwargs)

        with mock.patch.object(bridge, "run_cmd", waiting):
            self.assertEqual(self.target()["sessionID"], "ses_1")

    def test_target_choice(self):
        root = {"id": "ses_1", "time": {"updated": 5}}
        newer = {"id": "ses_2", "time": {"updated": 9}}
        for active, sessions, expected in (
            (["ses_1"], [newer, root], "ses_1"),  # running beats latest
            ([], [newer, root], "ses_2"),  # nothing running: latest
            (["ses_1", "ses_child"], [newer, root], "ses_1"),  # root beats subagent
            (["ses_1", "ses_2"], [newer, root], "ses_2"),  # newest running root
            ([], [], None),
        ):
            with self.subTest(active=active):
                self.active, self.sessions = active, sessions
                self.assertEqual(self.target()["sessionID"], expected)

    def test_a_changed_target_never_shows_the_previous_agent(self):
        self.switches = [{"id": "m", "type": "agent-switched", "agent": "build"}]
        self.assertEqual(self.target()["agent"], "build")
        self.active, self.sessions, self.switches = ["ses_2"], [{"id": "ses_2"}], []
        target = self.target()
        self.assertEqual((target["sessionID"], target["agent"]), ("ses_2", "voice-readonly"))
        self.assertIn("ses_2", self.commands[-1][3])

    # Replies

    def test_reply_parts_are_separated(self):
        self.context = [PROMPT, assistant("Let me check."), assistant("Tests pass.")]
        self.assertEqual(self.ask()[1]["text"], "Let me check.\n\nTests pass.")

    def test_reply_is_found_after_compaction(self):
        self.context = [assistant("OLD ANSWER")]
        self.history = [assistant("OLD ANSWER"), PROMPT, assistant("new answer")]
        self.assertEqual(self.ask()[1]["text"], "new answer")

    def test_an_old_answer_is_never_returned(self):
        self.context = self.history = [assistant("OLD ANSWER")]
        data = self.ask()[1]
        self.assertEqual((data["state"], data["text"]), ("failed", None))
        self.assertNotIn("OLD ANSWER", data["error"])

    # Opening folders

    def open_path(self, path):
        self.commands.clear()
        status, text, _ = self.request("POST", "/open-file", {"path": str(path)})
        return status, json.loads(text), [c for c in self.commands if c[0] == "am"]

    def test_termux_folders_open_in_files(self):
        (self.home / "projects" / "app").mkdir(parents=True)
        status, data, launched = self.open_path(self.home / "projects" / "app")
        self.assertEqual((status, len(launched)), (200, 1))
        self.assertIn("go to projects/app", data["message"])
        self.assertIn("vnd.android.document/root", launched[0])
        self.assertNotIn("From there", self.open_path(self.home)[1]["message"])

    def test_shared_folders_open_in_my_files(self):
        with tempfile.TemporaryDirectory() as folder:
            shared = Path(folder).resolve()
            (shared / "Download").mkdir()
            (shared / "private.txt").write_text("x")
            with mock.patch.object(bridge, "SHARED_STORAGE", shared):
                status, data, launched = self.open_path(shared / "Download")
                self.assertEqual((status, data["message"]), (200, "Opened Download in the file manager."))
                self.assertEqual(launched[0][-1], (shared / "Download").as_posix())
                # Only showing folders is allowed there, not reading them.
                self.assertEqual(self.open_path(shared / "private.txt")[0], 400)
                self.assertEqual(self.request("GET", f"/view?path={shared.as_posix()}")[0], 400)
            self.assertEqual(self.open_path(shared / "Download")[0::2], (400, []))

    # Long tasks and permissions

    def start_long_task(self):
        self.working = threading.Event()
        self.addCleanup(self.working.set)
        patch = mock.patch.object(bridge.time, "sleep", lambda seconds: self.pause.wait(0.02))
        self.pause = threading.Event()
        patch.start()
        self.addCleanup(patch.stop)
        body = {"request": "hi", "sessionID": "ses_1", "agent": "voice-readonly"}
        status, text, _ = self.request("POST", "/ask", body)
        self.assertEqual(status, 200)
        return json.loads(text)

    def test_a_long_task_is_followed_until_done(self):
        started = time.monotonic()
        job = self.start_long_task()
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(job["state"], "running")
        with mock.patch.object(bridge, "ASK_POLL", 0.05):
            self.assertEqual(self.follow(job), job)  # no news yet
        self.working.set()
        self.assertEqual(self.follow(job)["text"], "done")

    def test_permission_is_shown_and_answered_once(self):
        job = self.start_long_task()
        ask = {"id": "per_1", "sessionID": "ses_child", "action": "shell", "resources": ["rm -rf x"]}
        other = {"id": "per_2", "sessionID": "ses_other", "action": "shell", "resources": ["y"]}
        self.permissions = [ask, other]
        news = self.follow(job)
        # Only this task's own requests, including its subagents', are shown.
        self.assertEqual([p["id"] for p in news["permissions"]], ["per_1"])
        self.assertEqual(news["permissions"][0]["resources"], ["rm -rf x"])
        reply = {"job": job["job"], "permission": "per_1", "decision": "once"}
        for bad in ({"decision": "always"}, {"job": "nope"}, {"job": None}):
            self.assertEqual(self.request("POST", "/permission", {**reply, **bad})[0], 400)
        self.assertEqual(self.request("POST", "/permission", {**reply, "permission": "per_2"})[0], 409)
        self.assertEqual(self.request("POST", "/permission", reply, paired=False)[0], 401)
        self.assertEqual([c for c in self.commands if c[3].endswith("/reply")], [])
        self.assertEqual(self.request("POST", "/permission", reply)[0], 200)
        sent = [c for c in self.commands if c[3].endswith("/reply")]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][3], "/api/session/ses_child/permission/per_1/reply")
        self.assertEqual(json.loads(sent[0][-1]), {"decision": "once"})
        self.assertEqual(self.follow(news)["permissions"], [])
        self.assertEqual(self.request("POST", "/permission", reply)[0], 409)

    def test_unknown_task(self):
        self.assertEqual(self.request("GET", "/ask?job=gone&seen=1")[0], 404)
        self.assertEqual(self.request("GET", "/ask?job=gone&seen=1", paired=False)[0], 401)

    @unittest.skipIf(sys.platform == "win32", "needs process groups")
    def test_a_timeout_stops_helpers_too(self):
        marker = self.home / "survived"
        with self.assertRaises(subprocess.TimeoutExpired):
            REAL_RUN_CMD(["sh", "-c", f"(sleep 2; touch {marker}) & wait"], 0.3)
        time.sleep(2.5)
        self.assertFalse(marker.exists())

    def test_run_cmd(self):
        result = REAL_RUN_CMD([sys.executable, "-c", "import sys; print('hi'); sys.exit(3)"], 20)
        self.assertEqual((result.stdout.strip(), result.returncode), ("hi", 3))

    # Gemini session

    def test_session_options(self):
        plain = bridge.build_session_payload()["session"]
        self.assertEqual((plain["sessionResumption"], "historyConfig" in plain), ({}, False))
        history = bridge.build_session_payload(history=True)["session"]
        self.assertTrue(history["historyConfig"]["initialHistoryInClientContent"])
        resumed = bridge.build_session_payload(history=True, resume="abc")["session"]
        self.assertEqual((resumed["sessionResumption"], "historyConfig" in resumed), ({"handle": "abc"}, False))
        self.assertEqual(bridge.SESSION_PAYLOAD["session"]["sessionResumption"], {})

    def test_new_call_ignores_old_notification_taps(self):
        flag = self.home / ".config/opencode/voice-cmd-end"
        flag.parent.mkdir(parents=True)
        flag.touch()
        self.request("POST", "/call", {"active": True, "start": True})
        self.assertFalse(json.loads(self.request("GET", "/state")[1])["end"])
        flag.touch()
        self.request("POST", "/call", {"active": True})
        self.assertTrue(json.loads(self.request("GET", "/state")[1])["end"])

    def test_a_silent_app_ends_the_call(self):
        marker = self.home / ".config/opencode/voice-call"
        with mock.patch.object(bridge.time, "monotonic", lambda: self.clock):
            self.clock = 1000
            self.request("POST", "/call", {"active": True, "start": True})
            self.clock += bridge.CALL_TIMEOUT - 1
            self.assertFalse(bridge.stop_call(silent_for=bridge.CALL_TIMEOUT))
            self.assertTrue(json.loads(self.request("GET", "/state")[1])["active"])
            self.clock += bridge.CALL_TIMEOUT - 1  # the poll above kept it alive
            self.assertFalse(bridge.stop_call(silent_for=bridge.CALL_TIMEOUT))
            self.assertTrue(marker.exists())
            self.clock += 1
            self.commands.clear()
            self.assertTrue(bridge.stop_call(silent_for=bridge.CALL_TIMEOUT))
            self.assertFalse(marker.exists())
            self.assertEqual(self.commands, [["termux-notification-remove", "voice-call"]])
            self.assertFalse(bridge.stop_call(silent_for=bridge.CALL_TIMEOUT))
            self.assertFalse(json.loads(self.request("GET", "/state")[1])["active"])

    def test_a_marker_left_by_an_earlier_run_is_cleared(self):
        marker = self.home / ".config/opencode/voice-call"
        marker.parent.mkdir(parents=True)
        marker.touch()

        class Stop(BaseException):
            pass

        with mock.patch.object(bridge, "CALL_TIMEOUT", 0), mock.patch.object(
            bridge.time, "sleep", mock.Mock(side_effect=[None, Stop])
        ), self.assertRaises(Stop):
            bridge.watch_calls()
        self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
