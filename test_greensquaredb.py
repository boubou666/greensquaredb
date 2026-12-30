import subprocess
import tempfile
import unittest
from datetime import date
from pathlib import Path

from greensquaredb import DBError, GitStore, GreenSquareDB, capacity, decode, encode, weeks


def git(*args):
    subprocess.run(["git", *map(str, args)], check=True, capture_output=True)


class GreenSquareTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        git("init", "--bare", self.root / "origin")
        self.db = self.clone("a")

    def clone(self, name):
        git("clone", self.root / "origin", self.root / name)
        return GreenSquareDB(GitStore(str(self.root / name)))

    def test_crud(self):
        self.db.insert(1987, "name", "Zoë 🟩")
        self.db.insert(1987, "job", "none")
        self.assertEqual(self.db.select(1987), {"name": "Zoë 🟩", "job": "none"})
        self.db.update(1987, "job", "overtime")
        self.db.delete(1987, "name")
        self.assertEqual(self.db.select(1987), {"job": "overtime"})
        self.db.delete(1987, "job")
        self.assertEqual(self.db.select(1987), {})

    def test_tables_are_separate(self):
        self.db.insert(1970, "a", "1")
        self.db.insert(1971, "a", "2")
        self.assertEqual(self.db.select(1970), {"a": "1"})
        self.assertEqual(self.db.select(1971), {"a": "2"})

    def test_key_errors(self):
        self.db.insert(1987, "a", "1")
        with self.assertRaises(DBError):
            self.db.insert(1987, "a", "2")
        with self.assertRaises(DBError):
            self.db.update(1987, "b", "2")
        with self.assertRaises(DBError):
            self.db.delete(1987, "b")

    def test_history_only_grows(self):
        self.db.insert(1987, "a", "1")
        before = sum(self.db.store.counts().values())
        self.db.delete(1987, "a")
        self.assertGreater(sum(self.db.store.counts().values()), before)

    def test_real_work_is_detected(self):
        self.db.insert(1987, "a", "1")
        self.db.store.commit({weeks(1987)[0]: 1})
        with self.assertRaisesRegex(DBError, "actual work"):
            self.db.select(1987)

    def test_every_year_round_trips_when_full(self):
        for year in range(1970, date.today().year):
            rows = {"k": "x" * (capacity(year) - 8)}
            self.assertEqual(decode(year, encode(year, rows)), rows)
            with self.assertRaises(DBError):
                encode(year, {"k": rows["k"] + "x"})

    def test_push_clone_pull_and_lost_race(self):
        self.db.insert(1987, "a", "1")
        self.db.store.push()
        other = self.clone("b")
        self.assertEqual(other.select(1987), {"a": "1"})
        other.update(1987, "a", "2")
        other.store.push()
        self.db.store.pull()
        self.assertEqual(self.db.select(1987), {"a": "2"})
        self.db.insert(1987, "b", "1")
        other.insert(1987, "c", "1")
        self.db.store.push()
        with self.assertRaises(DBError):
            other.store.push()


if __name__ == "__main__":
    unittest.main()
