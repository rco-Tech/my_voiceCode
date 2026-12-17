"""Local Whisper service tests. No model or microphone needed.

Run: python -m unittest discover -s tests
"""

import importlib.util
import io
import json
import os
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("bridge_whisper", REPO / "shared" / "bridge" / "whisper.py")
whisper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(whisper)


def wav_bytes(seconds=0.5):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buffer.getvalue()


class FakeProcess:
    def __init__(self):
        self.stdin = mock.Mock()
        self.returncode = None
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.returncode = 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.killed = True
        self.returncode = 1


class WhisperServiceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.state = self.root / "state"
        self.state.mkdir()

    def test_unavailable_without_binary_or_model(self):
        service = whisper.WhisperService(self.state, env={})
        service.close()
        self.assertFalse(service.available())
        status = service.status()
        self.assertFalse(status["available"])
        self.assertIn("whisper-server", status["reason"])
        with self.assertRaises(whisper.WhisperUnavailable):
            service.transcribe(wav_bytes())

    def test_external_url_must_be_loopback(self):
        service = whisper.WhisperService(
            self.state, env={"VOICE_WHISPER_URL": "http://example.com/inference"}
        )
        service.close()
        self.assertFalse(service.available())
        self.assertIn("loopback", service.status()["reason"])

    def test_external_url_warm_and_transcribe(self):
        service = whisper.WhisperService(
            self.state, env={"VOICE_WHISPER_URL": "http://127.0.0.1:8178"}
        )
        self.addCleanup(service.close)
        self.assertTrue(service.available())
        with mock.patch.object(service, "_post", return_value="hello world") as post:
            self.assertEqual(service.status(warm=True), {"available": True, "kind": "external"})
            self.assertEqual(post.call_count, 1)
            warm_wav = post.call_args[0][1]
            self.assertTrue(warm_wav.startswith(b"RIFF"))
            self.assertEqual(service.transcribe(wav_bytes()), "hello world")
            self.assertEqual(post.call_args[0][0], "http://127.0.0.1:8178/inference")
        self.assertEqual(service.status()["kind"], "external")

    def test_managed_files_are_discovered(self):
        folder = self.state / "whisper"
        folder.mkdir()
        binary = folder / ("whisper-server.exe" if os.name == "nt" else "whisper-server")
        binary.write_bytes(b"")
        model = folder / "ggml-base-q5_1.bin"
        model.write_bytes(b"model")
        service = whisper.WhisperService(self.state, env={})
        self.addCleanup(service.close)
        self.assertEqual(service.status(), {"available": True, "kind": "local"})
        self.assertEqual(service._model(), model)
        self.assertEqual(service._binaries(), [binary])

    def test_managed_server_starts_and_transcribes(self):
        folder = self.state / "whisper"
        folder.mkdir()
        binary = folder / ("whisper-server.exe" if os.name == "nt" else "whisper-server")
        binary.write_bytes(b"")
        (folder / "ggml-base-q5_1.bin").write_bytes(b"model")
        service = whisper.WhisperService(self.state, env={})
        self.addCleanup(service.close)
        proc = FakeProcess()
        with mock.patch.object(whisper.subprocess, "Popen", return_value=proc) as popen, mock.patch.object(
            service, "_health_ok", return_value=True
        ), mock.patch.object(service, "_post", return_value="") as post:
            result = service.transcribe(wav_bytes())
        self.assertEqual(result, "")
        args = popen.call_args[0][0]
        self.assertEqual(args[0], str(binary))
        self.assertIn("--host", args)
        self.assertIn("127.0.0.1", args)
        self.assertIn("--request-path", args)
        request_path = args[args.index("--request-path") + 1]
        self.assertRegex(request_path, r"^/[a-f0-9]{32}$")
        self.assertEqual(args[-2:], ["--model", "ggml-base-q5_1.bin"])
        self.assertEqual(popen.call_args[1]["stdin"], whisper.subprocess.PIPE)
        self.assertEqual(popen.call_args[1]["cwd"], str(folder))
        # Warm-up silence plus the real clip both went to the random path.
        self.assertEqual(post.call_count, 2)
        url = post.call_args[0][0]
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/[a-f0-9]{32}/inference$")
        self.assertTrue(url.endswith(request_path + "/inference"))

    def test_managed_server_restarts_after_exit(self):
        folder = self.state / "whisper"
        folder.mkdir()
        binary = folder / ("whisper-server.exe" if os.name == "nt" else "whisper-server")
        binary.write_bytes(b"")
        (folder / "ggml-base-q5_1.bin").write_bytes(b"model")
        service = whisper.WhisperService(self.state, env={})
        self.addCleanup(service.close)
        first, second = FakeProcess(), FakeProcess()
        with mock.patch.object(whisper.subprocess, "Popen", side_effect=[first, second]) as popen, mock.patch.object(
            service, "_health_ok", return_value=True
        ), mock.patch.object(service, "_post", return_value=""):
            self.assertEqual(service.transcribe(wav_bytes()), "")
            first.returncode = 1
            self.assertEqual(service.transcribe(wav_bytes()), "")
        self.assertEqual(popen.call_count, 2)

    def test_managed_start_failure_is_reported(self):
        folder = self.state / "whisper"
        folder.mkdir()
        binary = folder / ("whisper-server.exe" if os.name == "nt" else "whisper-server")
        binary.write_bytes(b"")
        (folder / "ggml-base-q5_1.bin").write_bytes(b"model")
        service = whisper.WhisperService(self.state, env={})
        self.addCleanup(service.close)
        proc = FakeProcess()
        proc.returncode = 5
        with mock.patch.object(whisper.subprocess, "Popen", return_value=proc):
            with self.assertRaises(whisper.WhisperUnavailable) as caught:
                service.ensure_ready()
        self.assertIn("did not start", str(caught.exception))

    def test_audio_limits_and_wav_validation(self):
        service = whisper.WhisperService(self.state, env={})
        self.addCleanup(service.close)
        with self.assertRaises(whisper.WhisperError):
            service.transcribe(b"x" * 10)
        with self.assertRaises(whisper.WhisperError):
            service.transcribe(b"x" * 900_000)

    def test_silence_wav_is_valid_16khz_mono(self):
        data = whisper._silence_wav()
        self.assertTrue(data.startswith(b"RIFF"))
        with wave.open(io.BytesIO(data), "rb") as handle:
            self.assertEqual(
                (handle.getframerate(), handle.getnchannels(), handle.getsampwidth()),
                (16000, 1, 2),
            )
        self.assertEqual(whisper._inference_url("http://127.0.0.1:8178"), "http://127.0.0.1:8178/inference")
        self.assertEqual(
            whisper._inference_url("http://127.0.0.1:8178/api"), "http://127.0.0.1:8178/api"
        )


if __name__ == "__main__":
    unittest.main()
