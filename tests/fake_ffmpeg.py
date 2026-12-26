"""Real child process that stands in for ffmpeg, so no test needs the encoder."""

import os
import sys
from pathlib import Path

PROGRAM = """#!{python} -S
import os, signal, sys, time

behavior = "{behavior}"
if "-version" in sys.argv:
    print("ffmpeg version 7.1")
    raise SystemExit
with open(__file__ + ".pids", "a") as pids:
    pids.write(str(os.getpid()) + "\\n")
output = sys.stdout.buffer
if behavior == "crash":
    sys.stderr.write("Unknown encoder 'libx264'\\n")
    raise SystemExit(8)
if behavior == "noisy":
    sys.stderr.write("past duration too large\\n" * 20000)
if behavior == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if behavior == "tidy":
    def leave(*_arguments):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        os.write(1, bytes(1000000))
        os._exit(0)

    signal.signal(signal.SIGTERM, leave)
while behavior == "flood":
    output.write(bytes(65536))
while frames := sys.stdin.buffer.read1(65536):
    if behavior != "silent":
        output.write(frames)
        output.flush()
if behavior == "tidy":
    leave()
while behavior == "stubborn":
    time.sleep(1)
"""


class FakeFfmpeg:
    """
    Program that answers every frame it reads with the same bytes.

    ``behavior`` applies to the processes started from then on: ``crash``,
    ``flood`` (video nobody asked for), ``noisy`` (a full error pipe), ``silent``
    (no video), ``stubborn`` (ignores the request to leave) and ``tidy`` (leaves only
    after writing what it still had, as ffmpeg does).
    """

    def __init__(self, folder):
        self.path = folder / "ffmpeg"
        self._pids = folder / "ffmpeg.pids"
        self.behave("")

    def behave(self, behavior):
        self.path.write_text(PROGRAM.format(python=sys.executable, behavior=behavior))
        self.path.chmod(0o755)

    @property
    def started(self):
        """The process ids of every encoder that was started."""
        if not self._pids.exists():
            return []
        return [int(pid) for pid in self._pids.read_text().split()]

    @property
    def running(self):
        """The ones that still exist, a process nobody collected included."""
        return [pid for pid in self.started if _exists(pid)]


def _exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return Path(f"/proc/{pid}").exists()
