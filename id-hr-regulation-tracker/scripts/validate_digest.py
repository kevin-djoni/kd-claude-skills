#!/usr/bin/env python3
"""Check a digest sidecar before it is committed.

The PMO dashboard reads reports/YYYY-MM-DD.json. A sidecar that does not
carry the fields the dashboard shows must fail here, not on the dashboard.
"""
import json
import sys

# The fields the dashboard reads at the top level.
TOP_LEVEL = ("run_date", "window_start", "window_end", "sources_ok", "entries")

# The fields the dashboard reads on every entry. A value may be empty - the
# check is the shape, not the content.
ENTRY = ("bpk_id", "instrument", "title", "status_reg", "status",
         "effective_date", "domain", "materiality", "summary_en",
         "summary_id", "impact")

# A delta is optional on an entry - a material rule can move no number - but
# when it is there it carries these three.
DELTA = ("label", "from", "to")


def check(payload) -> list:
    """What is wrong with this sidecar. Empty means it is good."""
    if not isinstance(payload, dict):
        return ["the file is not a JSON object"]
    problems = [f"missing {key}" for key in TOP_LEVEL if key not in payload]
    entries = payload.get("entries")
    if not isinstance(entries, list):
        problems.append("entries is not a list")
        return problems
    for index, entry in enumerate(entries):
        where = f"entry {index}"
        if not isinstance(entry, dict):
            problems.append(f"{where} is not an object")
            continue
        for key in ENTRY:
            if key not in entry:
                problems.append(f"{where} is missing {key}")
        deltas = entry.get("deltas", [])
        if not isinstance(deltas, list):
            problems.append(f"{where} has a deltas that is not a list")
            continue
        for dindex, delta in enumerate(deltas):
            if not isinstance(delta, dict):
                problems.append(f"{where} delta {dindex} is not an object")
                continue
            for key in DELTA:
                if key not in delta:
                    problems.append(f"{where} delta {dindex} is missing {key}")
    return problems


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1:
        print("usage: validate_digest.py reports/YYYY-MM-DD.json", file=sys.stderr)
        return 2
    try:
        with open(argv[0], encoding="utf-8") as fh:
            payload = json.load(fh)
    except OSError as exc:
        print(f"cannot read {argv[0]}: {exc}", file=sys.stderr)
        return 1
    except ValueError as exc:
        print(f"{argv[0]} is not valid JSON: {exc}", file=sys.stderr)
        return 1
    problems = check(payload)
    if problems:
        for problem in problems:
            print(f"  ! {problem}", file=sys.stderr)
        return 1
    print(f"{argv[0]}: ok - {len(payload['entries'])} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
