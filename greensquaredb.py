#!/usr/bin/env python3
"""GreenSquareDB: a key/value store made of how often an imaginary developer committed."""
import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import date, timedelta

EPOCH = date(1970, 1, 1)
# Greg does not exist, so by default his overtime appears on nobody's profile.
DEFAULT_NAME = "Greg Square"
DEFAULT_EMAIL = "greg@greensquare.invalid"
EXCUSES = ["wip", "fix typo", "actually fix typo", "revert fix typo", "it works on my machine",
           "please work", "final version", "final version 2", "refactor nothing"]


class DBError(Exception):
    pass


# ---------- encoding: bytes <-> commits per day ----------

def weeks(year):
    """The Sundays that start each full Sunday-Saturday week inside the year."""
    if not EPOCH.year <= year < date.today().year:
        raise DBError(f"table must be a past year from 1970 to {date.today().year - 1}")
    day = date(year, 1, 1)
    day += timedelta(days=(6 - day.weekday()) % 7)
    result = []
    while (day + timedelta(days=6)).year == year:
        result.append(day)
        day += timedelta(days=7)
    return result


def capacity(year):
    return len(weeks(year)) * 3 - 1  # one byte stores the length


def encode(year, rows):
    """Return the wanted value (0-15) of every day in the table."""
    body = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode() if rows else b""
    if len(body) > capacity(year):
        raise DBError(f"table {year} is full: needs {len(body)} bytes, has {capacity(year)}. "
                      "Greg needs another year of employment.")
    blob = (bytes([len(body)]) + body).ljust(capacity(year) + 1, b"\0")
    days = {}
    for i, sunday in enumerate(weeks(year)):
        digits = [int(c, 16) for c in blob[i * 3:i * 3 + 3].hex()]
        for offset, value in enumerate([sum(digits) % 16] + digits):
            days[sunday + timedelta(days=offset)] = value
    return days


def decode(year, counts):
    blob = bytearray()
    for sunday in weeks(year):
        checksum, *digits = [counts.get(sunday + timedelta(days=d), 0) % 16 for d in range(7)]
        if sum(digits) % 16 != checksum:
            raise DBError(f"checksum failed for the week of {sunday}: someone did actual work")
        blob += bytes.fromhex("".join(f"{d:x}" for d in digits))
    body = bytes(blob[1:1 + blob[0]])
    try:
        return json.loads(body) if body else {}
    except ValueError as exc:
        raise DBError(f"table {year} does not contain valid data") from exc


# ---------- storage: a git branch of empty commits ----------

class GitStore:
    def __init__(self, repo=".", branch="data", name=DEFAULT_NAME, email=DEFAULT_EMAIL):
        self.repo, self.branch, self.name, self.email = repo, branch, name, email
        self.ref = f"refs/heads/{branch}"
        self.git("rev-parse", "--git-dir")

    def git(self, *args, stdin=None, check=True):
        result = subprocess.run(["git", "-c", "core.longpaths=true", "-C", self.repo, *args], input=stdin, capture_output=True)
        if check and result.returncode:
            raise DBError(result.stderr.decode(errors="replace").strip())
        return result.stdout.decode(errors="replace").strip()

    def head(self):
        """The branch tip, falling back to origin's copy right after a clone."""
        for ref in (self.ref, f"refs/remotes/origin/{self.branch}"):
            sha = self.git("rev-parse", "--verify", "--quiet", ref, check=False)
            if sha:
                return sha
        return None

    def counts(self, year=None):
        head = self.head()
        if not head:
            return Counter()
        stamps = self.git("log", "--format=%at", head).split()
        return Counter(EPOCH + timedelta(days=int(s) // 86400) for s in stamps)

    def commit(self, days):
        """Add {day: number of commits} as one atomic ref update."""
        parent, stream, n = self.head(), [], 0
        for day, amount in sorted(days.items()):
            noon = (day - EPOCH).days * 86400 + 43200
            for _ in range(amount):
                message = EXCUSES[n % len(EXCUSES)]
                stream.append(f"commit {self.ref}\n"
                              f"author {self.name} <{self.email}> {noon + n % 3600} +0000\n"
                              f"committer {self.name} <{self.email}> {noon + n % 3600} +0000\n"
                              f"data {len(message)}\n{message}\n")
                if n == 0 and parent:
                    stream.append(f"from {parent}\n")
                stream.append("\n")
                n += 1
        if n:
            self.git("fast-import", "--quiet", "--date-format=raw", stdin="".join(stream).encode())
        return n

    def push(self):
        self.git("push", "origin", f"{self.ref}:{self.ref}")  # never forced: a lost race is rejected

    def pull(self):
        self.git("fetch", "origin", f"{self.ref}:{self.ref}")


class GraphStore:
    """Read-only: reads the green squares on a GitHub profile, using the gh CLI."""
    QUERY = ("query($login:String!,$from:DateTime!,$to:DateTime!){user(login:$login){"
             "contributionsCollection(from:$from,to:$to){contributionCalendar{weeks{"
             "contributionDays{date contributionCount}}}}}}")

    def __init__(self, login):
        self.login = login

    def counts(self, year):
        result = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={self.QUERY}", "-f", f"login={self.login}",
             "-f", f"from={year}-01-01T00:00:00Z", "-f", f"to={year}-12-31T23:59:59Z"],
            capture_output=True)
        if result.returncode:
            raise DBError(result.stderr.decode(errors="replace").strip())
        user = json.loads(result.stdout)["data"]["user"]
        calendar = user["contributionsCollection"]["contributionCalendar"]
        return Counter({date.fromisoformat(d["date"]): d["contributionCount"]
                        for week in calendar["weeks"] for d in week["contributionDays"]})


