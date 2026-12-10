# Data format

> **Current.** Applies to version 0.1.

The workflows publish to the `data` branch. Files are plain JSON and can be read from `https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/<path>`.

## status/

| File | Content |
|---|---|
| `compat.json` | A [shields.io endpoint](https://shields.io/badges/endpoint-badge) badge: the short upstream commit and `passing` or `failing` |
| `compat-latest.json` | The last check: `commit`, `short`, `result` (`pass` or `fail`), `exit_code`, `seconds`, `checked_at` |
| `compat-history.jsonl` | One line per checked upstream commit, with the same fields, newest last |
| `compat-latest.log` | The last 60 lines of the last check's output |

## snapshots/

| File | Content |
|---|---|
| `latest/summary.json` | Summary of the last daily run (below) |
| `latest/blocks.json` | Every block of that run's main chain, from height 1: `hash`, `height`, `parent_hash`, `timestamp`, `gas`, `base_price`, `reward_address`, `tx_list_commitment`, `tx_count` |
| `latest/network.json` | The node's `spq_getNetwork` answer |
| `history/<YYYY-MM-DD>.json` | The summary of each day's run |
| `index.json` | One line per day, newest first: date, upstream commit, height, transactions, median block interval, stale rate, reorgs, whether the processes agreed on the tip |

## summary.json

| Field | Meaning |
|---|---|
| `upstream_commit` | The starknet-l1 commit the binary was built from |
| `run` | Duration and target block interval |
| `network` | Network id, signature scheme, genesis hash |
| `chain` | Height, tip hash, blocks, transactions, blocks with transactions, blocks per reward address (producer) |
| `block_interval_secs` | Mean, median, 95th percentile and maximum of the time between consecutive blocks, from their timestamps |
| `mining` | Seals sent, stale seals, stale rate, hashes, difficulty at the end |
| `payments` | Payments sent by the wallet, included at the end, mean time to inclusion |
| `processes` | Per process, at its last sample: height, tip prefix, peers, reorgs, blocks dropped, deepest reorg, own blocks, invalid signatures and blocks |
| `processes_at_top_agree` | Whether the processes at the highest height report the same tip |

The figures come from the node's own JSON-RPC API and Prometheus metrics (`spq_*`), documented upstream in [`docs/DEVNET.md`](https://github.com/starkware-libs/starknet-l1/blob/main/docs/DEVNET.md).
