<div align="center">

<img src="assets/banner.png" alt="starknet-l1-tools: open tooling for Starknet L1 operators, by Cumulo" width="100%">

![Version](https://img.shields.io/badge/version-0.1-FFA500?labelColor=321A0C)
![Upstream](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2FCumulo-pro%2Fstarknet-l1-tools%2Fdata%2Fstatus%2Fcompat.json)
![Runs on](https://img.shields.io/badge/runs%20on-GitHub%20Actions-606C37?labelColor=321A0C)
![Data](https://img.shields.io/badge/data-JSON%2C%20daily-A86A24?labelColor=321A0C)

**[Latest data](https://github.com/Cumulo-pro/starknet-l1-tools/tree/data)** &nbsp;·&nbsp; **[Security model](docs/SECURITY-MODEL.md)** &nbsp;·&nbsp; **[Data format](docs/DATA-FORMAT.md)** &nbsp;·&nbsp; **[Revision history](#-revision-history)**

</div>

starknet-l1-tools is Cumulo's open tooling for [Starknet L1](https://github.com/starkware-libs/starknet-l1), the post-quantum base layer for STRK that StarkWare is building. It checks every new upstream commit with the project's own end-to-end test, runs a small development network every day and publishes what happened as JSON that anyone can read, chart or verify.

---

## 🕓 Revision history

What changes in each version, newest first.

| Version | Date | In short |
|---|---|---|
| **0.1** (current) | 10 December 2026 | Upstream compatibility check and daily devnet snapshot |

<details open>
<summary><b>Version 0.1 (10 December 2026)</b></summary>

First release.

**➕ Added**
- `compat` workflow: builds the newest upstream commit every 6 hours and runs `scripts/verify-devnet.sh` from the upstream repository. The result is the badge above and a history file.
- `devnet-snapshot` workflow: once a day, a network of three block producers, a miner and a wallet runs for an hour on the runner. Blocks, metric samples and a summary go to the `data` branch.
- Hardened workflows: read-only jobs for upstream code, no secrets, actions pinned by commit, a separate publish job.

</details>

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
| Publishing | Writes results to the `data` branch, from a job that runs no upstream code | [`publish_data.sh`](scripts/publish_data.sh), [`publish_compat.py`](scripts/publish_compat.py), [`index_snapshots.py`](scripts/index_snapshots.py) |

---

## 🌐 Architecture

```
                       every 6 h                          every day
                           │                                  │
             ┌─────────────▼─────────────┐      ┌─────────────▼─────────────┐
 read-only   │ check                     │      │ snapshot                  │
 no secrets  │ build upstream HEAD       │      │ build upstream HEAD       │
             │ run verify-devnet.sh      │      │ 3 producers, miner,       │
             │                           │      │ wallet, API, 1 hour       │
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

Every process listens on `127.0.0.1` of a runner that GitHub creates for the job and deletes after it. Nothing runs on Cumulo's servers. See [Security model](docs/SECURITY-MODEL.md).

---

## 📈 Results

Measured before publishing, on 10 December 2026, against upstream commit `3de81e7`, on a 2 vCPU machine (not yet on a GitHub runner):

| Run | Result |
|---|---|
| `verify-devnet.sh` | PASS, 7 of 7 steps, about 30 s after the build |
| Release build of `spq-devnet` | 5 min 17 s from a cold cache |
| Snapshot, 150 s, 5 s target interval | 18 blocks, median interval 5 s, 113 of 115 payments included, 0 stale seals, 0 reorgs, every process on one tip, 0 invalid signatures or blocks |

The daily figures, from the runner, are in [`snapshots/index.json`](https://github.com/Cumulo-pro/starknet-l1-tools/blob/data/snapshots/index.json) on the `data` branch once the first run has published.

---

## 🧪 Tests

Run a snapshot on your own machine with a binary built from upstream:

```bash
git clone https://github.com/starkware-libs/starknet-l1.git
(cd starknet-l1 && cargo build --release --locked -p starknet-pq-devnet)
SPQ_BIN=$PWD/starknet-l1/target/release/spq-devnet DURATION_SECS=150 BLOCK_INTERVAL_SECS=5 \
    scripts/devnet-snapshot.sh
```

It ends with `PASS` and writes `out/summary.json`, `out/blocks.json`, `out/network.json` and `out/metrics-samples.jsonl`.

---

## ⚠️ Limitations

- **A devnet, not the testnet.** Every process runs on one runner, so propagation between regions is not measured yet, and the hash rate is one CPU thread.
- **Upstream changes fast.** Starknet L1 is unaudited and in active development. A failing badge can mean an upstream change in a flag or a metric, not a bug.
- **No prover.** Proving workers need about 28 cores each; a GitHub runner has 4.
- **One sample every 30 seconds.** Short events between two samples show only in the counters.

---

## 📚 Documentation

**Current**
- [Security model](docs/SECURITY-MODEL.md): what runs where, and what each job may do.
- [Data format](docs/DATA-FORMAT.md): the files on the `data` branch.

---

## 🗂️ Repository layout

```
.github/workflows/compat.yml            compatibility check, every 6 hours
.github/workflows/devnet-snapshot.yml   devnet snapshot, daily
scripts/devnet-snapshot.sh              runs the network and exports it
scripts/metrics_to_json.py              Prometheus text to one JSON line
scripts/export_chain.py                 blocks and summary from the JSON-RPC API
scripts/publish_data.sh                 writes results to the data branch
scripts/publish_compat.py               badge and history files
scripts/index_snapshots.py              index of daily summaries
docs/                                   security model and data format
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
