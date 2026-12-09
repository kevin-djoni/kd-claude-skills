#!/usr/bin/env bash
# Manual run of the Indonesian HR regulation tracker.
#
#   ./run.sh                 # collect the current and prior year
#   ./run.sh --years 2026    # collect a specific year
#
# This collects; it does not write the digest. The payload lands in
# state/last-run.json - then invoke the id-hr-regulation-tracker skill to
# triage it and produce the bilingual digest in reports/YYYY-MM-DD.md.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"

if command -v python3 >/dev/null 2>&1; then
    PY=python3
elif command -v python >/dev/null 2>&1; then
    PY=python
else
    echo "python3 not found on PATH" >&2
    exit 1
fi

payload="state/last-run.json"
mkdir -p state

"$PY" scripts/collect.py "$@" > "$payload"

"$PY" - "$payload" <<'PY'
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
print(f"payload:  {sys.argv[1]}")
print(f"sources_ok: {data['sources_ok']}   errors: {data['error_count']}")
print(f"new: {len(data['new'])}   due_soon: {len(data['due_soon'])}")
if not data["sources_ok"]:
    print()
    for error in data["errors"][:5]:
        print(f"  ! {error['source']}  {error['reason']}  {error['detail'][:90]}")
print()
print("Now invoke the id-hr-regulation-tracker skill to turn this into the digest.")
PY
