"""Rebuilds snapshots/index.json: one entry per daily summary in snapshots/history, newest first.

    python3 index_snapshots.py <snapshots dir>
"""

import json
import os
import sys


def main() -> None:
    root = sys.argv[1]
    history = os.path.join(root, "history")
    entries = []
    for name in sorted(os.listdir(history), reverse=True):
        if not name.endswith(".json"):
            continue
        with open(os.path.join(history, name)) as f:
            summary = json.load(f)
        entries.append(
            {
                "date": name[:-5],
                "upstream_commit": summary.get("upstream_commit"),
                "height": summary["chain"]["height"],
                "transactions": summary["chain"]["transactions"],
                "median_block_interval_secs": summary["block_interval_secs"]["median"],
                "stale_rate": summary["mining"]["stale_rate"],
                "reorgs": max(p["reorgs"] for p in summary["processes"].values()),
                "processes_at_top_agree": summary.get("processes_at_top_agree"),
            }
        )
    with open(os.path.join(root, "index.json"), "w") as f:
        json.dump(entries, f, indent=1)


if __name__ == "__main__":
    main()