# ---------- database ----------

class GreenSquareDB:
    def __init__(self, store):
        self.store = store

    def select(self, year):
        return decode(year, self.store.counts(year))

    def _write(self, year, change):
        counts = self.store.counts(year)
        rows = decode(year, counts)
        change(rows)
        # Commits cannot be taken back, so go round the clock: 9 -> 3 is 10 more commits.
        return self.store.commit({day: (want - counts.get(day, 0)) % 16
                                  for day, want in encode(year, rows).items()})

    def insert(self, year, key, value):
        def change(rows):
            if key in rows:
                raise DBError(f"key {key!r} already exists in {year}")
            rows[key] = value
        return self._write(year, change)

    def update(self, year, key, value):
        def change(rows):
            if key not in rows:
                raise DBError(f"no key {key!r} in {year}")
            rows[key] = value
        return self._write(year, change)

    def delete(self, year, key):
        def change(rows):
            if key not in rows:
                raise DBError(f"no key {key!r} in {year}")
            del rows[key]
        return self._write(year, change)


def draw(year, counts):
    lines = []
    for offset, label in enumerate(["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]):
        cells = (counts.get(s + timedelta(days=offset), 0) for s in weeks(year))
        lines.append(label + " " + "".join(" .:+#"[min(4, (c + 4) // 5)] for c in cells))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="git repository holding the data")
    parser.add_argument("--branch", default="data")
    parser.add_argument("--graph", metavar="LOGIN", help="read a GitHub profile instead (read-only)")
    parser.add_argument("--name", default=os.environ.get("GSDB_NAME", DEFAULT_NAME))
    parser.add_argument("--email", default=os.environ.get("GSDB_EMAIL", DEFAULT_EMAIL),
                        help="commit email; one linked to an account paints its graph")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("insert", "update"):
        p = sub.add_parser(command)
        p.add_argument("table", type=int)
        p.add_argument("key")
        p.add_argument("value")
    p = sub.add_parser("delete")
    p.add_argument("table", type=int)
    p.add_argument("key")
    p = sub.add_parser("select")
    p.add_argument("table", type=int)
    p.add_argument("key", nargs="?")
    sub.add_parser("show", help="draw the green squares").add_argument("table", type=int)
    sub.add_parser("push")
    sub.add_parser("pull")
    args = parser.parse_args(argv)

    try:
        if args.graph and args.command not in ("select", "show"):
            raise DBError("--graph is read-only")
        store = GraphStore(args.graph) if args.graph else GitStore(
            args.repo, args.branch, args.name, args.email)
        db = GreenSquareDB(store)
        if args.command in ("push", "pull"):
            getattr(store, args.command)()
        elif args.command == "show":
            print(draw(args.table, store.counts(args.table)))
        elif args.command == "select":
            rows = db.select(args.table)
            if args.key is None:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
            elif args.key in rows:
                print(rows[args.key])
            else:
                raise DBError(f"no key {args.key!r} in {args.table}")
        else:
            extra = [args.value] if args.command != "delete" else []
            n = getattr(db, args.command)(args.table, args.key, *extra)
            print(f"OK, Greg made {n} commits in {args.table}")
    except DBError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main())
