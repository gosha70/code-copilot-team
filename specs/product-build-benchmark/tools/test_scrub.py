"""Tests of scrub.py:  python3 -m unittest specs/product-build-benchmark/tools/test_scrub.py"""
import importlib.util
import pathlib
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("scrub", pathlib.Path(__file__).with_name("scrub.py"))
scrub = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(scrub)


class Scrub(unittest.TestCase):
    def test_it_leaves_out_what_shows_how_the_product_was_made(self):
        with tempfile.TemporaryDirectory() as root:
            source, copy = pathlib.Path(root, "handed"), pathlib.Path(root, "copy")
            for path, text in {
                "README.md": "# Booking\nStart it with `make up`.\n",
                "DEPLOY.md": "Use HTTPS.\n",
                "app/booking.py": "# Phase 3, task T12: the 24 hours\nLIMIT = 24\n",
                "app/tests/test_booking.py": "def test_limit(): pass\n",
                "docs/api.md": "The API.\n",
                "CLAUDE.md": "rules\n",
                "plan.md": "the plan\n",
                "specs/booking/plan.md": "the plan\n",
                ".claude/settings.json": "{}\n",
                ".git/HEAD": "ref\n",
                "app/spectrum.py": "x = 1\n",
                "spec/spec_helper.rb": "x = 1\n",
                "TODO": "later\n",
                "notes-review.txt": "n\n",
                "node_modules/x/index.js": "x\n",
            }.items():
                target = source / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text)
            removed, mentions = scrub.scrub(str(source), str(copy))
            self.assertEqual(removed, [".claude/", ".git/", "CLAUDE.md", "TODO", "notes-review.txt", "plan.md", "specs/"])
            kept = sorted(str(p.relative_to(copy)) for p in copy.rglob("*") if p.is_file())
            self.assertEqual(kept, ["DEPLOY.md", "README.md", "app/booking.py", "app/spectrum.py",
                                    "app/tests/test_booking.py", "docs/api.md", "spec/spec_helper.rb"])
            self.assertEqual(mentions, ["app/booking.py:1: # Phase 3, task T12: the 24 hours"])
            self.assertEqual((copy / "app/booking.py").read_text(), (source / "app/booking.py").read_text())

    def test_it_refuses_a_copy_directory_that_is_in_use(self):
        with tempfile.TemporaryDirectory() as root:
            pathlib.Path(root, "x").write_text("x")
            self.assertEqual(scrub.main([root, root]), 2)


if __name__ == "__main__":
    unittest.main()
