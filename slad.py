#!/usr/bin/env python3
"""slad — a trace, in plain text, on your own disk.

One line per thing worth remembering. No account, no server, no sync,
no telemetry. The store is a directory of monthly text files you can
read with `cat`, grep with `grep`, and back up with `cp`.

Usage:
    slad add <text>              add an entry now
    slad                         today's entries
    slad log [-n N] [--since X]  recent entries (X = 7d, 2026-12-01, ...)
    slad search <term>           case-insensitive substring
    slad stats                   count, days covered, first and last entry
    slad where                   print the store path and its files
    slad --help
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ENTRY_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2}))\s{1,2}(.*)$")
DEFAULT_HOME = "~/.slad"


class Entry:
    __slots__ = ("when", "text", "source")

    def __init__(self, when: datetime | None, text: str, source: str):
        self.when = when
        self.text = text
        self.source = source

    @property
    def day(self) -> date | None:
        return self.when.date() if self.when else None


def store() -> Path:
    raw = os.environ.get("SLAD_HOME") or DEFAULT_HOME
    return Path(raw).expanduser()


def month_file(local_day: date) -> Path:
    return store() / f"{local_day:%Y-%m}.txt"


def parse_line(line: str, source: str) -> Entry:
    """Parse one stored line. Anything unparseable is kept, not dropped."""
    line = line.rstrip("\n")
    m = ENTRY_RE.match(line)
    if m:
        raw, text = m.group(1), m.group(2)
        try:
            return Entry(datetime.fromisoformat(raw.replace("Z", "+00:00")), text, source)
        except ValueError:
            pass
    return Entry(None, line, source)


def parse_time(raw: str, default_tz: timezone) -> datetime:
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        pass
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        return datetime.fromisoformat(raw).replace(tzinfo=default_tz)
    raise SystemExit(f"slad: can't read that time: {raw!r} (try 2026-12-01 or 7d)")


def parse_since(raw: str) -> datetime:
    now = datetime.now().astimezone()
    m = re.fullmatch(r"(\d+)\s*([dhm])", raw.strip().lower())
    if m:
        n, unit = int(m.group(1)), m.group(2)
        delta = {"d": timedelta(days=n), "h": timedelta(hours=n), "m": timedelta(minutes=n)}[unit]
        return now - delta
    return parse_time(raw, now.tzinfo)


def read_entries() -> list[Entry]:
    root = store()
    if not root.is_dir():
        return []
    entries: list[Entry] = []
    for path in sorted(root.glob("*.txt")):
        try:
            with path.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if line.strip():
                        entries.append(parse_line(line, path.name))
        except OSError as exc:
            print(f"slad: skipping {path}: {exc}", file=sys.stderr)
    # Chronological, but entries with no timestamp (hand-edited lines) go last
    # in file order rather than being thrown away.
    entries.sort(key=lambda e: (e.when is None, e.when or datetime.min.replace(tzinfo=timezone.utc)))
    return entries


def fmt(entry: Entry, show_day: bool = True) -> str:
    if entry.when is None:
        return f"    ??:??  {entry.text}"
    local = entry.when.astimezone()
    if show_day:
        return f"{local:%Y-%m-%d %H:%M}  {entry.text}"
    return f"{local:%H:%M}  {entry.text}"


def cmd_add(args) -> int:
    text = " ".join(args.text).strip()
    if not text:
        if sys.stdin.isatty():
            print("slad: nothing to add (text or stdin required)", file=sys.stderr)
            return 2
        text = sys.stdin.read()
    text = " ".join(text.split())
    if not text:
        print("slad: nothing to add (empty input)", file=sys.stderr)
        return 2

    now = datetime.now().astimezone()
    path = month_file(now.date())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{now.isoformat(timespec='seconds')}  {text}\n")
    except OSError as exc:
        print(f"slad: could not write {path}: {exc}", file=sys.stderr)
        return 1
    print(fmt(Entry(now, text, path.name)))
    return 0


def cmd_today(_args) -> int:
    today = datetime.now().astimezone().date()
    entries = [e for e in read_entries() if e.day == today]
    if not entries:
        print("nothing yet today", file=sys.stderr)
        return 1
    for e in entries:
        print(fmt(e, show_day=False))
    return 0


def cmd_log(args) -> int:
    entries = read_entries()
    if args.since:
        cutoff = parse_since(args.since)
        entries = [e for e in entries if e.when is None or e.when >= cutoff]
    if args.n:
        entries = entries[-args.n :]
    if not entries:
        print("no entries", file=sys.stderr)
        return 1
    for e in entries:
        print(fmt(e))
    return 0


def cmd_search(args) -> int:
    needle = " ".join(args.term).lower()
    if not needle:
        print("slad: search needs a term", file=sys.stderr)
        return 2
    hits = [e for e in read_entries() if needle in e.text.lower()]
    if not hits:
        print(f"no entries matching {needle!r}", file=sys.stderr)
        return 1
    for e in hits:
        print(fmt(e))
    return 0


def cmd_stats(_args) -> int:
    entries = read_entries()
    if not entries:
        print("empty store — add a line")
        return 0
    days = {e.day for e in entries if e.day}
    timed = [e for e in entries if e.when]
    print(f"store      {store()}")
    print(f"entries    {len(entries)}")
    print(f"days       {len(days)}")
    if timed:
        first, last = timed[0].when.astimezone(), timed[-1].when.astimezone()
        print(f"first      {first:%Y-%m-%d %H:%M}")
        print(f"last       {last:%Y-%m-%d %H:%M}")
        span = (last.date() - first.date()).days + 1
        if span > 0:
            print(f"density    {len(days)}/{span} days")
    return 0


def cmd_where(_args) -> int:
    root = store()
    print(root)
    if not root.is_dir():
        print("  (does not exist yet — `slad add` creates it)", file=sys.stderr)
        return 0
    files = sorted(root.glob("*.txt"))
    for path in files:
        try:
            lines = sum(1 for line in path.open(encoding="utf-8", errors="replace") if line.strip())
        except OSError:
            lines = -1
        print(f"  {path.name}  {lines} entries")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="slad",
        description="A trace in plain text, on your own disk. No account, no server.",
        epilog="Store: $SLAD_HOME or ~/.slad (one file per month).",
    )
    sub = p.add_subparsers(dest="cmd")

    a = sub.add_parser("add", help="add an entry now")
    a.add_argument("text", nargs="*", help="what happened (or pipe it on stdin)")
    a.set_defaults(fn=cmd_add)

    lg = sub.add_parser("log", help="recent entries")
    lg.add_argument("-n", type=int, default=0, help="last N entries")
    lg.add_argument("--since", help="7d, 12h, 2026-12-01, or an ISO timestamp")
    lg.set_defaults(fn=cmd_log)

    s = sub.add_parser("search", help="case-insensitive substring")
    s.add_argument("term", nargs="+")
    s.set_defaults(fn=cmd_search)

    sub.add_parser("stats", help="count, days covered, first and last").set_defaults(fn=cmd_stats)
    sub.add_parser("where", help="print the store path").set_defaults(fn=cmd_where)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        return cmd_today(args)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
