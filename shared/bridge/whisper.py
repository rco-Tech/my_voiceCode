"""Optional local Whisper speech recognition for the bridge.

Supports either an external whisper.cpp ``/inference`` endpoint (for example
from the Studio helper on 127.0.0.1:8178) or a managed ``whisper-server``
binary placed in the state folder together with a GGML model. The server is
started lazily, binds to loopback with a random request path, and keeps audio
on this computer. The approach mirrors OpenSky's local Whisper setup (MIT).
"""

import atexit
import io
import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
from pathlib import Path


class WhisperError(Exception):
    """Whisper was configured but could not transcribe."""


class WhisperUnavailable(WhisperError):
    """Local Whisper is not installed/configured or did not start."""


def _silence_wav(rate=16000, seconds=1.0):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * int(rate * seconds))
    return buffer.getvalue()


def _free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _is_loopback_url(url):
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and parsed.hostname in (
        "127.0.0.1", "localhost", "::1",
    )


def _inference_url(url):
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path
    if not path or path == "/":
        path = "/inference"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def _multipart(fields, file_field, filename, content_type, content, boundary):
    parts = []
    for name, value in fields:
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode("utf-8")
        )
    parts.append(
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode("utf-8")
        + content
        + b"\r\n"
    )
    parts.append(f"--{boundary}--\r\n".encode("ascii"))
    return b"".join(parts)


