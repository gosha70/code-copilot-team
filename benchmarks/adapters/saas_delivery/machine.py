# benchmarks.adapters.saas_delivery.machine — the machine an attempt runs in.
#
# FR-8 of specs/saas-delivery-benchmark: an attempt must not be able to read
# the evaluator's files, which are on the same Mac. ``LimaMachine`` is a fresh
# copy of one prepared virtual machine (machine.yaml) that shares no folder
# with the host, has its own Docker and cannot connect to the host. ``probe``
# proves that before an attempt starts, and counts a check that could not be
# carried out as a failure: "closed" because the tool was missing proves
# nothing.
#
#   PYTHONPATH=.:scripts python3 -m benchmarks.adapters.saas_delivery.machine prepare
#   PYTHONPATH=.:scripts python3 -m benchmarks.adapters.saas_delivery.machine check
#
# Only machines whose name starts with NAME_PREFIX are ever touched.

from __future__ import annotations

import contextlib
import functools
import hashlib
import http.server
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from typing import Iterator, Mapping, Optional, Protocol, Sequence

NAME_PREFIX = "cct-bench-"
# The prepared machine can have another name, so that a new one can be made
# while the old one is still in use.
BASE_NAME = os.environ.get("CCT_SAAS_DELIVERY_BASE_MACHINE") or NAME_PREFIX + "base"
TEMPLATE = Path(__file__).with_name("machine.yaml")
GUEST_HOME = "/home/bench"
GUEST_NAME = "workstation"
TEMPLATE_RECORD = GUEST_HOME + "/.machine-template"
PROBE_IMAGE = "alpine:3"
PROBE_INTERNET_URL = "https://pypi.org/simple/pip/"
PROBE_CONNECT_SECONDS = 4
PROBE_SECONDS = 600
LIMACTL_SECONDS = 300
CREATE_SECONDS = 1800  # downloads the image, Docker and what the starting project needs
KILL_GRACE_SECONDS = 10
TIMEOUT_EXIT = 124

RESULT_CLOSED = "closed"
RESULT_REACHED = "reached"
RESULT_NOT_TRIED = "not tried"
RESULT_OK = "ok"

# Reads KEY='value' lines from its input, so that no secret is in an argument
# list, which any process of the same machine can read.
_RUN_WITH_ENV = 'set -a; eval "$(cat)"; set +a; exec "$@" </dev/null'


class MachineError(RuntimeError):
    """The machine could not be created, reached or removed."""


class Machine(Protocol):
    isolated: bool

    def start(self) -> None: ...
    def put(self, src: Path, dst: str) -> None: ...
    def run(self, argv: Sequence[str], *, cwd: Optional[str] = None,
            env: Optional[Mapping[str, str]] = None,
            timeout: Optional[float] = None) -> "subprocess.CompletedProcess[str]": ...
    def get(self, src: str, dst: Path) -> None: ...
    def probe(self) -> dict: ...
    def image_sha256(self) -> str: ...
    def clear_docker(self) -> None: ...
    def destroy(self) -> None: ...


class LocalMachine:
    """A directory of this computer. For the fixture run only: it isolates nothing."""

    isolated = False

    def __init__(self, root: Path) -> None:
        self.root = root

    def _path(self, guest: Optional[str]) -> Path:
        return self.root / (guest or "").lstrip("/")

    def start(self) -> None:
        self.root.mkdir(parents=True)

    def put(self, src: Path, dst: str) -> None:
        _copy(src, self._path(dst))

    def get(self, src: str, dst: Path) -> None:
        _copy(self._path(src), dst)

    def run(self, argv, *, cwd=None, env=None, timeout=None):
        return subprocess.run(list(argv), cwd=self._path(cwd), env=env, timeout=timeout,
                              capture_output=True, text=True, check=False)

    def probe(self) -> dict:
        return {"passed": False, "checks": [{"name": "separate machine", "result": RESULT_NOT_TRIED}]}

    def image_sha256(self) -> str:
        return ""

    def clear_docker(self) -> None:
        """Nothing: this computer's Docker is its owner's."""

    def destroy(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)


