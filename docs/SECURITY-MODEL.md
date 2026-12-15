# Security model

> **Current.** Applies to version 0.3.

This repository builds and runs code from [starkware-libs/starknet-l1](https://github.com/starkware-libs/starknet-l1), which is unaudited and in active development. The workflows are built so that this code can reach nothing of value.

## Where the code runs

| | |
|---|---|
| Machine | A GitHub-hosted runner, created for the job and deleted after it |
| Cumulo infrastructure | None. No server, key, VPN or credential of Cumulo is used or reachable |
| Network | Every devnet process listens on `127.0.0.1` only |
| Secrets | None. The repository defines no secrets and the workflows read none |

## What each job may do

| Workflow | Job | Runs upstream code | Permissions |
|---|---|---|---|
| `compat` | `check` | Yes | `contents: read` |
| `compat` | `publish` | No | `contents: write`, used to push to the `data` branch |
| `devnet-snapshot` | `snapshot` | Yes | `contents: read` |
| `devnet-snapshot` | `publish` | No | `contents: write`, used to push to the `data` branch |
| `dashboard-preview` | `preview` | Yes | `contents: read` |
| `dashboard-preview` | `publish` | No | `contents: write`, used to push to the `data` branch; only for the default settings |

- The top-level `permissions: {}` gives a job nothing it does not ask for.
- Upstream is checked out with `persist-credentials: false`, so the token is not left in its git config.
- The publish jobs read the result as data (JSON and a log tail) and execute nothing from it.
- The two publish jobs share a concurrency group, so they never push at the same time.

## Supply chain

- Every action is pinned by its full commit hash, with the version in a comment.
- Only official `actions/*` actions are used.
- `dashboard-preview` runs Prometheus and Grafana from their official images, pinned by version (`prom/prometheus`, `grafana/grafana`), and Playwright from PyPI, pinned by version, in a virtual environment. Grafana and Prometheus listen on `127.0.0.1` and Grafana gives anonymous visitors read-only access, on a runner nobody else can reach.
- The `dashboard` publish step copies only files that start with the PNG signature, plus two JSON files. The `snapshot` publish step copies only `.json` files into `explorer/`.
- The upstream commit that was built is recorded in every result.

## Repository settings that complete this model

These are set in the repository settings, not in the files:

- Settings → Actions → General → Workflow permissions: **Read repository contents**.
- Settings → Actions → General → Fork pull request workflows: **Require approval for all external contributors**.
- Settings → Branches: protect `main` (pull requests and review).
- No repository or environment secrets.
