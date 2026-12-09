import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SCRIPT = HERE / "slad.py"


class SladTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "store"
        self.env = {**os.environ, "SLAD_HOME": str(self.home)}

    def tearDown(self):
        self.tmp.cleanup()

    def slad(self, *args, stdin=None, check=True):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            input=stdin,
            env=self.env,
            check=check,
        )

    def test_add_then_today(self):
        out = self.slad("add", "wrote", "the", "first", "line").stdout
        self.assertIn("wrote the first line", out)
        today = self.slad("log", "-n", "5").stdout
        self.assertIn("wrote the first line", today)

    def test_store_is_one_file_per_month(self):
        self.slad("add", "one")
        self.slad("add", "two")
        files = sorted(p.name for p in self.home.glob("*.txt"))
        self.assertEqual(len(files), 1)
        self.assertRegex(files[0], r"^\d{4}-\d{2}\.txt$")
        self.assertEqual(len(self.home.joinpath(files[0]).read_text().splitlines()), 2)

    def test_stdin_when_no_args(self):
        self.slad("add", stdin="piped in\n")
        self.assertIn("piped in", self.slad("log").stdout)

    def test_empty_add_fails(self):
        res = self.slad("add", check=False)
        self.assertEqual(res.returncode, 2)

    def test_search_is_case_insensitive(self):
        self.slad("add", "Learned about Rust borrow checker")
        self.assertIn("Rust", self.slad("search", "rust").stdout)
        self.assertEqual(self.slad("search", "cobol", check=False).returncode, 1)

    def test_log_n_returns_the_last_entries(self):
        for i in range(5):
            self.slad("add", f"entry {i}")
        out = self.slad("log", "-n", "2").stdout
        self.assertIn("entry 3", out)
        self.assertIn("entry 4", out)
        self.assertNotIn("entry 2", out)

    def test_since_days_filters_old_lines(self):
        self.home.mkdir(parents=True)
        self.home.joinpath("2026-01.txt").write_text("2026-01-05T10:00:00+03:00  ancient\n")
        self.slad("add", "current")
        out = self.slad("log", "--since", "7d").stdout
        self.assertIn("current", out)
        self.assertNotIn("ancient", out)

    def test_hand_edited_lines_are_kept_not_dropped(self):
        self.home.mkdir(parents=True)
        self.home.joinpath("2026-05.txt").write_text("just a line with no timestamp\n")
        out = self.slad("log").stdout
        self.assertIn("just a line with no timestamp", out)

    def test_stats_and_where(self):
        self.assertIn("empty store", self.slad("stats").stdout)
        self.slad("add", "one")
        stats = self.slad("stats").stdout
        self.assertIn("entries    1", stats)
        self.assertIn("days       1", stats)
        self.assertIn(str(self.home), self.slad("where").stdout)

    def test_each_entry_is_one_line_even_with_newlines(self):
        self.slad("add", stdin="first part\n\nsecond part\n")
        body = next(self.home.glob("*.txt")).read_text().splitlines()
        self.assertEqual(len(body), 1)
        self.assertIn("first part second part", body[0])


if __name__ == "__main__":
    unittest.main()