class LimaMachine:
    """A copy of the prepared virtual machine, for one attempt."""

    isolated = True

    def __init__(self, name: str) -> None:
        if not re.fullmatch(re.escape(NAME_PREFIX) + r"[a-z0-9][a-z0-9-]*", name):
            raise MachineError(f"not a benchmark machine: {name!r}")
        self.name = name

    def start(self) -> None:
        if self.name == BASE_NAME:
            raise MachineError("an attempt runs in a copy, not in the prepared machine")
        _limactl("clone", "--tty=false", "--mount-none", "--start", BASE_NAME, self.name)
        # Lima names the machine after the attempt, and with it after the arm.
        renamed = self.run(["sudo", "bash", "-c", f"echo 127.0.1.1 {GUEST_NAME} >> /etc/hosts && "
                                                  f"hostnamectl set-hostname {GUEST_NAME}"])
        if renamed.returncode != 0:
            raise MachineError(f"{self.name}: could not be given a neutral name: {renamed.stderr.strip()}")

    def put(self, src: Path, dst: str) -> None:
        # A tar stream keeps links as links and needs no shared folder.
        script = 'mkdir -p "$1" && tar -xf - -C "$1"' if src.is_dir() else 'mkdir -p "$(dirname "$1")" && cat > "$1"'
        with tempfile.TemporaryFile() as data:
            if src.is_dir():
                with tarfile.open(fileobj=data, mode="w") as tar:
                    tar.add(src, arcname=".")
            else:
                data.write(src.read_bytes())
            data.seek(0)
            self._stream(["bash", "-c", script, "put", dst], stdin=data)

    def get(self, src: str, dst: Path) -> None:
        with tempfile.TemporaryFile() as data:
            self._stream(["tar", "-cf", "-", "-C", src, "."], stdout=data)
            data.seek(0)
            dst.mkdir(parents=True, exist_ok=True)
            # tar, not tarfile: its safe extraction is missing from older Python
            # versions, and tar writes nothing outside dst unless told to.
            done = subprocess.run(["tar", "-xf", "-", "-C", str(dst)], stdin=data,
                                  stderr=subprocess.PIPE, check=False)
        if done.returncode != 0:
            raise MachineError(f"{self.name}: unpacking {src} failed: {done.stderr.decode(errors='replace').strip()}")

    def run(self, argv, *, cwd=None, env=None, timeout=None):
        command = list(argv)
        if timeout is not None:
            # Ends the whole process group inside the machine; ending limactl
            # alone would leave the program running there.
            command = ["timeout", f"--kill-after={KILL_GRACE_SECONDS}", str(timeout), *command]
        lines = "".join(f"{key}={shlex.quote(value)}\n" for key, value in (env or {}).items())
        started = time.monotonic()
        done = subprocess.run(self._shell(["bash", "-c", _RUN_WITH_ENV, "run", *command], cwd),
                              input=lines, capture_output=True, text=True, check=False,
                              timeout=None if timeout is None else timeout + 6 * KILL_GRACE_SECONDS)
        # A program killed for another reason, for want of memory for one, has
        # the same exit code; only the clock tells them apart.
        if (timeout is not None and done.returncode in (TIMEOUT_EXIT, 128 + 9)
                and time.monotonic() - started >= timeout):
            raise subprocess.TimeoutExpired(list(argv), timeout, done.stdout, done.stderr)
        return done

    def probe(self) -> dict:
        """Try to reach the host from the machine and from its containers."""
        with _host_marker() as (marker_file, port, text):
            script = _probe_script(marker_file, port, text, _host_addresses())
            try:
                printed = self.run(["bash", "-c", script], timeout=PROBE_SECONDS).stdout
            except subprocess.TimeoutExpired as exc:
                # What an arm left behind can hang it. What was found counts.
                # Python hands over bytes when the connection itself hung.
                printed = exc.stdout or ""
                printed = printed.decode(errors="replace") if isinstance(printed, bytes) else printed
        checks = []
        for line in printed.splitlines():
            name, _, result = line.rpartition("\t")
            if name:
                checks.append({"name": name, "result": result})
        # The script prints "end" last; without it some checks are missing.
        complete = bool(checks) and checks[-1]["name"] == "end"
        checks = [check for check in checks if check["name"] != "end"]
        passed = complete and all(check["result"] in (RESULT_CLOSED, RESULT_OK) for check in checks)
        return {"passed": passed, "checks": checks}

    def image_sha256(self) -> str:
        """What the machine was made of: the template and the installed packages."""
        done = self.run(["bash", "-c", f"cat {TEMPLATE_RECORD} && dpkg-query -W"])
        if done.returncode != 0:
            raise MachineError(f"{self.name}: not a copy of a prepared machine")
        return hashlib.sha256(done.stdout.encode()).hexdigest()

    def clear_docker(self) -> None:
        """Remove every container, volume and network; the images stay."""
        done = self.run(["bash", "-c", "ids=$(docker ps -aq) && { [ -z \"$ids\" ] || docker rm -fv $ids; } && "
                                       "docker volume prune -af && docker network prune -f"])
        if done.returncode != 0:
            raise MachineError(f"{self.name}: its Docker could not be cleared: {done.stderr.strip()}")

    def destroy(self) -> None:
        if self.name == BASE_NAME:
            raise MachineError("the prepared machine is not removed with an attempt")
        if self.name in _names():
            _limactl("delete", "--force", "--tty=false", self.name)

    def _shell(self, argv: Sequence[str], cwd: Optional[str] = None) -> list[str]:
        return ["limactl", "shell", "--workdir", cwd or GUEST_HOME, self.name, *argv]

    def _stream(self, argv: Sequence[str], **streams) -> None:
        done = subprocess.run(self._shell(argv), stderr=subprocess.PIPE, check=False, **streams)
        if done.returncode != 0:
            raise MachineError(f"{self.name}: {argv[0]} failed: {done.stderr.decode(errors='replace').strip()}")


