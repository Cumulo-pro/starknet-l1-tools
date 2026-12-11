# Explorer data

> **Current.** Applies to version 0.3. Format version 1.

The data behind Cumulo's Starknet L1 explorer. Until the public testnet, it comes from the daily devnet run ([`devnet-snapshot`](../.github/workflows/devnet-snapshot.yml)) and is replaced by each new run. From the testnet on, the same files will come from Cumulo's own node, so a page built on them keeps working.

Base URL today:

```
https://raw.githubusercontent.com/Cumulo-pro/starknet-l1-tools/data/explorer/
```

The files are static JSON. `raw.githubusercontent.com` allows reads from other sites (CORS), but a page should cache them on its own server for a few minutes rather than read GitHub on every visit.

## Conventions

| | |
|---|---|
| Hashes and addresses | `0x` and 64 lowercase hex digits, as the node writes them |
| Amounts, prices and fees | Decimal **strings** (they are 128-bit integers and do not fit a JSON number) |
| Gas, heights, counts | JSON numbers |
| Times | `timestamp`: block time in Unix seconds, from the block. `seen_at`: Unix seconds with milliseconds, when the node's API first showed the block |
| Shards | Files named by the first two hex digits after `0x`, e.g. `tx/a8.json` holds every transaction whose hash starts with `0xa8` |

## Files

| File | Content | Used for |
|---|---|---|
| `status.json` | Source, network, tip, totals, health figures, latest 25 blocks, latest 25 transactions | Home page, header |
| `blocks/<start>.json` | 100 consecutive blocks with all their transactions; `<start>` is a multiple of 100 | Block pages, block lists |
| `block-hash/<xx>.json` | Block hash to height | Search by block hash |
| `tx/<xx>.json` | Transaction hash to `height` and `position` | Transaction pages, search |
| `account/<xx>.json` | Accounts: balance, nonce, totals and the newest 200 entries of history | Account pages, search |
| `reorgs.json` | Reorgs seen during the run, newest first | Reorgs page |
| `health.json` | Interval statistics and histogram, mining, reorgs, producers, arrival times, per-block series, difficulty and hash rate over time | Network health page, charts |

### How a page finds things

| Looking for | Steps |
|---|---|
| Block by height `h` | `blocks/<floor(h / 100) * 100>.json`, then the entry with `height` = `h` |
| Block by hash | `block-hash/<xx>.json` gives the height, then as above |
| Transaction by hash | `tx/<xx>.json` gives `height` and `position`, then the block's chunk, then `transactions[position]` |
| Account | `account/<xx>.json`, key = address. Not there: the account has not appeared in the data |
| Search box | 64 hex digits: try `tx`, then `block-hash`, then `account`. Digits only: a height |

## status.json

| Field | Content |
|---|---|
| `format_version` | `1`. A breaking change raises it |
| `source` | `kind` (`devnet-daily` today), `description`, `upstream_commit`, `run` (duration and target interval), `generated_at` |
| `network` | The node's `spq_getNetwork`: `network_id`, `genesis_hash`, `scheme`, `block_interval_secs`, `funded_accounts`, `api_version`… |
| `tip` | `hash`, `height`, `timestamp`, `next_base_price` |
| `totals` | `blocks`, `transactions`, `transfers`, `accounts`, `volume`, `fees_burned`, `fees_priority` |
| `health` | `interval_secs`, `reorgs`, `producers`, `arrival_secs`, `stale_rate`, `processes_at_top_agree` (same as in `health.json`) |
| `recent_blocks` | Newest first: `hash`, `height`, `timestamp`, `interval_secs`, `tx_count`, `gas`, `base_price`, `fees_burned`, `fees_priority`, `reward_address` |
| `recent_transactions` | Newest first: `hash`, `height`, `timestamp`, `sender`, `transfers` (count), `amount`, `fee_total` |
| `chunk_size` | Blocks per `blocks/` file (100) |

