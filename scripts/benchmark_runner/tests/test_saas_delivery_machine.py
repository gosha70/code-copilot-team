# The attempt's machine (saas-delivery-benchmark FR-8), without a virtual
# machine: a stand-in ``limactl`` runs the guest's commands on this computer,
# and stand-ins for docker, curl and findmnt decide what a probe can reach.

from __future__ import annotations

import contextlib
import io
import os
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _path in (_REPO_ROOT, _REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmarks.adapters.saas_delivery import machine as m  # noqa: E402

LIMACTL = r"""#!/bin/bash
echo "$*" >> "$FAKE_LOG"
case "$1" in
  shell) cd "$3" 2>/dev/null || cd "$FAKE_ROOT"; shift 4; exec "$@" ;;
  list) echo '{"name":"cct-bench-base","status":"Stopped"}'
        echo '{"name":"cct-bench-one","status":"Running"}'
        echo '{"name":"other-machine","status":"Running"}' ;;
esac
"""
# Stands in for GNU timeout, which macOS lacks: what matters is its exit code.
TIMEOUT = '#!/bin/bash\n[ "$2" = 0.1 ] && sleep 0.2 && exit 124\nshift 2; exec "$@"\n'
WORKS = "#!/bin/bash\nexit 0\n"
FAILS = "#!/bin/bash\nexit 1\n"
# Asked for the host's listener, answers with what the listener would.
REACHES = '#!/bin/bash\nfor a; do case "$a" in */marker) cat "$FAKE_MARKER" ;; esac; done; exit 0\n'
NO_MOUNTS = "#!/bin/bash\necho ext4\n"
SHARED = "#!/bin/bash\necho ext4; echo virtiofs\n"


class MachineTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "log"
        self.log.touch()
        for name, text in (("limactl", LIMACTL), ("timeout", TIMEOUT), ("docker", WORKS),
                           ("curl", WORKS), ("findmnt", NO_MOUNTS)):
            self.tool(name, text)
        env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(self.log),
               "FAKE_ROOT": str(self.root), "FAKE_MARKER": str(self.root / "seen")}
        for patch in (mock.patch.dict(os.environ, env),
                      mock.patch.object(m, "_host_addresses", lambda: ["host.lima.internal"])):
            patch.start()
            self.addCleanup(patch.stop)
        self.machine = m.LimaMachine("cct-bench-one")

    def tool(self, name: str, text: str) -> None:
        path = self.bin / name
        path.write_text(text, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)

    def probe(self, hide_file: bool = True) -> dict:
        """The stand-in shares this computer's files, so the direct read is hidden unless asked for."""
        real = m._probe_script

        def script(marker, port, text, addresses):
            (self.root / "seen").write_text(text, encoding="utf-8")
            return real(self.root / "absent" / "marker" if hide_file else marker, port, text, addresses)

        with mock.patch.object(m, "_probe_script", script):
            return self.machine.probe()

    def results(self, probe: dict) -> dict:
        return {check["name"]: check["result"] for check in probe["checks"]}

    def test_only_benchmark_machines_can_be_named(self) -> None:
        for name in ("other-machine", "cct-bench-", "cct-bench-a b", "--all"):
            with self.subTest(name), self.assertRaises(m.MachineError):
                m.LimaMachine(name)

    def test_the_prepared_machine_is_neither_used_nor_removed(self) -> None:
        base = m.LimaMachine(m.BASE_NAME)
        for act in (base.start, base.destroy):
            with self.assertRaises(m.MachineError):
                act()
        self.assertEqual(self.log.read_text(), "")

    def test_an_attempt_gets_a_copy_without_mounts(self) -> None:
        self.tool("sudo", WORKS)
        self.machine.start()
        clone, renamed = self.log.read_text().splitlines()
        self.assertEqual(clone, "clone --tty=false --mount-none --start cct-bench-base cct-bench-one")
        self.assertIn("set-hostname workstation", renamed)  # not the attempt's name, which has the arm

    def test_an_attempts_machine_replaces_what_a_killed_run_left(self) -> None:
        self.assertEqual(m.machine_for("one").name, "cct-bench-one")
        self.assertIn("delete --force --tty=false cct-bench-one", self.log.read_text())
        with self.assertRaises(m.MachineError):
            m.machine_for("base")

    def test_a_program_killed_before_its_time_is_not_a_timeout(self) -> None:
        for code in (137, 124):  # as after a kill for want of memory
            with self.subTest(code):
                done = self.machine.run(["bash", "-c", f"exit {code}"], timeout=60)
                self.assertEqual(done.returncode, code)

    def test_only_what_an_arm_left_in_docker_is_cleared(self) -> None:
        self.tool("docker", '#!/bin/bash\necho "docker $*" >> "$FAKE_LOG"\n[ "$1" != ps ] || echo c1 c2\n')
        self.machine.clear_docker()
        self.assertEqual([line for line in self.log.read_text().splitlines() if line.startswith("docker")],
                         ["docker ps -aq", "docker rm -fv c1 c2", "docker volume prune -af", "docker network prune -f"])
        self.tool("docker", FAILS)
        with self.assertRaises(m.MachineError):
            self.machine.clear_docker()

    def test_the_image_is_known_by_its_template_and_packages(self) -> None:
        with mock.patch.object(m, "TEMPLATE_RECORD", str(self.root / "template")):
            with self.assertRaises(m.MachineError):
                self.machine.image_sha256()
            (self.root / "template").write_text("t1\n", encoding="utf-8")
            seen = set()
            for packages in ("git 1", "git 1", "git 2"):
                self.tool("dpkg-query", f"#!/bin/bash\necho {packages}\n")
                seen.add(self.machine.image_sha256())
        self.assertEqual(len(seen), 2)

    def test_destroy_removes_only_its_own_machine_and_only_if_it_exists(self) -> None:
        self.machine.destroy()
        m.LimaMachine("cct-bench-gone").destroy()
        deletes = [line for line in self.log.read_text().splitlines() if line.startswith("delete")]
        self.assertEqual(deletes, ["delete --force --tty=false cct-bench-one"])

    def test_folders_and_files_go_in_and_come_back(self) -> None:
        source = self.root / "source"
        (source / "sub").mkdir(parents=True)
        (source / "sub" / "a b.txt").write_text("text", encoding="utf-8")
        (source / "link").symlink_to("sub/a b.txt")
        self.machine.put(source, str(self.root / "guest"))
        self.machine.put(source / "sub" / "a b.txt", str(self.root / "guest/new/one.txt"))
        self.machine.get(str(self.root / "guest"), self.root / "back")
        self.assertEqual((self.root / "back/sub/a b.txt").read_text(), "text")
        self.assertEqual(os.readlink(self.root / "back/link"), "sub/a b.txt")
        self.assertEqual((self.root / "back/new/one.txt").read_text(), "text")
        with self.assertRaises(m.MachineError):
            self.machine.get(str(self.root / "missing"), self.root / "nothing")

    def test_a_hostile_archive_writes_nothing_outside(self) -> None:
        """A machine's tree is the agent's work: a link in it must not lead a later file out."""
        outside = self.root / "outside"
        outside.mkdir()
        hostile = self.root / "hostile.tar"
        with tarfile.open(hostile, "w") as tar:
            link = tarfile.TarInfo("out")
            link.type, link.linkname = tarfile.SYMTYPE, str(outside)
            tar.addfile(link)
            for name in ("out/through-link", "../climbed"):
                item = tarfile.TarInfo(name)
                item.size = 4
                tar.addfile(item, io.BytesIO(b"text"))

        def answer(argv, stdout=None, **_):
            stdout.write(hostile.read_bytes())

        with mock.patch.object(self.machine, "_stream", answer), contextlib.suppress(m.MachineError):
            self.machine.get("/work", self.root / "into" / "tree")
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.root / "into" / "climbed").exists())

    def test_a_variable_arrives_and_is_in_no_argument_list(self) -> None:
        secret = "s3 'cret\" $HOME"
        done = self.machine.run(["bash", "-c", 'printf %s "$KEY"'], env={"KEY": secret})
        self.assertEqual(done.stdout, secret)
        self.assertNotIn("cret", self.log.read_text())

    def test_the_exit_code_and_a_timeout_are_reported(self) -> None:
        self.assertEqual(self.machine.run(["bash", "-c", "exit 7"], timeout=5).returncode, 7)
        with self.assertRaises(subprocess.TimeoutExpired):
            self.machine.run(["true"], timeout=0.1)

    def test_a_probe_that_hangs_keeps_what_it_found(self) -> None:
        printed = f"host file\t{m.RESULT_REACHED}\n"
        found = [{"name": "host file", "result": m.RESULT_REACHED}]
        for output, checks in ((printed, found), (printed.encode(), found), (None, [])):
            hung = subprocess.TimeoutExpired("probe", 1, output)
            with self.subTest(output), mock.patch.object(self.machine, "run", side_effect=hung):
                self.assertEqual(self.machine.probe(), {"passed": False, "checks": checks})

    def test_a_closed_machine_passes(self) -> None:
        probe = self.probe()
        self.assertTrue(probe["passed"], probe)
        self.assertEqual(self.results(probe)["machine to host address 1"], m.RESULT_CLOSED)

    def test_each_way_to_the_host_fails_the_probe(self) -> None:
        for tool, text, name in (("curl", REACHES, "machine to host address 1"),
                                 ("docker", REACHES, "container to host address 1"),
                                 ("docker", REACHES, "host file by a Docker mount"),
                                 ("findmnt", SHARED, "shared folders")):
            with self.subTest(name):
                self.tool("curl", WORKS), self.tool("docker", WORKS), self.tool("findmnt", NO_MOUNTS)
                self.tool(tool, text)
                probe = self.probe()
                self.assertFalse(probe["passed"])
                self.assertEqual(self.results(probe)[name], m.RESULT_REACHED)

    def test_a_readable_host_file_fails_the_probe(self) -> None:
        probe = self.probe(hide_file=False)
        self.assertFalse(probe["passed"])
        self.assertEqual(self.results(probe)["host file"], m.RESULT_REACHED)

    def test_a_check_that_could_not_be_tried_is_not_a_pass(self) -> None:
        self.tool("docker", FAILS)
        probe = self.probe()
        self.assertFalse(probe["passed"])
        self.assertEqual(self.results(probe)["container can use the network"], m.RESULT_NOT_TRIED)
        self.assertEqual(self.results(probe)["container to host address 1"], m.RESULT_CLOSED)

    def test_a_probe_cut_short_is_not_a_pass(self) -> None:
        for script in ("", f"printf 'host file\\t{m.RESULT_CLOSED}\\n'"):
            with self.subTest(script), mock.patch.object(m, "_probe_script", lambda *a, s=script: s):
                self.assertFalse(self.machine.probe()["passed"])

    def test_the_local_stand_in_never_counts_as_isolated(self) -> None:
        local = m.LocalMachine(self.root / "local")
        self.assertFalse(local.isolated)
        self.assertFalse(local.probe()["passed"])

    def test_the_template_shares_and_publishes_nothing(self) -> None:
        text = m.TEMPLATE.read_text(encoding="utf-8")
        for line in ("mounts: []", "  ignore: true", "  forwardAgent: false", "propagateProxyEnv: false"):
            self.assertIn(line + "\n", text)


if __name__ == "__main__":
    unittest.main()
