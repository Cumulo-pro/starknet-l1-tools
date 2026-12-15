# Grafana dashboard

> **Current.** Applies to version 0.3.

[`grafana/starknet-l1.json`](../grafana/starknet-l1.json) is a Grafana dashboard for Starknet L1 processes: producers, miners, relays and wallets. It reads the Prometheus metrics every process exposes with `--metrics-listen` (`spq_*`, documented upstream in [`docs/DEVNET.md`](https://github.com/starkware-libs/starknet-l1/blob/main/docs/DEVNET.md)). Nothing in it is specific to this repository: it works on any network the processes join.

## Import it

1. Scrape every process's `--metrics-listen` address with Prometheus. [`grafana/prometheus-devnet.yml`](../grafana/prometheus-devnet.yml) is the configuration for the devnet of `scripts/devnet-snapshot.sh`; for your own nodes, change the targets. Setting `instance` to a readable name (as that file does with `relabel_configs`) makes the legends easier to read.
2. In Grafana: Dashboards → New → Import → upload `starknet-l1.json` → pick your Prometheus data source.

Tested with Grafana 13.4 and Prometheus 3.16.

## Variables

| Variable | What it selects |
|---|---|
| Data source | The Prometheus to read |
| Job | Prometheus jobs that have `spq_info` |
| Process | Instances of those jobs; every panel follows the selection |

## Rows

| Row | Panels |
|---|---|
| Overview | Tip height, distinct tips, seconds since the last block, mean and target block interval, processes; reorgs, deepest reorg, stale seal rate, transactions, invalid signatures and blocks in the time range |
| Chain | Height by process, block interval p50 and p95 against the target, interval distribution, blocks per minute, blocks by producer, difficulty, gas and base price at the tip |
| Mining and forks | Hash rate per miner, seals sent and stale, reorgs and dropped blocks, distinct tips over time, the interval that difficulty and hash rate imply |

A miner is no node and has no metrics endpoint: it mines on a producer's mining calls and prints a status line every few seconds. For the hash rate and seal panels, run an exporter of those lines beside each miner, such as [`scripts/miner_metrics.py`](../scripts/miner_metrics.py), and add it to Prometheus like any other process.
| Transactions | Transactions per minute, pool and waiting cache, signatures verified per second, wallet time to inclusion and payments |
| Peer-to-peer | Peers, traffic by message, send wait p95 for block messages, handling time by message, messages per second |
| Processes | Role, network, signature scheme, height, peers and uptime of each process |

Reorgs show as annotations on every time series.

The three figures the upstream design asks the testnet to measure first are in the dashboard: the **stale rate** (Overview, Mining and forks), **reorg depth** (Overview, Mining and forks) and the **send wait of block messages**, the part of propagation a single node can see (Peer-to-peer). Propagation between regions needs nodes in several regions.

## How it is tested

The [`dashboard-preview`](../.github/workflows/dashboard-preview.yml) workflow runs on every change to `grafana/` and every Monday:

1. It builds the newest upstream commit and starts the devnet of `scripts/devnet-snapshot.sh` (three producers, a miner on each one's mining calls, one wallet) with Prometheus and Grafana, from their official container images, on the runner.
2. After the devnet has run for a while, [`check_queries.py`](../grafana/check_queries.py) sends every panel query to Prometheus and fails if one returns nothing, so a renamed upstream metric shows up as a failed run, not as an empty panel.
3. [`screenshot.py`](../grafana/screenshot.py) takes screenshots in light and dark.
4. A separate job publishes the screenshots and the check to `dashboard/` on the `data` branch.

Started by hand with two miners per producer or added latency, the workflow is an **internal test**: it exercises the reorg and stale panels, and its results stay in the run's artifact. They are not published, because a simulated network is not a measurement of Starknet L1.

## Edit it

Edit [`grafana/build_dashboard.py`](../grafana/build_dashboard.py), not the JSON, then run `python3 grafana/build_dashboard.py` to write the JSON again.
