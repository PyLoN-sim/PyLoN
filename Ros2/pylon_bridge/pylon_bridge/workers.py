"""Host-side helpers for isolated PyLoNLab processes. No ROS imports.

Use new output directories, distinct installed copies and separate DDS domains.
A worker never switches the game save folder or reaches into another installation.
"""
from contextlib import ExitStack
from dataclasses import dataclass
import os
from pathlib import Path
import re
import socket
import time
import uuid


def _tag(value):
    if not isinstance(value, str) or not re.fullmatch(r"Lab-[A-Za-z0-9_-]{1,50}", value):
        raise ValueError("invalid fixture label")
    return value


@dataclass(frozen=True)
class Worker:
    name: str
    game: Path
    output: Path
    state: int
    command: int
    domain: int

    @property
    def queue(self):
        return self.game / "PluginData" / "PyLoNLab"

    @property
    def saves(self):
        return self.game / "saves" / "PyLoNLab"

    def ksp_args(self, *, timeline=False):
        return ["-pylonExperiment", "-pylonContacts", *(["-pylonTimeline"] if timeline else []),
                f"-pylon-statePort={self.state}",
                f"-pylon-commandPort={self.command}", "-screen-fullscreen", "0",
                "-screen-width", "800", "-screen-height", "600", "-logFile", str(self.output / "Player.log")]

    def bridge_args(self, host):
        return ["--port", str(self.state), "--command-port", str(self.command),
                "--command-host", host, "--publish-clock"]

    def request(self, action, value):
        """Publish one exclusive local request. No overwrites. Single writer per queue."""
        if action in ("load", "save"):
            fixture = self.saves / (_tag(value) + ".sfs")
            if action == "load" and not fixture.is_file():
                raise FileNotFoundError(fixture)
            if action == "save" and fixture.exists():
                raise FileExistsError(fixture)
        elif action == "time":
            if value not in ("pause", "resume") and not (
                    isinstance(value, str) and value.isascii() and value.isdecimal() and 1 <= int(value) <= 500):
                raise ValueError("invalid time request")
        elif action == "quit":
            if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", value):
                raise ValueError("expected game process id")
        elif action != "inspect" or value != "inspect":
            raise ValueError("unknown experiment request")
        tmp = self.queue / (uuid.uuid4().hex + ".tmp")
        with tmp.open("x", encoding="ascii") as f:
            f.write(value)
        # Windows rename is exclusive. POSIX rename may replace a pending command.
        destination = self.queue / (action + ".request")
        try:
            if os.name == "nt":
                os.rename(tmp, destination)
            else:
                os.link(tmp, destination)
        finally:
            tmp.unlink(missing_ok=True)

    def load(self, label, *, instance=None, timeout=60., alive=lambda: True):
        """Wait for a new marker, not an old result with a matching vessel UUID."""
        if not 0 < timeout <= 300:
            raise ValueError("invalid load timeout")
        pattern = "*_" + _tag(label) + ".ready"
        old = set(self.queue.glob(pattern))
        self.request("load", label)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not alive():
                raise RuntimeError(f"{self.name} exited during restore")
            fresh = set(self.queue.glob(pattern)) - old
            if fresh:
                path, = fresh
                try:
                    observed = path.read_text(encoding="ascii").strip()
                except PermissionError:
                    observed = ""
                if observed:
                    if not re.fullmatch("[a-f0-9]{32}", observed) or (
                            instance is not None and observed != instance):
                        raise ValueError("wrong KSP process")
                    return path, observed
            time.sleep(.08)
        raise TimeoutError(f"{self.name} readiness timeout")


def check_workers(workers, *, check_ports=True):
    """Validate disjoint game trees, output directories, DDS domains and UDP pairs.

    The local host must still check capacity, running processes, existing domain
    users and container ownership, then compare the ready UUID to the live stream.
    """
    names, directories, ports, domains = set(), [], set(), set()
    for w in workers:
        if not re.fullmatch("[a-z0-9][a-z0-9_-]{0,62}", w.name) or w.name in names:
            raise ValueError("invalid or duplicate worker name")
        names.add(w.name)
        if type(w.domain) is not int or not 0 <= w.domain <= 232 or w.domain in domains:
            raise ValueError("invalid or repeated DDS domain")
        domains.add(w.domain)
        for port in (w.state, w.command):
            if type(port) is not int or not 1024 <= port <= 65535 or port in ports:
                raise ValueError("invalid or repeated UDP port")
            ports.add(port)
        for p in (w.game, w.output, w.queue, w.saves):
            if not p.is_dir() or p.is_symlink() or p.resolve() != p.absolute():
                raise ValueError("use existing physical worker directories")
        for p in (w.game.resolve(), w.output.resolve()):
            if any(p.is_relative_to(q) or q.is_relative_to(p) for q in directories):
                raise ValueError("overlapping worker paths")
            directories.append(p)
        requests = ("load", "save", "quit", "inspect", "time")
        if any((w.queue / (k + ".request")).exists() for k in requests) or any(w.output.iterdir()):
            raise ValueError("expected an idle queue and fresh log directory")
    if not names:
        raise ValueError("empty worker plan")
    if check_ports:
        with ExitStack() as stack:
            for port in sorted(ports):
                sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                sock.bind(("0.0.0.0", port))
