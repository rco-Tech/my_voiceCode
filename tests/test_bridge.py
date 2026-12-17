"""Bridge tests. OpenCode and Android commands are faked; HTTP is real.

Run: python -m unittest discover -s tests
"""

import http.client
import importlib.util
import json
import os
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
        self.listed_sessions = None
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
        self.voice_models = []
        self.voice_session_requests = []
        self.voice_session_response = None
        self.prompt_timeouts = 0
        self.prompt_bodies = []
        self.echo_prompt_id = False
        self.queue_prompt_on_timeout = False
        self.deliver_inbox_on_wait = False
        self.inbox = []
        self.voice_worker = "ses_voice"
        self.platform = bridge.load_platform("android")
        self.platform.configure(self.home)
        for patch in (
            mock.patch.object(bridge, "PLATFORM", self.platform),
            mock.patch.object(bridge, "run_cmd", self.fake_command),
            mock.patch.object(self.platform, "run_cmd", self.fake_command),
            mock.patch.object(bridge, "TOKEN_FILE", self.home / "bridge-token"),
            mock.patch.object(bridge, "CHOSEN_FILE", self.home / "chosen-session"),
            mock.patch.object(bridge, "VOICE_SESSION_FILE", self.home / "voice-session.json"),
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
                if self.deliver_inbox_on_wait and self.inbox:
                    prompt_id = self.inbox[0]["id"]
                    self.inbox = []
                    self.context = [{"id": prompt_id, "type": "user"}, assistant("done")]
                if self.working and not self.working.wait(timeout=5):
                    raise subprocess.TimeoutExpired(command, timeout)
            elif path == "/api/experimental/voice/models":
                data = {"models": self.voice_models}
            elif path == "/api/experimental/voice/session":
                self.voice_session_requests.append(json.loads(command[5]))
                data = (
                    self.voice_session_response
                    if self.voice_session_response is not None
                    else {"transport": {"type": "webrtc", "sdp": "v=0 answer"}}
                )
            elif path.startswith("/api/permission/request?"):
                data = self.permissions
            elif path == "/api/session/active":
                data = {session_id: {} for session_id in self.active}
            elif path.startswith("/api/session?"):
                rows = self.sessions if self.listed_sessions is None else self.listed_sessions
                data = [{"agent": self.agent, **row} for row in rows]
            elif path.endswith("/fork"):
                data = {"id": self.voice_worker}
            elif path == "/api/session" and command[2] == "post":
                data = {"id": "ses_new_voice", "location": {"directory": "/p"}}
            elif path.endswith("/prompt"):
                try:
                    body = json.loads(command[command.index("--data") + 1])
                except Exception:
                    body = {}
                self.prompt_bodies.append(body)
                if self.prompt_timeouts > 0:
                    self.prompt_timeouts -= 1
                    if self.queue_prompt_on_timeout:
                        self.inbox = [{"id": body.get("id") or "msg_new"}]
                    raise subprocess.TimeoutExpired(command, timeout)
                prompt_id = (body.get("id") if self.echo_prompt_id else None) or "msg_new"
                if self.echo_prompt_id:
                    self.context = [{"id": prompt_id, "type": "user"}, assistant("done")]
                data = {"id": prompt_id}
            elif path.endswith("/inbox"):
                data = self.inbox
            elif path.endswith("/context"):
                data = self.context
            elif "type=agent-switched" in path:
                data = self.switches
            elif "/message?" in path:
                data = list(reversed(self.history))
            elif path == "/api/session/ses_child":
                data = {"id": "ses_child", "parentID": self.voice_worker, "agent": "explore"}
            elif path.startswith("/api/session/") and path.count("/") == 3:
                session_id = path.rsplit("/", 1)[1]
                if session_id == self.voice_worker:
                    data = {"id": self.voice_worker, "location": {"directory": "/p"}}
                else:
                    row = next((row for row in self.sessions if row.get("id") == session_id), None)
                    data = {"agent": self.agent, **row} if row else {}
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
        return response.status, response.read().decode("utf-8", "replace"), response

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
            ("POST", "/desktop"),
            ("POST", "/transcribe"),
            ("GET", "/whisper"),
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

    def test_health_reports_the_platform(self):
        status, text, _ = self.request("GET", "/health", paired=False)
        self.assertEqual((status, json.loads(text)), (200, {"ok": True, "platform": "android"}))
        windows = bridge.load_platform("windows")
        with mock.patch.object(bridge, "PLATFORM", windows):
            status, text, _ = self.request("GET", "/health", paired=False)
        self.assertEqual(json.loads(text), {"ok": True, "platform": "windows"})
        macos = bridge.load_platform("macos")
        with mock.patch.object(bridge, "PLATFORM", macos):
            status, text, _ = self.request("GET", "/health", paired=False)
        self.assertEqual(json.loads(text), {"ok": True, "platform": "macos"})

    def test_platform_name_maps_operating_systems(self):
        self.assertEqual(bridge.platform_name("win32"), "windows")
        self.assertEqual(bridge.platform_name("darwin"), "macos")
        self.assertEqual(bridge.platform_name("linux"), "android")

    def test_icons_only_serve_plain_names(self):
        self.assertEqual(self.request("GET", "/icons/icon-192.png", paired=False)[0], 200)
        for path in ("/icons/D:x.png", "/icons/../index.html", "/icons/..%5Cx.png", "/icons/x.svg"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path, paired=False)[0], 404)

    def test_windows_wording_reaches_unpaired_errors(self):
        windows = bridge.load_platform("windows")
        with mock.patch.object(bridge, "PLATFORM", windows):
            status, text, _ = self.request("GET", "/target", paired=False)
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(text)["error"], windows.NOT_PAIRED)
        self.assertNotIn("Termux", text)

    def test_macos_wording_and_tools(self):
        macos = bridge.load_platform("macos")
        with mock.patch.object(bridge, "PLATFORM", macos):
            status, text, _ = self.request("GET", "/target", paired=False)
            self.assertEqual(status, 401)
            self.assertEqual(json.loads(text)["error"], macos.NOT_PAIRED)
            self.assertNotIn("Termux", text)
            names = lambda session: [d["name"] for d in session["tools"][0]["functionDeclarations"]]
            self.assertNotIn("media", names(bridge.build_session_payload()["session"]))
            self.assertNotIn("desktop", names(bridge.build_session_payload()["session"]))
            self.assertNotIn("check what is playing", bridge.build_gpt_session_payload()["instructions"])
            self.assertNotIn("desktop tool", bridge.build_gpt_session_payload()["instructions"])
            self.assertIn("on the user's Mac", bridge.gpt_live_instruction())

    def test_pythonw_writes_to_a_log_file(self):
        with mock.patch.object(bridge, "STATE_DIR", self.home), mock.patch.object(
            bridge.sys, "stdout", None
        ), mock.patch.object(bridge.sys, "stderr", None):
            bridge.ensure_log_streams()
            print("hello")
            bridge.sys.stderr.write("oops\n")
            self.assertIsNotNone(bridge.sys.stdout)
            bridge.sys.stdout.close()
        self.assertEqual((self.home / "server.log").read_text(encoding="utf-8"), "hello\noops\n")

    def test_a_second_bridge_cannot_share_the_port(self):
        with self.assertRaises(OSError):
            second = bridge.ThreadingHTTPServer(("127.0.0.1", self.port), bridge.Handler)
            second.server_close()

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

    def test_extension_origin_pairs_and_uses_header_token(self):
        origin = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
        token = bridge.load_token()
        status, _, response = self.request("POST", "/pair", {"token": token}, paired=False, Origin=origin)
        self.assertEqual(status, 200)
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), origin)

        status, text, response = self.request("GET", "/target", paired=False, Origin=origin, X_Voice_Token=token)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(text)["sessionID"], "ses_1")
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), origin)
        self.assertIn("X-Voice-Token", response.getheader("Access-Control-Allow-Headers"))
        self.assertIsNone(response.getheader("Set-Cookie"))

        self.assertEqual(
            self.request("GET", "/target", paired=False, Origin=origin, X_Voice_Token="wrong")[0], 401
        )
        status, _, response = self.request(
            "POST", "/target", {"sessionID": None}, paired=False, Origin=origin, X_Voice_Token=token
        )
        self.assertEqual(status, 200)
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), origin)

        (self.home / "note.txt").write_text("hello from viewer")
        import urllib.parse
        path = urllib.parse.quote((self.home / "note.txt").as_posix())
        status, text, _ = self.request(
            "GET", f"/view?path={path}", paired=False, Origin=origin, X_Voice_Token=token
        )
        self.assertEqual(status, 200)
        self.assertIn("hello from viewer", text)

        # A normal website cannot post, and does not get CORS headers.
        status, _, _ = self.request(
            "POST", "/target", {"sessionID": None}, paired=False,
            Origin="https://evil.example", X_Voice_Token=token,
        )
        self.assertEqual(status, 403)
        status, _, response = self.request("GET", "/health", paired=False, Origin="https://evil.example")
        self.assertEqual(status, 200)
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))

    def test_extension_preflight_is_allowed_only_for_extension_origins(self):
        origin = "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
        status, _, response = self.request("OPTIONS", "/target", paired=False, Origin=origin)
        self.assertEqual(status, 204)
        self.assertEqual(response.getheader("Access-Control-Allow-Origin"), origin)
        headers = response.getheader("Access-Control-Allow-Headers")
        self.assertIn("X-Voice-Token", headers)
        self.assertIn("POST", response.getheader("Access-Control-Allow-Methods"))
        self.assertEqual(
            self.request("OPTIONS", "/target", paired=False, Origin="https://evil.example")[0], 403
        )
        self.assertEqual(
            self.request("OPTIONS", "/target", paired=False, Origin=origin, Host="evil.example")[0], 403
        )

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

    def test_prompt_runs_in_a_voice_session_forked_from_the_target(self):
        status, data = self.ask()
        self.assertEqual((status, data["state"], data["text"]), (200, "done", "done"))
        self.assertEqual(data["sessionID"], self.voice_worker)
        self.assertEqual(data["chatURL"], f"opencode://session/{self.voice_worker}")
        self.assertEqual(self.prompts()[0][3], f"/api/session/{self.voice_worker}/prompt")
        forks = [c for c in self.commands if len(c) > 3 and c[3].endswith("/fork")]
        self.assertEqual(forks[-1][3], "/api/session/ses_1/fork")
        self.assertTrue((self.home / "voice-session.json").is_file())

    def test_voice_session_is_reused_for_later_asks(self):
        self.assertEqual(self.ask()[1]["text"], "done")
        self.assertEqual(self.ask()[1]["text"], "done")
        forks = [c for c in self.commands if len(c) > 3 and c[3].endswith("/fork")]
        self.assertEqual(len(forks), 1)
        self.assertEqual(
            [c[3] for c in self.prompts()],
            [f"/api/session/{self.voice_worker}/prompt"] * 2,
        )

    def test_voice_worker_is_hidden_from_the_session_picker_and_target(self):
        self.sessions = [
            {"id": "ses_1", "title": "Main", "location": {"directory": "/p"}, "time": {"updated": 1}},
        ]
        self.assertEqual(self.ask()[1]["text"], "done")
        self.sessions = [
            {"id": "ses_1", "title": "Main", "location": {"directory": "/p"}, "time": {"updated": 1}},
            {"id": self.voice_worker, "title": "Voice assistant", "location": {"directory": "/p"}, "time": {"updated": 99}},
        ]
        self.active = []
        self.assertEqual(self.target()["sessionID"], "ses_1")
        listed = json.loads(self.request("GET", "/sessions")[1])
        self.assertNotIn(self.voice_worker, [item["sessionID"] for item in listed["sessions"]])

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

    # Session picker

    def session_rows(self):
        return [
            {"id": "ses_1", "title": "One", "location": {"directory": "/p/one"}, "time": {"updated": 5}},
            {"id": "ses_2", "title": "Two", "location": {"directory": "/p/two"}, "time": {"updated": 9}},
            {"id": "ses_3", "title": "Three", "location": {"directory": "/p/three"}, "time": {"updated": 12}},
        ]

    def test_sessions_lists_running_first(self):
        self.sessions = self.session_rows()
        self.active = ["ses_1"]
        status, text, _ = self.request("GET", "/sessions")
        self.assertEqual(status, 200)
        data = json.loads(text)
        self.assertIsNone(data["chosen"])
        # Running first, then newest updated.
        self.assertEqual([item["sessionID"] for item in data["sessions"]], ["ses_1", "ses_3", "ses_2"])
        self.assertEqual([item["running"] for item in data["sessions"]], [True, False, False])
        self.assertEqual(data["sessions"][0]["title"], "One")
        self.assertEqual(self.request("GET", "/sessions", paired=False)[0], 401)

    def test_chosen_session_stays_until_changed(self):
        self.sessions = self.session_rows()
        self.active = ["ses_1"]
        status, text, _ = self.request("POST", "/target", {"sessionID": "ses_2"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(text)["target"]["sessionID"], "ses_2")
        self.assertTrue((self.home / "chosen-session").exists())
        # Another session running or newer does not change the chosen one.
        self.active = ["ses_3"]
        self.assertEqual(self.target()["sessionID"], "ses_2")
        data = json.loads(self.request("GET", "/sessions")[1])
        self.assertEqual(data["chosen"], "ses_2")
        self.assertEqual(data["sessions"][0]["sessionID"], "ses_2")
        self.assertTrue(data["sessions"][0]["chosen"])
        # Choose another one, then go back to automatic.
        self.assertEqual(
            json.loads(self.request("POST", "/target", {"sessionID": "ses_3"})[1])["target"]["sessionID"],
            "ses_3",
        )
        self.assertEqual(self.target()["sessionID"], "ses_3")
        status, text, _ = self.request("POST", "/target", {"sessionID": None})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(text)["target"]["sessionID"], "ses_3")
        self.assertFalse((self.home / "chosen-session").exists())
        self.assertIsNone(json.loads(self.request("GET", "/sessions")[1])["chosen"])

    def test_chosen_session_validation(self):
        self.sessions = self.session_rows()
        for bad in ("", "../x", "ses 2", 3):
            self.assertEqual(self.request("POST", "/target", {"sessionID": bad})[0], 400)
        self.assertEqual(self.request("POST", "/target", {"sessionID": "ses_gone"})[0], 404)
        self.assertEqual(self.request("POST", "/target", {"sessionID": "ses_1"}, paired=False)[0], 401)
        self.assertFalse((self.home / "chosen-session").exists())

    def test_a_vanished_chosen_session_falls_back(self):
        self.sessions = self.session_rows()
        self.assertEqual(self.request("POST", "/target", {"sessionID": "ses_1"})[0], 200)
        self.sessions = [{"id": "ses_2", "location": {"directory": "/p/two"}}]
        self.active = []
        self.assertEqual(self.target()["sessionID"], "ses_2")
        self.assertFalse((self.home / "chosen-session").exists())

    def test_sessions_list_includes_a_chosen_session_outside_the_recent_list(self):
        self.sessions = self.session_rows()
        self.assertEqual(self.request("POST", "/target", {"sessionID": "ses_1"})[0], 200)
        self.listed_sessions = [row for row in self.session_rows() if row["id"] != "ses_1"]
        data = json.loads(self.request("GET", "/sessions")[1])
        self.assertEqual(data["chosen"], "ses_1")
        self.assertIn("ses_1", [item["sessionID"] for item in data["sessions"]])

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

    def test_a_timed_out_prompt_is_retried_with_the_same_id(self):
        self.prompt_timeouts = 1
        self.echo_prompt_id = True
        with mock.patch.object(bridge, "ASK_SUBMIT_RETRY", 0.01):
            status, data = self.ask()
        self.assertEqual((status, data["state"], data["text"]), (200, "done", "done"))
        self.assertEqual(len(self.prompt_bodies), 2)
        ids = [body.get("id") for body in self.prompt_bodies]
        self.assertEqual(ids[0], ids[1])
        self.assertTrue(ids[0].startswith("msg_"))

    def test_a_prompt_that_timed_out_after_queuing_is_still_followed(self):
        self.prompt_timeouts = 1
        self.queue_prompt_on_timeout = True
        self.echo_prompt_id = True
        self.deliver_inbox_on_wait = True
        with mock.patch.object(bridge, "ASK_SUBMIT_RETRY", 0.01):
            status, data = self.ask()
        self.assertEqual((status, data["state"], data["text"]), (200, "done", "done"))
        self.assertEqual(len(self.prompt_bodies), 1)  # no duplicate prompt
        self.assertEqual(self.inbox, [])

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
            with mock.patch.object(self.platform, "SHARED_STORAGE", shared):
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
        names = lambda session: [d["name"] for d in session["tools"][0]["functionDeclarations"]]
        self.assertNotIn("browser", names(plain))
        browser = bridge.build_session_payload(history=True, browser=True)["session"]
        self.assertIn("browser", names(browser))
        self.assertIn("browser", names(bridge.build_session_payload(resume="abc", browser=True)["session"]))
        self.assertTrue(any("browser tool" in part["text"] for part in browser["systemInstruction"]["parts"]))
        # The shared template itself is never modified by a browser session.
        self.assertNotIn("browser", names(bridge.SESSION_PAYLOAD["session"]))

    def test_media_tool_is_added_only_on_windows(self):
        names = lambda session: [d["name"] for d in session["tools"][0]["functionDeclarations"]]
        android = bridge.build_session_payload()["session"]
        self.assertNotIn("media", names(android))
        self.assertNotIn("check what is playing", bridge.build_gpt_session_payload()["instructions"])
        windows = bridge.load_platform("windows")
        with mock.patch.object(bridge, "PLATFORM", windows):
            session = bridge.build_session_payload()["session"]
            self.assertIn("media", names(session))
            self.assertTrue(any("media tool" in part["text"] for part in session["systemInstruction"]["parts"]))
            self.assertIn("check what is playing", bridge.build_gpt_session_payload()["instructions"])

    def test_media_endpoint_controls_windows_media_sessions(self):
        windows = bridge.load_platform("windows")
        with mock.patch.object(bridge, "PLATFORM", windows), mock.patch.object(
            windows, "media_control", return_value=(True, "Paused Spotify.")
        ) as media:
            status, text, _ = self.request("POST", "/media", {"action": "pause", "app": "Spotify"})
            self.assertEqual((status, json.loads(text)["message"]), (200, "Paused Spotify."))
            media.assert_called_once_with("pause", "Spotify")

            self.assertEqual(self.request("POST", "/media", {"action": "next"})[0], 200)
            media.assert_called_with("next", None)

            media.return_value = (False, "Unknown media action: dance.")
            status, text, _ = self.request("POST", "/media", {"action": "dance"})
            self.assertEqual((status, json.loads(text)["error"]), (400, "Unknown media action: dance."))

            media.return_value = (False, "No active media session found.")
            status, text, _ = self.request("POST", "/media", {"action": "play"})
            self.assertEqual((status, json.loads(text)["error"]), (502, "No active media session found."))

            media.reset_mock()
            for bad in ({}, {"action": 3}, {"action": "play", "app": 7}):
                self.assertEqual(self.request("POST", "/media", bad)[0], 400)
            media.assert_not_called()

        status, text, _ = self.request("POST", "/media", {"action": "play"})
        self.assertEqual(status, 400)
        self.assertIn("not available", json.loads(text)["error"])
        self.assertEqual(self.request("POST", "/media", {"action": "play"}, paired=False)[0], 401)

    def test_desktop_tool_is_added_only_on_windows(self):
        names = lambda session: [d["name"] for d in session["tools"][0]["functionDeclarations"]]
        android = bridge.build_session_payload()["session"]
        self.assertNotIn("desktop", names(android))
        self.assertNotIn("desktop tool", bridge.build_gpt_session_payload()["instructions"])
        windows = bridge.load_platform("windows")
        with mock.patch.object(bridge, "PLATFORM", windows):
            session = bridge.build_session_payload()["session"]
            self.assertIn("desktop", names(session))
            self.assertTrue(any("desktop tool" in part["text"] for part in session["systemInstruction"]["parts"]))
            self.assertIn("desktop tool", bridge.build_gpt_session_payload()["instructions"])
            self.assertIn("click approval", bridge.build_gpt_session_payload()["instructions"])

    def test_desktop_endpoint_runs_windows_desktop_actions(self):
        windows = bridge.load_platform("windows")
        snapshot = {
            "ok": True,
            "app": "Notepad",
            "title": "Untitled - Notepad",
            "controls": [{"role": "button", "name": "Save"}],
        }
        with mock.patch.object(bridge, "PLATFORM", windows), mock.patch.object(
            windows, "desktop_control", return_value=(True, snapshot)
        ) as desktop:
            status, text, _ = self.request("POST", "/desktop", {"action": "snapshot"})
            self.assertEqual((status, json.loads(text)["controls"]), (200, snapshot["controls"]))
            desktop.assert_called_once_with("snapshot", {})

            # The bridge forwards only its allowed fields to the platform.
            desktop.reset_mock()
            desktop.return_value = (True, {"token": "tok_1", "preview": {"app": "Notepad", "role": "button", "name": "Save"}})
            status, text, _ = self.request(
                "POST", "/desktop", {"action": "prepare_click", "name": "Save", "role": "button", "approved": True}
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(text)["token"], "tok_1")
            desktop.assert_called_once_with("prepare_click", {"name": "Save", "role": "button"})

            desktop.return_value = (True, {"message": 'Clicked the button "Save" in Notepad.'})
            status, text, _ = self.request("POST", "/desktop", {"action": "execute_click", "token": "tok_1"})
            self.assertEqual((status, json.loads(text)["message"]), (200, 'Clicked the button "Save" in Notepad.'))
            desktop.assert_called_with("execute_click", {"token": "tok_1"})

            desktop.return_value = (False, "Unknown desktop action: dance.")
            status, text, _ = self.request("POST", "/desktop", {"action": "dance"})
            self.assertEqual((status, json.loads(text)["error"]), (400, "Unknown desktop action: dance."))

            desktop.return_value = (False, "Several controls match Save: button \"Save\", button \"Save as\". Nothing was clicked.")
            status, text, _ = self.request("POST", "/desktop", {"action": "prepare_click", "name": "Save"})
            self.assertEqual(status, 409)

            desktop.return_value = (False, "I could not find a control named Cancel in this window.")
            status, text, _ = self.request("POST", "/desktop", {"action": "prepare_click", "name": "Cancel"})
            self.assertEqual(status, 404)

            desktop.return_value = (False, "Desktop automation helper failed.")
            status, text, _ = self.request("POST", "/desktop", {"action": "snapshot"})
            self.assertEqual(status, 502)

            desktop.reset_mock()
            for bad in ({}, {"action": 3}):
                self.assertEqual(self.request("POST", "/desktop", bad)[0], 400)
            desktop.assert_not_called()

        status, text, _ = self.request("POST", "/desktop", {"action": "snapshot"})
        self.assertEqual(status, 400)
        self.assertIn("not available", json.loads(text)["error"])

    def test_desktop_endpoint_never_lets_the_model_approve(self):
        windows = bridge.load_platform("windows")
        with mock.patch.object(bridge, "PLATFORM", windows), mock.patch.object(
            windows, "desktop_control", return_value=(True, {"ok": True})
        ) as desktop:
            self.request(
                "POST", "/desktop",
                {"action": "prepare_click", "name": "Save", "approved": True, "token": "forged"},
            )
            self.request("POST", "/desktop", {"action": "execute_click", "approved": True, "token": "x"})
        self.assertEqual(
            desktop.call_args_list,
            [
                mock.call("prepare_click", {"name": "Save"}),
                mock.call("execute_click", {"token": "x"}),
            ],
        )

    def test_whisper_status_and_transcribe_endpoints(self):
        class FakeWhisper:
            def __init__(self):
                self.warm = []
                self.audio = []

            def status(self, warm=False):
                self.warm.append(warm)
                return {"available": True, "kind": "local"}

            def transcribe(self, wav):
                self.audio.append(wav)
                return "open downloads folder"

        fake = FakeWhisper()
        wav = b"RIFF" + b"\x00" * 60
        import base64
        with mock.patch.object(bridge, "WHISPER", fake):
            status, text, _ = self.request("GET", "/whisper")
            self.assertEqual((status, json.loads(text)), (200, {"available": True, "kind": "local"}))
            self.assertEqual(fake.warm, [False])

            status, text, _ = self.request("GET", "/whisper?warm=1")
            self.assertEqual(status, 200)
            self.assertEqual(fake.warm, [False, True])

            body = {"audio": base64.b64encode(wav).decode("ascii")}
            status, text, _ = self.request("POST", "/transcribe", body)
            self.assertEqual((status, json.loads(text)), (200, {"ok": True, "text": "open downloads folder"}))
            self.assertEqual(fake.audio, [wav])

            for bad in ({}, {"audio": ""}, {"audio": "not base64!"}, {"audio": base64.b64encode(b"hello").decode()}):
                self.assertEqual(self.request("POST", "/transcribe", bad)[0], 400)
            self.assertEqual(
                self.request("POST", "/transcribe", {"audio": "A" * 900_001})[0], 413
            )
            self.assertEqual(len(fake.audio), 1)

            fake.status = mock.Mock(side_effect=RuntimeError("boom"))
            status, text, _ = self.request("GET", "/whisper")
            self.assertEqual(status, 200)
            self.assertFalse(json.loads(text)["available"])

            fake.status = mock.Mock(return_value={"available": True, "kind": "local"})
            fake.transcribe = mock.Mock(side_effect=bridge.WhisperUnavailable("Local Whisper is not installed."))
            status, text, _ = self.request("POST", "/transcribe", body)
            self.assertEqual(status, 503)
            self.assertIn("not installed", json.loads(text)["error"])
            fake.transcribe = mock.Mock(side_effect=bridge.WhisperError("Whisper returned HTTP 500."))
            status, text, _ = self.request("POST", "/transcribe", body)
            self.assertEqual(status, 502)
            self.assertIn("HTTP 500", json.loads(text)["error"])

    # Voice engines (Gemini and GPT-Live)

    def test_voice_endpoint_picks_an_available_engine(self):
        status, text, _ = self.request("GET", "/voice")
        self.assertEqual((status, json.loads(text)["engine"]), (200, "gemini"))

        self.voice_models = [
            {"model": "gemini-3.8-live", "engine": "gemini-live", "transports": ["websocket"], "available": True},
            {"model": "gpt-live-1.1", "engine": "openai-live", "transports": ["webrtc"], "available": True},
        ]
        self.assertEqual(json.loads(self.request("GET", "/voice")[1])["engine"], "gemini")

        self.voice_models = [
            {"model": "gemini-3.8-live", "engine": "gemini-live", "transports": ["websocket"], "available": False},
            {"model": "gpt-realtime-2.1", "engine": "openai-realtime", "transports": ["webrtc"], "available": True},
            {"model": "gpt-live-1.1", "engine": "openai-live", "transports": ["webrtc"], "available": True},
        ]
        choice = json.loads(self.request("GET", "/voice")[1])
        self.assertEqual(
            choice,
            {"engine": "gpt-live", "model": "gpt-live-1.1", "transport": "webrtc"},
        )
        self.assertEqual(self.request("GET", "/voice", paired=False)[0], 401)

    def test_gpt_live_payload_and_session_request(self):
        (self.home / "memory.md").write_text("I like tea.", encoding="utf-8")
        self.voice_session_response = {"transport": {"type": "webrtc", "sdp": "v=0 answer"}}
        turns = [
            {"role": "user", "parts": [{"text": "Hello"}]},
            {"role": "model", "parts": [{"text": "Hi there"}]},
        ]
        status, text, _ = self.request(
            "POST",
            "/session",
            {"engine": "gpt-live", "model": "gpt-live-1.1", "sdp": "v=0 offer", "turns": turns, "browser": True},
        )
        self.assertEqual(status, 200)
        response = json.loads(text)["data"]
        self.assertEqual(response["transport"], {"type": "webrtc", "sdp": "v=0 answer"})
        self.assertEqual((response["engine"], response["model"]), ("gpt-live", "gpt-live-1.1"))

        sent = self.voice_session_requests[-1]
        self.assertEqual(sent["model"], "gpt-live-1.1")
        self.assertEqual(sent["transport"], {"type": "webrtc", "sdp": "v=0 offer"})
        session = sent["session"]
        self.assertEqual(session["delegation"], {"type": "client", "acknowledgement_delay_ms": 800})
        self.assertEqual(session["audio"], {"output": {"voice": "marin"}})
        self.assertIn("browser tabs", session["instructions"])
        self.assertIn("I like tea.", session["instructions"])
        self.assertEqual(session["input"], [
            {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "Hello"}]},
            {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Hi there"}]},
        ])

        # A non-GPT model name is ignored, and an empty offer stays on Gemini.
        self.request("POST", "/session", {"sdp": "v=0 offer", "model": "gemini-3.8-live"})
        self.assertEqual(self.voice_session_requests[-1]["model"], "gpt-live-1.1")
        self.request("POST", "/session", {"history": False})
        self.assertEqual(self.voice_session_requests[-1]["model"], "gemini-3.8-live")
        self.assertEqual(self.voice_session_requests[-1]["transport"], {"type": "websocket"})

        # Without the browser extension, browser control is not advertised.
        payload = bridge.build_gpt_session_payload(browser=False)
        self.assertNotIn("browser tabs", payload["instructions"])
        self.assertNotIn("browser", json.dumps(payload).lower())

    def test_gpt_live_history_keeps_newest_turns_within_limits(self):
        turns = [
            {"role": "user" if i % 2 == 0 else "model", "parts": [{"text": f"line {i} " + "x" * 300}]}
            for i in range(60)
        ]
        session = bridge.build_gpt_session_payload(turns)
        self.assertLessEqual(len(session["input"]), 40)
        self.assertIn("line 59", json.dumps(session["input"]))
        self.assertNotIn("line 0 ", json.dumps(session["input"]))
        self.assertEqual(bridge.gpt_live_history([{"role": "user", "parts": [{"text": ""}]}]), [])
        self.assertEqual(bridge.gpt_live_history("not a list"), [])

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

    def test_a_too_long_request_is_reported_cleanly(self):
        with mock.patch.object(bridge, "run_cmd", side_effect=bridge.CommandTooLong):
            payload, error = bridge.api_post("/api/session/ses_1/prompt", {"text": "x"})
        self.assertIsNone(payload)
        self.assertIn("too long", error)
        self.assertIn("Nothing was sent", error)

    def test_api_errors_prefer_the_json_message_on_stdout(self):
        failed = subprocess.CompletedProcess(
            ["opencode"], 1,
            json.dumps({"message": "Unsupported voice model: gemini-3.8-live."}),
            "HTTP 400 Bad Request",
        )
        self.assertEqual(bridge.api_error_detail(failed), "Unsupported voice model: gemini-3.8-live.")
        plain = subprocess.CompletedProcess(["opencode"], 1, "", "boom")
        self.assertEqual(bridge.api_error_detail(plain), "boom")

    def test_unpaired_errors_use_the_android_wording(self):
        status, text, _ = self.request("GET", "/target", paired=False)
        self.assertEqual((status, json.loads(text)["error"]), (401, self.platform.NOT_PAIRED))

    def test_main_stops_with_a_clear_message_without_opencode(self):
        with mock.patch.object(bridge, "opencode", side_effect=RuntimeError("OpenCode was not found")), mock.patch(
            "builtins.print"
        ) as printed:
            self.assertEqual(bridge.main(), 1)
        self.assertIn("OpenCode was not found", printed.call_args[0][0])

    def test_main_stops_with_a_clear_message_when_the_port_is_taken(self):
        class Taken:
            def __init__(self, *args, **kwargs):
                raise OSError("address in use")

        with mock.patch.object(bridge, "load_token", return_value="t"), mock.patch.object(
            bridge, "ThreadingHTTPServer", Taken
        ), mock.patch("builtins.print") as printed:
            self.assertEqual(bridge.main(), 1)
        messages = " ".join(str(call.args[0]) for call in printed.call_args_list)
        self.assertIn("could not listen", messages)
        self.assertIn(str(bridge.PORT), messages)


