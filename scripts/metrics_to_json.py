"""Reads a Prometheus text exposition on stdin and prints one JSON line with the samples we track.

    curl -s http://127.0.0.1:19100/metrics | python3 metrics_to_json.py <process> <seconds since start>

Only the metric names in TRACKED are kept, with their labels. Histograms keep _sum and _count.
"""

import json
import sys

TRACKED = (
    "spq_chain_height",
    "spq_chain_tip_hash_prefix",
    "spq_chain_reorgs_total",
    "spq_chain_blocks_dropped_total",
    "spq_chain_reorg_max_depth",
    "spq_chain_own_blocks",
    "spq_chain_blocks_with_txs",
    "spq_chain_txs_connected_total",
    "spq_difficulty_hashes",
    "spq_peers",
    "spq_pool_txs",
    "spq_miner_seals_sent_total",
    "spq_miner_seals_stale_total",
    "spq_miner_hashes_total",
    "spq_signatures_invalid_total",
    "spq_blocks_invalid_total",
    "spq_wallet_txs_sent_total",
    "spq_wallet_txs_confirmed",
    "spq_block_interval_seconds_sum",
    "spq_block_interval_seconds_count",
    "spq_wallet_inclusion_seconds_sum",
    "spq_wallet_inclusion_seconds_count",
)


def main() -> None:
    process, elapsed = sys.argv[1], int(sys.argv[2])
    values = {}
    for line in sys.stdin:
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        key, raw = parts[0], parts[1]
        name = key.split("{", 1)[0]
        if name not in TRACKED:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        values[key] = int(value) if value.is_integer() else value
    if not values:
        sys.exit(1)
    print(json.dumps({"process": process, "t": elapsed, "metrics": values}, sort_keys=True))


if __name__ == "__main__":
    main()
