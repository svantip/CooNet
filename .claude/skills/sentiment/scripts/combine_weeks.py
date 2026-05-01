#!/usr/bin/env python3
"""Combine per-week subagent outputs into a single weekly.json.

Usage:
    python combine_weeks.py <weeks_dir> <weekly.json> [--depth=...] [--date-from=...] [--date-to=...] [--stats=stats.json]

Globs `<weeks_dir>/*.json`, sorts by `week`, and emits a top-level structure that
`aggregate.py` consumes. Optional flags pass through skill-level metadata that the
subagents don't have access to (depth tier, full date range, get_stats output).
"""

import json
import sys
from pathlib import Path


def parse_flag(args, name, default=""):
    prefix = f"--{name}="
    for a in args:
        if a.startswith(prefix):
            return a[len(prefix):]
    return default


def main(argv):
    if len(argv) < 3:
        print("Usage: combine_weeks.py <weeks_dir> <weekly.json> [--depth=...] [--date-from=...] [--date-to=...] [--stats=stats.json]", file=sys.stderr)
        return 2

    weeks_dir = Path(argv[1])
    out_path  = Path(argv[2])
    flags = argv[3:]

    if not weeks_dir.is_dir():
        print(f"Not a directory: {weeks_dir}", file=sys.stderr)
        return 1

    week_files = sorted(weeks_dir.glob("*.json"))
    if not week_files:
        print(f"No week files in {weeks_dir}", file=sys.stderr)
        return 1

    weeks = []
    for f in week_files:
        try:
            data = json.loads(f.read_text())
        except json.JSONDecodeError as e:
            print(f"Skipping {f.name}: {e}", file=sys.stderr)
            continue
        weeks.append(data)

    weeks.sort(key=lambda w: w.get("week", ""))

    depth     = parse_flag(flags, "depth")     or (weeks[0].get("depth") if weeks else "standard")
    date_from = parse_flag(flags, "date-from") or (weeks[0].get("week_start") if weeks else "")
    date_to   = parse_flag(flags, "date-to")   or (weeks[-1].get("week_end") if weeks else "")
    stats_path = parse_flag(flags, "stats")
    stats = json.loads(Path(stats_path).read_text()) if stats_path and Path(stats_path).exists() else {}

    out = {
        "depth": depth,
        "date_from": date_from,
        "date_to":   date_to,
        "stats":     stats,
        "weeks":     weeks,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(f"Wrote {out_path} ({len(weeks)} weeks combined)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