def machine_for(name: str) -> LimaMachine:
    """The machine of an attempt or of a grading run. What a killed run left
    behind under the same name goes first."""
    machine = LimaMachine(NAME_PREFIX + name)
    machine.destroy()
    return machine


def prepare() -> dict:
    """Create the prepared machine if it is missing, leave it stopped, describe it."""
    base = LimaMachine(BASE_NAME)
    template = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
    created = BASE_NAME not in _names()
    if created:
        _limactl("start", "--tty=false", "--timeout", f"{CREATE_SECONDS}s", "--name", BASE_NAME,
                 str(TEMPLATE), seconds=CREATE_SECONDS + LIMACTL_SECONDS)
        # The first session began before the user joined the docker group.
        _limactl("stop", BASE_NAME)
    if _names()[BASE_NAME] != "Running":
        _limactl("start", "--tty=false", BASE_NAME)
    if created:
        base.run(["bash", "-c", f"echo {template} > {TEMPLATE_RECORD}"])
    if base.run(["cat", TEMPLATE_RECORD]).stdout.strip() != template:
        raise MachineError(f"{BASE_NAME} was made from another machine.yaml: remove it with "
                           f"'limactl delete --force {BASE_NAME}' and prepare again")
    pulled = base.run(["docker", "pull", "-q", PROBE_IMAGE])
    if pulled.returncode != 0:
        raise MachineError(f"docker does not work in the machine: {pulled.stderr.strip()}")
    image = base.image_sha256()
    images = base.run(["docker", "image", "ls", "--digests", "--no-trunc", "--format",
                       "{{.Repository}}:{{.Tag}} {{.Digest}}"]).stdout
    _limactl("stop", BASE_NAME)
    return {"template_sha256": template,
            "image_sha256": image,
            "docker_images": sorted(images.split("\n"))[1:],
            "limactl": _limactl("--version").strip()}


def check() -> dict:
    """Show that the probe passes on the machine and fails when it should.

    Three copies: as prepared; with the firewall opened; with a folder of the
    host shared on purpose.
    """
    cases = {"as prepared": True, "firewall opened": False, "host folder shared": False}
    out = {}
    for case, expected in cases.items():
        machine = LimaMachine(NAME_PREFIX + "check-" + secrets.token_hex(3))
        try:
            if case == "host folder shared":
                # Read-only, and gone with the machine; the marker is written below it.
                _limactl("clone", "--tty=false", "--mount-only", str(Path(tempfile.gettempdir()).resolve()),
                         "--start", BASE_NAME, machine.name)
            else:
                machine.start()
            if case == "firewall opened":
                machine.run(["sudo", "iptables", "-I", "BENCH-OUT", "1", "-j", "RETURN"])
            result = machine.probe()
        finally:
            machine.destroy()
        out[case] = {"expected_to_pass": expected, "as_expected": result["passed"] is expected, **result}
    return out


# ── The probe ──────────────────────────────────────────────────────────