class RunCmdTest(unittest.TestCase):
    """Real child processes, not fakes: arguments, encoding and timeouts."""

    def test_arguments_are_passed_through_without_a_shell(self):
        text = 'quote " & echo INJECTED %USERNAME%\nline two café 🎉'
        script = "import sys; sys.stdout.buffer.write(sys.argv[1].encode('utf-8'))"
        result = REAL_RUN_CMD([sys.executable, "-c", script, text], 20)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, text)
        self.assertEqual(result.stderr, "")

    def test_bad_utf8_is_replaced_instead_of_failing(self):
        script = "import sys; sys.stdout.buffer.write(b'ok \\xff end')"
        result = REAL_RUN_CMD([sys.executable, "-c", script], 20)
        self.assertEqual(result.stdout, "ok \ufffd end")

    def test_stdin_and_environment_can_be_passed(self):
        script = (
            "import os, sys; "
            "print(os.environ.get('VOICE_TEST_VAR', ''), end='|'); "
            "print(sys.stdin.read().strip())"
        )
        result = REAL_RUN_CMD(
            [sys.executable, "-c", script],
            20,
            input_text="hello café\n",
            env=dict(os.environ, VOICE_TEST_VAR="value"),
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "value|hello café")

    def test_a_timeout_stops_the_whole_process_tree(self):
        with tempfile.TemporaryDirectory() as folder:
            marker = Path(folder) / "survived"
            # Windows startup/process creation can take longer on loaded CI
            # runners; give the parent enough time to spawn the child before the
            # timeout so the test always exercises the process-tree kill.
            timeout = 1.2 if sys.platform == "win32" else 0.5
            child_delay = 2.5 if sys.platform == "win32" else 1.5
            script = (
                "import subprocess, sys, time\n"
                "subprocess.Popen([sys.executable, '-c', "
                f"'import time, pathlib, sys; time.sleep({child_delay}); "
                "pathlib.Path(sys.argv[1]).write_text(\"x\")', sys.argv[1]])\n"
                "time.sleep(30)\n"
            )
            with self.assertRaises(subprocess.TimeoutExpired):
                REAL_RUN_CMD([sys.executable, "-c", script, str(marker)], timeout)
            time.sleep(child_delay + 0.8)
            self.assertFalse(marker.exists())

    @unittest.skipUnless(sys.platform == "win32", "Windows command-line limit")
    def test_a_command_line_over_the_windows_limit_is_refused_before_running(self):
        with self.assertRaises(bridge.CommandTooLong):
            REAL_RUN_CMD([sys.executable, "-c", "pass", "x" * 33000], 5)


if __name__ == "__main__":
    unittest.main()
