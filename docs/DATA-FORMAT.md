# Data format

> **Current.** Applies to version 0.8.

The workflows publish to the `data` branch. Files are plain JSON and can be read from `https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/<path>`.

## explorer/

The data behind Cumulo's Starknet L1 explorer, replaced by each daily run. Its own document: [Explorer data](EXPLORER-DATA.md).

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
| `latest/blocks.json` | Every block of that run's main chain, from height 1: `hash`, `height`, `parent_hash`, `timestamp`, `gas`, `base_price` (until 0.6), `reward_address`, `tx_list_commitment`, `release_commitment`, `difficulty_target`, `tx_count` |
| `latest/network.json` | The node's `spq_getNetwork` answer, with `scheme` and `block_interval_secs` added |
| `history/<YYYY-MM-DD>.json` | The summary of each day's run |
| `index.json` | One line per day, newest first: date, upstream commit, height, transactions, median block interval, stale rate, reorgs, whether the processes agreed on the tip |

## dashboard/

| File | Content |
|---|---|
| `starknet-l1-light.png`, `starknet-l1-dark.png` | The top of the Grafana dashboard, 1280x900 at double density, from the last preview |
| `starknet-l1-full-light.png`, `starknet-l1-full-dark.png` | The whole dashboard |
| `check.json` | Every panel query and whether Prometheus returned data for it |
| `run.json` | Upstream commit, minutes of data, miners and added latency of the preview (always 1 and 0 for published ones) |

## summary.json

| Field | Meaning |
|---|---|
| `upstream_commit` | The starknet-l1 commit the binary was built from |
| `upstream_skipped` | Since 0.8: a newer commit that failed at the start and that this run replaces; `null` normally |
| `run` | Duration and target block interval |
| `network` | Network id (a name since 0.8, a number before), signature schemes, genesis hash |
| `chain` | Height, tip hash, blocks, transactions, blocks with transactions, blocks per reward address (producer) |
| `block_interval_secs` | Mean, median, 95th percentile and maximum of the time between consecutive blocks, from their timestamps |
| `mining` | Miners, seals sent (proofs a producer accepted), stale seals (refused), stale rate, hashes, difficulty at the end |
| `payments` | Payments sent by the transaction simulator, included at the end, mean time to inclusion |
| `processes` | Per node (producers and transaction simulator; miners are not nodes), at its last sample: height, tip prefix, peers, reorgs, blocks dropped, deepest reorg, own blocks, invalid signatures and blocks |
| `processes_at_top_agree` | Whether the processes at the highest height report the same tip |

The figures come from the node's own JSON-RPC API and Prometheus metrics (`spq_*`), documented upstream in [`docs/DEVNET.md`](https://github.com/starkware-libs/starknet-l1/blob/main/docs/DEVNET.md).
