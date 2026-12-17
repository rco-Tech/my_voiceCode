"""Run external commands safely, without a shell.

Shared by the bridge and the platform modules. On Windows, commands never go
through cmd.exe: the command line is checked against Windows' limit, output is
decoded as UTF-8, no console window is shown, and a timeout stops the whole
process tree.
"""

import os
import signal
import subprocess

MAX_COMMAND_LINE = 32767
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class CommandTooLong(ValueError):
    """The command line is longer than Windows can pass to a process."""


def _kill_tree(process):
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
                timeout=15,
            )
        except Exception:  # noqa: BLE001
            pass
    elif hasattr(os, "killpg"):
        try:
            os.killpg(process.pid, signal.SIGKILL)
            return
        except ProcessLookupError:
            pass
    try:
        process.kill()
    except OSError:
        pass


def run_cmd(command, timeout, cwd=None, input_text=None, env=None):
    """Run a command and return CompletedProcess with UTF-8 decoded text."""
    command = [str(part) for part in command]
    options = {
        "stdin": subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": cwd,
        "env": env,
    }
    if os.name == "nt":
        line = subprocess.list2cmdline(command)
        if len(line) >= MAX_COMMAND_LINE:
            raise CommandTooLong("The command line is too long for Windows.")
        process = subprocess.Popen(command, creationflags=CREATE_NO_WINDOW, **options)
    else:
        # The Termux tools are scripts that start a helper. Stopping only the
        # script on a timeout would leave the helper running for good, so give
        # each command its own process group and stop the whole group.
        process = subprocess.Popen(command, start_new_session=True, **options)
    try:
        stdout, stderr = process.communicate(input=input_text, timeout=timeout)
    except BaseException:
        _kill_tree(process)
        try:
            process.communicate(timeout=5)
        except Exception:  # noqa: BLE001
            pass
        raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
