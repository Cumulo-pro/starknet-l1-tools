"""Turns a compat check result into the files the README badge and history read.

    python3 publish_compat.py <status.json> <out dir>

Writes in <out dir>:
  compat.json          a shields.io endpoint badge
  compat-latest.json   the last result
  compat-history.jsonl one line per checked upstream commit, newest last
"""

import json
import os
import sys

PASS_COLOR = "606C37"
FAIL_COLOR = "B03A2E"


def main() -> None:
    status_path, out_dir = sys.argv[1], sys.argv[2]
    with open(status_path) as f:
        status = json.load(f)
    if status.get("result") not in ("pass", "fail") or len(status.get("commit", "")) != 40:
        raise SystemExit("unexpected status.json")

    os.makedirs(out_dir, exist_ok=True)
    passed = status["result"] == "pass"
    badge = {
        "schemaVersion": 1,
        "label": "starknet-l1 upstream",
        "message": f"{status['short']} {'passing' if passed else 'failing'}",
        "color": PASS_COLOR if passed else FAIL_COLOR,
        "labelColor": "321A0C",
    }
    with open(os.path.join(out_dir, "compat.json"), "w") as f:
        json.dump(badge, f)
    with open(os.path.join(out_dir, "compat-latest.json"), "w") as f:
        json.dump(status, f, indent=1)
    with open(os.path.join(out_dir, "compat-history.jsonl"), "a") as f:
        f.write(json.dumps(status, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