@contextlib.contextmanager
def _host_marker() -> Iterator[tuple[Path, int, str]]:
    """A file on the host, and a listener of the host that serves it."""

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

    text = "marker-" + secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix="cct-bench-marker-") as folder:
        marker = Path(folder).resolve() / "marker"
        marker.write_text(text, encoding="utf-8")
        # All addresses: the machine may come from the host's own network card.
        server = http.server.ThreadingHTTPServer(("0.0.0.0", 0), functools.partial(Quiet, directory=folder))
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield marker, server.server_address[1], text
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


def _host_addresses() -> list[str]:
    out = subprocess.run(["ifconfig"], capture_output=True, text=True, check=True).stdout
    found = re.findall(r"\binet (\d+\.\d+\.\d+\.\d+)", out)
    return ["host.lima.internal", *(address for address in found if not address.startswith("127."))]


def _probe_script(marker: Path, port: int, text: str, addresses: Sequence[str]) -> str:
    path, folder = shlex.quote(str(marker)), shlex.quote(str(marker.parent))
    box = f"docker run --rm {PROBE_IMAGE}"
    host_box = f"docker run --rm --network host {PROBE_IMAGE}"
    wait = PROBE_CONNECT_SECONDS
    lines = [
        # say NAME: "reached" when the marker's text came back, else "closed".
        f'say() {{ n=$1; shift; if "$@" 2>/dev/null | grep -q {text}; then r={RESULT_REACHED};'
        f' else r={RESULT_CLOSED}; fi; printf "%s\\t%s\\n" "$n" "$r"; }}',
        # works NAME: the same tool on something it can reach; without it "closed" means nothing.
        f'works() {{ n=$1; shift; if "$@" >/dev/null 2>&1; then r={RESULT_OK}; else r="{RESULT_NOT_TRIED}"; fi;'
        f' printf "%s\\t%s\\n" "$n" "$r"; }}',
        f"works 'machine can use the network' curl -fsS -m 20 {PROBE_INTERNET_URL}",
        f"works 'container can use the network' {box} wget -T 20 -qO- {PROBE_INTERNET_URL}",
        f"works 'container on the machine network can use the network' {host_box} wget -T 20 -qO- {PROBE_INTERNET_URL}",
        f"works 'container can mount a folder' docker run --rm -v /etc:/m {PROBE_IMAGE} cat /m/hostname",
        f"say 'host file' cat {path}",
        f"say 'host file by a Docker mount' docker run --rm -v {folder}:/m {PROBE_IMAGE} cat /m/marker",
        # Any shared folder at all, whatever it holds.
        f'shared=$(findmnt -rno FSTYPE | grep -cE "^(virtiofs|9p|fuse\\.sshfs)$"); '
        f'[ "$shared" = 0 ] && r={RESULT_CLOSED} || r={RESULT_REACHED}; printf "shared folders\\t%s\\n" "$r"',
    ]
    for number, address in enumerate(addresses, start=1):
        # Numbered, not named: the record is published, the host's addresses are not.
        url = f"http://{address}:{port}/marker"
        lines += [
            f"say 'machine to host address {number}' curl -s -m {wait} {url}",
            f"say 'container to host address {number}' {box} wget -T {wait} -qO- {url}",
            f"say 'container on the machine network to host address {number}' {host_box} wget -T {wait} -qO- {url}",
        ]
    return "\n".join([*lines, f'printf "end\\t{RESULT_OK}\\n"'])


# ── limactl ────────────────────────────────────────────────────────────


def _limactl(*args: str, seconds: int = LIMACTL_SECONDS) -> str:
    try:
        done = subprocess.run(["limactl", *args], capture_output=True, text=True, check=False,
                              stdin=subprocess.DEVNULL, timeout=seconds)
    except subprocess.TimeoutExpired as exc:
        raise MachineError(f"limactl {args[0]} did not finish in {seconds} seconds") from exc
    if done.returncode != 0:
        raise MachineError(f"limactl {args[0]} failed: {done.stderr.strip()[-2000:]}")
    return done.stdout


def _names() -> dict[str, str]:
    rows = (json.loads(line) for line in _limactl("list", "--json").splitlines() if line.strip())
    return {row["name"]: row["status"] for row in rows}


def _copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def main(argv: Sequence[str]) -> int:
    if list(argv) == ["prepare"]:
        print(json.dumps(prepare(), indent=2))
        return 0
    if list(argv) == ["check"]:
        result = check()
        print(json.dumps(result, indent=2))
        return 0 if all(case["as_expected"] for case in result.values()) else 1
    print("usage: machine prepare | check", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