class WhisperService:
    def __init__(self, state_dir, env=None):
        self.env = os.environ if env is None else env
        self.state_dir = Path(state_dir)
        self.folder = Path(
            self.env.get("VOICE_WHISPER_DIR", "").strip()
            or (self.state_dir / "whisper")
        ).expanduser()
        self.external_url = self.env.get("VOICE_WHISPER_URL", "").strip()
        if self.external_url and not _is_loopback_url(self.external_url):
            self.external_url = ""
            self._bad_external = True
        else:
            self._bad_external = False
        self.language = self.env.get("VOICE_WHISPER_LANGUAGE", "").strip()
        self._lock = threading.RLock()
        self._proc = None
        self._base = ""
        self._warmed = False
        atexit.register(self.close)

    def _binaries(self):
        override = self.env.get("VOICE_WHISPER_BIN", "").strip()
        if override:
            path = Path(override).expanduser()
            return [path] if path.is_file() else []
        names = (
            ["whisper-server.exe", "whisper-server-compat.exe"]
            if os.name == "nt"
            else ["whisper-server"]
        )
        found = []
        for name in names:
            candidate = self.folder / name
            if candidate.is_file():
                found.append(candidate)
        if not found:
            which = shutil.which("whisper-server.exe" if os.name == "nt" else "whisper-server")
            if which:
                found.append(Path(which))
        return found

    def _model(self):
        override = self.env.get("VOICE_WHISPER_MODEL", "").strip()
        if override:
            path = Path(override).expanduser()
            if not path.is_absolute():
                path = self.folder / path
            return path if path.is_file() else None
        preferred = self.folder / "ggml-base-q5_1.bin"
        if preferred.is_file():
            return preferred
        try:
            models = sorted(self.folder.glob("ggml-*.bin"))
        except OSError:
            models = []
        return models[0] if models else None

    def _unavailable_reason(self):
        if self._bad_external:
            return "VOICE_WHISPER_URL must be a local loopback http(s) address."
        if self.external_url:
            return ""
        if not self._binaries():
            return (
                f"Local Whisper is not installed. Put whisper-server and a ggml model "
                f"in {self.folder}, or set VOICE_WHISPER_URL to a local whisper.cpp endpoint."
            )
        if not self._model():
            return (
                f"Local Whisper model not found. Put a ggml-*.bin model in {self.folder} "
                "or set VOICE_WHISPER_MODEL."
            )
        return ""

    def available(self):
        return bool(self.external_url or not self._unavailable_reason())

    def status(self, warm=False):
        reason = self._unavailable_reason()
        if reason:
            return {"available": False, "kind": "local", "reason": reason}
        kind = "external" if self.external_url else "local"
        if warm:
            self.ensure_ready()
        return {"available": True, "kind": kind}

    def _post(self, url, wav_bytes, timeout):
        boundary = "----voicecode" + secrets.token_hex(8)
        fields = [("response_format", "json")]
        if self.language:
            fields.append(("language", self.language))
        body = _multipart(
            fields, "file", "audio.wav", "audio/wav", wav_bytes, boundary
        )
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            detail = ""
            try:
                detail = error.read(200).decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                pass
            raise WhisperError(
                "Whisper returned HTTP " + str(error.code) + ((" " + detail.strip()) if detail.strip() else "")
            ) from error
        except Exception as error:  # noqa: BLE001
            raise WhisperError(f"Could not reach local Whisper: {error}") from error
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except Exception as error:  # noqa: BLE001
            raise WhisperError("Local Whisper returned an unexpected response.") from error
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str):
            raise WhisperError("Local Whisper returned no text.")
        return text.strip()

    def _health_ok(self, base):
        try:
            with urllib.request.urlopen(base + "/health", timeout=0.6) as response:
                data = json.loads(response.read().decode("utf-8", "replace"))
            return isinstance(data, dict) and data.get("status") == "ok"
        except Exception:  # noqa: BLE001
            return False

    def _reset_process(self):
        proc = self._proc
        self._proc = None
        self._base = ""
        self._warmed = False
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except Exception:  # noqa: BLE001
            pass
        if proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:  # noqa: BLE001
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass

    def close(self):
        with self._lock:
            self._reset_process()

    def _start_server(self):
        binaries = self._binaries()
        model = self._model()
        reason = self._unavailable_reason()
        if reason or not binaries or model is None:
            raise WhisperUnavailable(reason or "Local Whisper is not installed.")
        port = _free_port()
        request_path = "/" + secrets.token_hex(16)
        base = f"http://127.0.0.1:{port}{request_path}"
        last_error = "Local Whisper did not start."
        for binary in binaries:
            args = [
                str(binary),
                "--host", "127.0.0.1",
                "--port", str(port),
                "--request-path", request_path,
                "--model", model.name if model.parent == self.folder else str(model),
            ]
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            try:
                proc = subprocess.Popen(
                    args,
                    cwd=str(self.folder),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
            except OSError as error:
                last_error = f"Could not start local Whisper ({binary.name}): {error}"
                continue
            deadline = time.monotonic() + 30
            healthy = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    break
                if self._health_ok(base):
                    healthy = True
                    break
                time.sleep(0.1)
            if not healthy:
                code = proc.poll()
                try:
                    proc.kill()
                except Exception:  # noqa: BLE001
                    pass
                last_error = f"Local Whisper did not start (exit {code})."
                # A CPU without AVX can crash the faster build; try the compat one.
                if code == 0xC000001D and binary != binaries[-1]:
                    continue
                if code is not None and code < 0:
                    code = code & 0xFFFFFFFF
                    if code == 0xC000001D and binary != binaries[-1]:
                        continue
                continue
            self._proc = proc
            self._base = base
            try:
                self._post(base + "/inference", _silence_wav(), timeout=45)
                self._warmed = True
            except WhisperError as error:
                self._reset_process()
                last_error = str(error)
                continue
            return base
        raise WhisperUnavailable(last_error)

    def ensure_ready(self):
        with self._lock:
            if self.external_url:
                url = _inference_url(self.external_url)
                if not self._warmed:
                    try:
                        self._post(url, _silence_wav(), timeout=45)
                    except WhisperError as error:
                        raise WhisperUnavailable(str(error)) from error
                    self._warmed = True
                return url
            proc = self._proc
            if proc is not None and proc.poll() is None and self._base:
                return self._base
            if proc is not None:
                self._reset_process()
            base = self._start_server()
            return base

    def transcribe(self, wav_bytes):
        if not isinstance(wav_bytes, (bytes, bytearray)) or len(wav_bytes) < 44:
            raise WhisperError("Invalid audio.")
        if len(wav_bytes) > 800_000:
            raise WhisperError("The audio clip is too long.")
        with self._lock:
            if not self.available():
                raise WhisperUnavailable(self._unavailable_reason() or "Local Whisper is not available.")
            try:
                base = self.ensure_ready()
            except WhisperUnavailable:
                raise
            url = _inference_url(self.external_url) if self.external_url else base + "/inference"
            try:
                return self._post(url, bytes(wav_bytes), timeout=45)
            except WhisperError:
                if not self.external_url:
                    self._reset_process()
                raise