## blocks/&lt;start&gt;.json

`{"from": 100, "to": 199, "blocks": [...]}`, each block:

| Field | Content |
|---|---|
| `hash`, `height`, `parent_hash`, `timestamp`, `tx_list_commitment` | From the node |
| `interval_secs` | Seconds since the parent's timestamp; `null` for blocks 0 and 1 (genesis has a fixed timestamp) |
| `seen_at` | When the node's API first showed the block; `null` if not observed |
| `gas`, `base_price`, `reward_address` | From the node. `reward_address` is the producer's |
| `gas_exact` | `true` when the transactions' gas, computed by the exporter, adds up to `gas` |
| `tx_count`, `transfer_count`, `volume` | Transactions, transfers and amount moved |
| `fees_burned`, `fees_priority` | Base fee burned and priority fees paid to the producer |
| `transactions` | In block order, see below |

Each transaction:

| Field | Content |
|---|---|
| `hash`, `sender`, `nonce`, `price`, `priority`, `transfers` (`recipient`, `amount`), `definition` | From the node |
| `position` | Index in the block |
| `gas` | Computed with the node's gas schedule; checked by `gas_exact` on the block |
| `records_created` | Account records the transaction created |
| `fee_burned`, `fee_priority`, `fee_total` | `gas` × base price; `gas` × the priority fee per gas (the price above the base price, up to `priority`); their sum |
| `amount` | Sum of the transfers |

## account/&lt;xx&gt;.json

`{"<address>": {...}}`, each account:

| Field | Content |
|---|---|
| `balance`, `nonce`, `exists` | From the node, at the tip of the run |
| `first_height`, `last_height` | First and last block where it appears |
| `tx_sent`, `transfers_received` | Counts |
| `sent_amount`, `received_amount`, `fees_paid` | Totals |
| `history` | Newest first, up to 200: `hash`, `height`, `timestamp`, `direction` (`in` or `out`), `amount`, `fee`, `counterparties` |
| `history_total` | Entries before the cap |

## reorgs.json

`{"monitored": true, "reorgs": [...]}`. `monitored` is `false` if the tip monitor did not run. Each reorg:

| Field | Content |
|---|---|
| `detected_at` | Unix seconds |
| `fork_height` | Last height both chains share |
| `old_tip`, `new_tip` | `hash` and `height` |
| `dropped` | The blocks taken out of the main chain (orphaned): `hash`, `height`, `parent_hash`, `timestamp`, `reward_address`, `gas`, `tx_count` |
| `added` | The blocks of the new chain above the fork, same fields |
| `depth` | Number of dropped blocks |

Reorgs are found by polling the tip every half second ([`tip_monitor.py`](../scripts/tip_monitor.py)). One that begins and ends between two polls is not listed, though the node's metrics count it.

## health.json

| Field | Content |
|---|---|
| `interval_secs` | `target`, `mean`, `median`, `p95`, `max`, and `histogram`: blocks with an interval at most `le` seconds, cumulative (`le: null` is all) |
| `mining` | Miners, seals sent and stale, stale rate, hashes, difficulty at the end |
| `reorgs` | `count`, `max_depth`, `blocks_dropped` |
| `producers` | Per `reward_address`: `blocks`, `share`, `last_height` |
| `arrival_secs` | `median` and `p95` of `seen_at` minus `timestamp`: how long after its timestamp a block reached the node the explorer reads |
| `series.blocks` | Per block: `height`, `timestamp`, `interval_secs`, `tx_count`, `gas`, `base_price`, `reward_address` |
| `series.difficulty` | `t` (seconds since the run began) and `hashes`, every 30 seconds |
| `series.hashrate` | `t`, `process` and `hashes_per_sec`, per miner, every 30 seconds |
| `processes_at_top_agree` | Whether the processes at the highest height had the same tip |
| `gas_check` | `blocks` and `mismatches`: blocks whose computed transaction gas does not add up |
