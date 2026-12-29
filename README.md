<div align="center">

<img src="assets/banner.png" alt="starknet-l1-tools: open tooling for Starknet L1 operators, by Cumulo" width="100%">

![Version](https://img.shields.io/badge/version-0.8.1-FFA500?labelColor=321A0C)
![Upstream](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FCumulo-pro%2Fstarknet-l1-tools%2Fdata%2Fstatus%2Fcompat.json)
![Grafana](https://img.shields.io/badge/Grafana-13.4-606C37?labelColor=321A0C)
![Runs on](https://img.shields.io/badge/runs%20on-GitHub%20Actions-606C37?labelColor=321A0C)
![Data](https://img.shields.io/badge/data-JSON%2C%20daily-A86A24?labelColor=321A0C)

**[Grafana dashboard](docs/GRAFANA.md)** &nbsp;·&nbsp; **[Explorer data](docs/EXPLORER-DATA.md)** &nbsp;·&nbsp; **[Latest data](https://github.com/Cumulo-pro/starknet-l1-tools/tree/data)** &nbsp;·&nbsp; **[Security model](docs/SECURITY-MODEL.md)** &nbsp;·&nbsp; **[Data format](docs/DATA-FORMAT.md)** &nbsp;·&nbsp; **[Revision history](#-revision-history)**

</div>

starknet-l1-tools is Cumulo's open tooling for [Starknet L1](https://github.com/starkware-libs/starknet-l1), the post-quantum base layer for STRK that StarkWare is building. It checks every new upstream commit with the project's own end-to-end test, runs a small development network every day and publishes what happened as JSON that anyone can read, chart or verify. It also ships a Grafana dashboard for Starknet L1 nodes, tested against a live devnet, and the data behind Cumulo's Starknet L1 explorer.

---

## 🕓 Revision history

What changes in each version, newest first.

| Version | Date | In short |
|---|---|---|
| **0.8.1** (current) | 29 December 2026 | Follows the network answer without its list of signature schemes |
| 0.8 | 28 December 2026 | Follows the named networks, the new gas schedule and the four signature schemes, and falls back to the last commit that worked when a new one fails |
| 0.7 | 25 December 2026 | Follows the transaction simulator as a program of its own, nodes without a producer number and the new fees, paid whole to the producer |
| 0.6 | 21 December 2026 | Follows the reworked upstream API (head, policies, integers as strings) and rehearses the export after a minute |
| 0.5 | 18 December 2026 | Follows the separate `spq-miner` and `tx-simulator` programs, the new metric names and the shorter transaction encoding |
| 0.4 | 15 December 2026 | Miners on the producers' mining calls, and delayed transfers, config changes and alerts in the explorer data |
| 0.3.1 | 11 December 2026 | Dashboard fixes after the first preview on a runner |
| 0.3 | 11 December 2026 | Explorer data: blocks, transactions, accounts, reorgs and network health from every daily run |
| 0.2 | 11 December 2026 | Grafana dashboard for Starknet L1 nodes, tested on a live devnet every week |
| 0.1 | 10 December 2026 | Upstream compatibility check and daily devnet snapshot |

<details open>
<summary><b>Version 0.8.1 (29 December 2026)</b></summary>

Follows upstream commit `169161d`, where every network accepts the four signature schemes and `spq_getNetwork` no longer lists them.

**🔼 Improved**
- [`export_chain.py`](scripts/export_chain.py) fills in `schemes` when the node does not send it, so the published data keeps its shape. Format version 1.

</details>

<details>
<summary><b>Version 0.8 (28 December 2026)</b></summary>

Follows upstream commit `524cb2b`, where a network has a name instead of a number, a node joins the testnet unless told otherwise, and gas depends on the signature scheme.

**🔼 Improved**
- [`devnet-snapshot.sh`](scripts/devnet-snapshot.sh) starts every process with `--devnet`, a chain ID (`SNL1_DEVNET`) and the time of the run as the genesis time, which the new difficulty adjustment counts from.
- Per-transaction gas follows the new schedule: each signature by its scheme and size, new accounts, delayed transfers, and config changes by how much they add to the config in force.
- Explorer data: `network_id` holds the network's name, also in `chain_id`. Delays are read as levels, as the node now writes them, and published in seconds as before. Format version 1.

**➕ Added**
- [`devnet-snapshot`](.github/workflows/devnet-snapshot.yml) repeats the run with the commit of the last published snapshot if the newest one fails at the start, so a day keeps its data. The workflow still ends as failed, after publishing. [`fallback_commit.sh`](scripts/fallback_commit.sh) decides.
- Summary and explorer data: `upstream_skipped`, the newer commit such a run replaces.

**🐛 Fixed**
- [`export_chain.py`](scripts/export_chain.py) no longer fails when no payment is in a block yet.

</details>

<details>
<summary><b>Version 0.7 (25 December 2026)</b></summary>

Follows upstream commit `5ddbf15`, where every node can produce blocks, the transaction simulator is a program of its own and a transaction pays its gas at one price.

**🔼 Improved**
- [`devnet-snapshot.sh`](scripts/devnet-snapshot.sh) starts `spq-tx-simulator` and no longer numbers the producers: the reward address comes from each miner. The node that is exported keeps every signature.
- The workflows build `starknet-pq-tx-simulator` too.
- Explorer data: nothing is burned any more, so `fees_priority` holds the whole fee, `fees_burned` is `0`, and `base_price` and `priority` are `null`. Per-transaction gas follows the shorter transaction encoding.
- Dashboard: the base price is gone upstream, so its line is gone too.

**➕ Added**
- Explorer data: `fee_model` in `status.json`. Format version 1.

</details>

<details>
<summary><b>Version 0.6 (21 December 2026)</b></summary>

Follows upstream commit `00d34a7`, where the API was reworked: `spq_getTip` is `spq_getHead`, integers wider than 32 bits are strings, and an account has a policy made of rules.

**🔼 Improved**
- [`export_chain.py`](scripts/export_chain.py), [`export_explorer.py`](scripts/export_explorer.py) and [`tip_monitor.py`](scripts/tip_monitor.py) read the new API. The published files keep their field names.
- The gas of a config change is now computed like any other: the API shows the change and every key that signed.
- Dashboard: the `spq_chain_head_*` metrics. The waiting cache is gone upstream, so its line is gone too.
- [`devnet-snapshot.sh`](scripts/devnet-snapshot.sh) rehearses the export after the first minute, so an API change is reported at once instead of after the whole run.

**➕ Added**
- Explorer data: `transfer_rules` and `change_rules` of an account's config. Format version 1.
- Explorer data: the `definition` of a config change, the config it proposes (from 22 December).

</details>

<details>
<summary><b>Version 0.5 (18 December 2026)</b></summary>

Follows upstream commit `ab3dfac`, where the miner is a program of its own and the devnet's wallet is the transaction simulator.

**🔼 Improved**
- [`devnet-snapshot.sh`](scripts/devnet-snapshot.sh): starts `spq-miner` and `spq-devnet tx-simulator`, and reads each miner's own metrics endpoint. `miner_metrics.py` is gone: a miner no longer needs an exporter.
- Dashboard and samples: `spq_miner_proofs_total` by outcome and `spq_tx_simulator_*`, the new upstream names.
- Per-transaction gas follows the new encoding: no declaration, a one-byte transfer count and optional metadata.
- A process that stops early is named in an annotation on the run's page, with the first and last lines of its log.

**➕ Added**
- Explorer data: a transaction's `metadata`, and `schemes` and `tx_versions` of the network. Format version 1, with fields added only.

</details>

<details>
<summary><b>Version 0.4 (15 December 2026)</b></summary>

Follows the upstream move to miners that are no node and to the account design (delayed transfers, guardians, watchtowers).

**🔼 Improved**
- [`devnet-snapshot.sh`](scripts/devnet-snapshot.sh): each producer serves its mining calls, with credentials in a cookie file kept out of the published output, and has a miner of its own, so all three still make blocks. `MINERS` is now miners per producer.
- Explorer data: transactions say what they do (`transfers`, `change_definition`, `alert`), whether a transfer was paid at once or waits, who signed and how each delayed transfer ended. Blocks list the delayed transfers they released, rescheduled or dropped, and the volume counts amounts when they move. Accounts carry their config and last alert. Format version 1, with fields added only.
- Per-transaction gas follows the new schedule: signatures of the owner and the guardian, the declaration, the delayed row. A config change gets what the rest of its block leaves.

**➕ Added**
- `miner_metrics.py` (until version 0.5): serves a miner's status lines as the `spq_miner_*` metrics, for Prometheus and the snapshot.

</details>

<details>
<summary><b>Version 0.3.1 (11 December 2026)</b></summary>

First `dashboard-preview` run: all 48 panel queries returned data. Fixes from its screenshots:

**🔼 Improved**
- Process table: height and peers now fill in, the duplicate process column is gone and uptime reads as a duration.
- Block interval distribution shows whole block counts.
- Blocks by producer shows full producer names.
- Gas and base price at the tip: base price on its own axis.

</details>

<details>
<summary><b>Version 0.3 (11 December 2026)</b></summary>

**➕ Added**
- Explorer data on the `data` branch, `explorer/`: blocks with their transactions, transaction and block-hash indexes, accounts with balance and history, reorgs, and network health. Format in [Explorer data](docs/EXPLORER-DATA.md).
- Per-transaction gas and fees (burned and priority), computed with the node's gas schedule and checked against every block's gas.
- [`tip_monitor.py`](scripts/tip_monitor.py): follows the tip during the run and records each reorg (fork height, old and new tip, orphaned and added blocks) and when each block reached the node.
- [`tests/test_tip_monitor.py`](tests/test_tip_monitor.py): the monitor against a fake node that reorgs.

</details>

<details>
<summary><b>Version 0.2 (11 December 2026)</b></summary>

**➕ Added**
- Grafana dashboard [`grafana/starknet-l1.json`](grafana/starknet-l1.json): 41 panels in six rows (overview, chain, mining and forks, transactions, peer-to-peer, processes) over the `spq_*` metrics, with data source, job and process variables and reorg annotations.
- `dashboard-preview` workflow: runs the devnet with Prometheus and Grafana on the runner, checks that every panel query returns data and publishes screenshots to the `data` branch, on every dashboard change and every Monday.
- Internal test mode for `dashboard-preview`: two miners or added latency to exercise the reorg and stale panels. Its results are not published.
- `MINERS` setting for `scripts/devnet-snapshot.sh` (1 or 2).

**🔼 Improved**
- The snapshot summary counts every miner and records how many ran.

</details>

<details>
<summary><b>Version 0.1 (10 December 2026)</b></summary>

First release.

**➕ Added**
- `compat` workflow: builds the newest upstream commit every 6 hours and runs `scripts/verify-devnet.sh` from the upstream repository. The result is the badge above and a history file.
- `devnet-snapshot` workflow: once a day, a network of three block producers, a miner and a wallet runs for an hour on the runner. Blocks, metric samples and a summary go to the `data` branch.
- Hardened workflows: read-only jobs for upstream code, no secrets, actions pinned by commit, a separate publish job.

</details>

---

## 📊 Dashboard

<a href="docs/GRAFANA.md">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/dashboard/starknet-l1-dark.png">
  <img src="https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/dashboard/starknet-l1-light.png" alt="Grafana dashboard for Starknet L1 nodes, on a live devnet" width="100%">
</picture>
</a>

<sub>Grafana dashboard on a devnet of three producers, a miner on each and the transaction simulator, from the latest <a href=".github/workflows/dashboard-preview.yml">dashboard-preview</a> run (date and upstream commit in <a href="https://github.com/Cumulo-pro/starknet-l1-tools/blob/data/dashboard/run.json">run.json</a>). Whole dashboard: <a href="https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/dashboard/starknet-l1-full-light.png">light</a>, <a href="https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/dashboard/starknet-l1-full-dark.png">dark</a>.</sub>

Import [`grafana/starknet-l1.json`](grafana/starknet-l1.json) into your Grafana and point it at the Prometheus that scrapes your nodes. See [Grafana dashboard](docs/GRAFANA.md).

---

## 🧭 Why

Starknet L1 has a public repository but, at the time of writing, no public tooling around it: no block explorer, no Grafana dashboard and no public record of how its development network behaves from one commit to the next. Its design asks the testnet to measure stale blocks, propagation and reorg depth as first-class figures. This repository starts that record now, on the devnet, so the same tools are ready when the testnet opens.

---

## 🛠️ What Cumulo implemented

| Piece | What it does | Where |
|---|---|---|
| Compatibility check | Builds the newest upstream commit and runs its end-to-end test | [`compat.yml`](.github/workflows/compat.yml) |
| Devnet snapshot | Runs a small network for an hour and exports it | [`devnet-snapshot.yml`](.github/workflows/devnet-snapshot.yml), [`devnet-snapshot.sh`](scripts/devnet-snapshot.sh) |
| Metric sampling | Keeps the `spq_*` metrics that matter, every 30 seconds, per process | [`metrics_to_json.py`](scripts/metrics_to_json.py) |
| Chain export | Reads every block from the JSON-RPC API and writes a summary | [`export_chain.py`](scripts/export_chain.py) |
| Grafana dashboard | 41 panels over the `spq_*` metrics, built from a Python source | [`grafana/`](grafana/), [Grafana dashboard](docs/GRAFANA.md) |
| Dashboard preview | Devnet, Prometheus and Grafana on the runner: query check and screenshots | [`dashboard-preview.yml`](.github/workflows/dashboard-preview.yml), [`check_queries.py`](grafana/check_queries.py), [`screenshot.py`](grafana/screenshot.py) |
| Explorer data | Blocks, transactions, accounts, reorgs and health as static JSON for Cumulo's explorer | [`export_explorer.py`](scripts/export_explorer.py), [`tip_monitor.py`](scripts/tip_monitor.py), [Explorer data](docs/EXPLORER-DATA.md) |
| Publishing | Writes results to the `data` branch, from a job that runs no upstream code | [`publish_data.sh`](scripts/publish_data.sh), [`publish_compat.py`](scripts/publish_compat.py), [`index_snapshots.py`](scripts/index_snapshots.py) |

---

## 🌐 Architecture

```
                       every 6 h                          every day
                           │                                  │
             ┌─────────────▼─────────────┐      ┌─────────────▼─────────────┐
 read-only   │ check                     │      │ snapshot                  │
 no secrets  │ build upstream HEAD       │      │ build upstream HEAD       │
             │ run verify-devnet.sh      │      │ 3 producers, miners,      │
             │                           │      │ simulator, API, 1 hour    │
             └─────────────┬─────────────┘      └─────────────┬─────────────┘
                           │ artifact (JSON, log)             │ artifact (JSON)
             ┌─────────────▼─────────────┐      ┌─────────────▼─────────────┐
 write to    │ publish                   │      │ publish                   │
 data branch │ no upstream code          │      │ no upstream code          │
             └─────────────┬─────────────┘      └─────────────┬─────────────┘
                           └──────────────┬───────────────────┘
                                          ▼
                       data branch: status/ and snapshots/
```

`dashboard-preview` follows the same pattern: a read-only job runs the devnet with Prometheus and Grafana and takes the screenshots; a publish job puts them in `dashboard/`.

Every process listens on `127.0.0.1` of a runner that GitHub creates for the job and deletes after it. Nothing runs on Cumulo's servers. See [Security model](docs/SECURITY-MODEL.md).

---

## 📈 Results

First runs on GitHub runners, 10 December 2026, upstream commit `3de81e7`:

| Run | Result |
|---|---|
| `compat` | PASS, 7 of 7 steps; release build 1 min 52 s from a cold cache |
| `devnet-snapshot`, 1 hour, 10 s target interval | 378 blocks; interval mean 9.45 s, median 7 s, p95 25 s, max 53 s; 1,787 of 1,794 payments included, mean inclusion 9.5 s; 0 stale seals, 0 reorgs; every process on one tip; 0 invalid signatures or blocks |

With one miner, the setup until version 0.4, reorgs should not happen and stale seals are rare: they come from the miner finishing work on a candidate that another producer's block has just made outdated. A community 25-hour run on the same commit [reported about 0.2%](https://community.starknet.io/t/starknet-l1-code-is-now-public/116538/4), so zero in 378 blocks is consistent. The spread of intervals around the target is the proof of work at play: 44% of blocks came within 5 s and 17% took more than 15 s.

Since version 0.4 each producer has a miner of its own, as in the upstream devnet, so the producers race for every block: short reorgs and stale seals can happen now, and the daily figures count them.

The daily figures are in [`snapshots/index.json`](https://github.com/Cumulo-pro/starknet-l1-tools/blob/data/snapshots/index.json) on the `data` branch.

---

## 🧪 Tests

Run a snapshot on your own machine with a binary built from upstream:

```bash
git clone https://github.com/starkware-libs/starknet-l1.git
(cd starknet-l1 && cargo build --release --locked -p starknet-pq-devnet -p starknet-pq-tx-simulator)
SPQ_BIN=$PWD/starknet-l1/target/release/spq-devnet DURATION_SECS=150 BLOCK_INTERVAL_SECS=5 \
    scripts/devnet-snapshot.sh
```

It ends with `PASS` and writes `out/summary.json`, `out/blocks.json`, `out/network.json`, `out/metrics-samples.jsonl`, the tip monitor's `out/reorgs.jsonl` and `out/seen.jsonl`, and the explorer data in `out/explorer/`.

The tip monitor's reorg detection has its own test, against a fake node:

```bash
python3 tests/test_tip_monitor.py
```

---

## ⚠️ Limitations

- **A devnet, not the testnet.** Every process runs on one runner, so propagation between regions is not measured yet, and each miner hashes on one CPU thread.
- **Upstream changes fast.** Starknet L1 is unaudited and in active development. A failing badge can mean an upstream change in a flag or a metric, not a bug.
- **No prover.** Proving workers need about 28 cores each; a GitHub runner has 4.
- **One sample every 30 seconds.** Short events between two samples show only in the counters.
- **Dashboard previews come from that devnet.** The producers race, so the reorg and stale panels may show a few events or none. Internal tests with two miners per producer or added latency, which are not published, show more.

---

## 📚 Documentation

**Current**
- [Grafana dashboard](docs/GRAFANA.md): import, variables, rows and how it is tested.
- [Explorer data](docs/EXPLORER-DATA.md): the files behind the explorer and how a page finds a block, a transaction or an account.
- [Security model](docs/SECURITY-MODEL.md): what runs where, and what each job may do.
- [Data format](docs/DATA-FORMAT.md): the files on the `data` branch.

---

## 🗂️ Repository layout

```
.github/workflows/compat.yml            compatibility check, every 6 hours
.github/workflows/devnet-snapshot.yml   devnet snapshot, daily
.github/workflows/dashboard-preview.yml dashboard check and screenshots, weekly and on change
grafana/starknet-l1.json                the dashboard
grafana/build_dashboard.py              its source
grafana/check_queries.py                runs every panel query against Prometheus
grafana/screenshot.py                   screenshots in light and dark
grafana/prometheus-devnet.yml           Prometheus configuration for the devnet
grafana/provisioning/                   Grafana provisioning for the preview
scripts/devnet-snapshot.sh              runs the network and exports it
scripts/fallback_commit.sh              picks an older upstream commit when the newest fails
scripts/metrics_to_json.py              Prometheus text to one JSON line
scripts/export_chain.py                 blocks and summary from the JSON-RPC API
scripts/export_explorer.py              explorer data from the JSON-RPC API
scripts/tip_monitor.py                  reorgs and block arrival, during the run
scripts/publish_data.sh                 writes results to the data branch
scripts/publish_compat.py               badge and history files
scripts/index_snapshots.py              index of daily summaries
tests/test_tip_monitor.py               reorg detection against a fake node
docs/                                   dashboard, explorer data, security model and data format
assets/                                 banner and social preview
LICENSE                                 Apache License 2.0
```

---

## 📄 License

[Apache License 2.0](LICENSE), the same license as [starkware-libs/starknet-l1](https://github.com/starkware-libs/starknet-l1).

---

## 💬 Feedback

Issues and suggestions are welcome in this repository's [issues](https://github.com/Cumulo-pro/starknet-l1-tools/issues).

---

<div align="center">

Built and operated by **[Cumulo](https://cumulo.pro)**

</div>
