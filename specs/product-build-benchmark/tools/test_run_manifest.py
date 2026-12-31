import importlib.util, json, pathlib, tempfile, unittest

SPEC = importlib.util.spec_from_file_location("run_manifest", pathlib.Path(__file__).with_name("run_manifest.py"))
run_manifest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(run_manifest)


class RunManifest(unittest.TestCase):
    def test_every_frozen_file_and_tool_is_hashed(self):
        files = run_manifest.frozen_files()
        for name in ("request.md", "stand-in.md", "arms.md", "tools/effort_ledger.py", "tools/save-trees.sh", "tools/ask-customer"):
            self.assertIn(name, files)
        self.assertFalse([n for n in files if "test_" in n])

    def test_same_ignores_the_time_and_names_what_differs(self):
        a = {"made_at": "1", "builder": {"model": "m", "effort": "high"}, "frozen": {"request.md": "x"}, "cct_commit": "c"}
        b = json.loads(json.dumps(a)); b["made_at"] = "2"
        self.assertEqual(run_manifest.differences(a, b), [])
        b["builder"]["effort"] = "low"; b["frozen"]["request.md"] = "y"; b["reviewer_model"] = "r"
        self.assertEqual(run_manifest.differences(a, b), ["builder.effort", "frozen.request.md", "reviewer_model"])

    def test_same_as_a_command(self):
        tmp = pathlib.Path(tempfile.mkdtemp())
        (tmp / "a").write_text('{"x": 1, "made_at": "1"}'); (tmp / "b").write_text('{"x": 1, "made_at": "2"}'); (tmp / "c").write_text('{"x": 2}')
        self.assertEqual(run_manifest.main(["same", str(tmp / "a"), str(tmp / "b")]), 0)
        self.assertEqual(run_manifest.main(["same", str(tmp / "a"), str(tmp / "c")]), 1)


if __name__ == "__main__":
    unittest.main()
