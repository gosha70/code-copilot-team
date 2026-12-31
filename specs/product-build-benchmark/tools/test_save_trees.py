import os, pathlib, signal, subprocess, tempfile, time, unittest

SCRIPT = str(pathlib.Path(__file__).with_name("save-trees.sh"))


def git(store, *args):
    return subprocess.run(["git", "--git-dir", str(store / "states.git"), *args], capture_output=True, text=True).stdout


class SaveTrees(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.work, self.store = self.tmp / "work", self.tmp / "store"
        self.work.mkdir(); self.store.mkdir()

    def run_for(self, seconds, change=None):
        p = subprocess.Popen(["bash", SCRIPT, str(self.work), str(self.store), "0.3"])
        time.sleep(seconds / 2)
        if change:
            change()
        time.sleep(seconds / 2)
        p.send_signal(signal.SIGTERM)
        return p.wait(timeout=10)

    def test_states_follow_the_tree_and_the_tree_is_untouched(self):
        (self.work / "README.md").write_text("one")
        code = self.run_for(1.6, lambda: (self.work / "README.md").write_text("two"))
        self.assertEqual(code, 0)
        self.assertEqual(git(self.store, "show", "HEAD:README.md"), "two")
        self.assertGreaterEqual(len(git(self.store, "log", "--format=%s").split("\n")), 3)
        self.assertEqual(sorted(os.listdir(self.work)), ["README.md"])

    def test_only_the_source_is_kept(self):
        for name, text in [("app.py", "x"), (".env", "SECRET=1"), (".env.local", "S=2"), (".env.example", "SECRET="),
                           ("data.db", "d"), ("run.log", "l"), ("ignored.txt", "i"), (".gitignore", "ignored.txt\n"),
                           ("node_modules/a/index.js", "n"), ("backend/.env", "S=3"), ("backend/app.sqlite3", "d"),
                           (".env.preview", "S=4"), ("app.db-wal", "w"), ("app.db-shm", "w"), ("x.sqlite-journal", "j"),
                           ("backend/.env.sample", "S="), ("run.pid", "1"), ("node_modules/b/.env.example", "n")]:
            (self.work / name).parent.mkdir(parents=True, exist_ok=True)
            (self.work / name).write_text(text)
        self.assertEqual(self.run_for(1.0), 0)
        kept = sorted(git(self.store, "ls-tree", "-r", "--name-only", "HEAD").split())
        self.assertEqual(kept, [".env.example", ".gitignore", "app.py", "backend/.env.sample"])

    def test_an_interval_that_could_not_be_saved_is_marked_and_not_stale(self):
        (self.work / "README.md").write_text("old")

        def breakit():
            (self.work / "README.md").write_text("new")
            objects = self.store / "states.git" / "objects"
            objects.rename(self.store / "objects-away")  # the store cannot take a new state
            self.addCleanup(lambda: None)

        code = self.run_for(1.6, breakit)
        self.assertEqual(code, 1)
        self.assertTrue((self.store / "failed.log").read_text().strip())
        (self.store / "objects-away").rename(self.store / "states.git" / "objects")
        self.assertEqual(git(self.store, "show", "HEAD:README.md"), "old")  # and no later state claims to be new

    def test_nothing_is_written_when_a_path_cannot_be_resolved(self):
        fake = self.tmp / "bin"; fake.mkdir()
        (fake / "python3").write_text("#!/bin/sh\nexit 1\n"); (fake / "python3").chmod(0o755)
        env = dict(os.environ, PATH=str(fake) + os.pathsep + os.environ["PATH"])
        r = subprocess.run(["bash", SCRIPT, str(self.work), str(self.work / "inside"), "1"], capture_output=True, env=env, timeout=10)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(os.listdir(self.work), [])
        r = subprocess.run(["bash", SCRIPT, str(self.tmp / "missing"), str(self.store), "1"], capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(os.listdir(self.store), [])

    def test_the_store_may_not_be_inside_the_tree(self):
        r = subprocess.run(["bash", SCRIPT, str(self.work), str(self.work / "s"), "1"], capture_output=True)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(os.listdir(self.work), [])
        link = self.tmp / "link"; link.symlink_to(self.work)
        r = subprocess.run(["bash", SCRIPT, str(self.work), str(link / "s"), "1"], capture_output=True, timeout=10)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
