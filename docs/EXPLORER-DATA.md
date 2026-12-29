# Explorer data

> **Current.** Applies to version 0.8. Format version 1. The node renamed much of its API in December 2026; these files keep their names, and what changed is marked "since 0.6".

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
| `source` | `kind` (`devnet-daily` today), `description`, `upstream_commit`, `upstream_skipped` (since 0.8: a newer commit that failed at the start, so the run uses the last one that worked; `null` normally), `run` (duration and target interval), `generated_at` |
| `network` | The node's `spq_getNetwork`: `chain_id` (the network's name, since 0.8), `network_id` (a number until 0.7, the same name as `chain_id` since), `genesis_hash`, `schemes` (names since 0.6, wire IDs before; since 0.8.1 filled in here when the node does not list them, because it accepts all four), `tx_versions`, `block_interval_seconds` (also as `block_interval_secs`), `funded_accounts`, `api_version`… The exporter adds `scheme`, the names of the schemes |
| `tip` | `hash`, `height`, `timestamp`, `next_base_price` (`null` since 0.7) |
| `fee_model` | Since 0.7, `first_price`: a transaction pays `gas` × its price, all of it to the producer. Absent before, when the base price was burned and a priority fee paid on top |
| `totals` | `blocks`, `transactions`, `transfers`, `accounts`, `volume`, `fees_burned`, `fees_priority`; `actions` (transactions by `action`); `delayed`: `requested`, `waiting`, `released`, `dropped` and `queued_volume` (still waiting at the end of the run) |
| `health` | `interval_secs`, `reorgs`, `producers`, `arrival_secs`, `stale_rate`, `processes_at_top_agree` (same as in `health.json`) |
| `recent_blocks` | Newest first: `hash`, `height`, `timestamp`, `interval_secs`, `tx_count`, `gas`, `base_price`, `fees_burned`, `fees_priority`, `reward_address` |
| `recent_transactions` | Newest first: `hash`, `height`, `timestamp`, `sender`, `transfers` (count), `amount`, `fee_total`, `action`, `effect` |
| `chunk_size` | Blocks per `blocks/` file (100) |

## blocks/&lt;start&gt;.json

`{"from": 100, "to": 199, "blocks": [...]}`, each block:

| Field | Content |
|---|---|
| `hash`, `height`, `parent_hash`, `timestamp`, `tx_list_commitment`, `release_commitment` | From the node |
| `interval_secs` | Seconds since the parent's timestamp; `null` for blocks 0 and 1 (genesis has a fixed timestamp until 0.7, and the time the run started since) |
| `seen_at` | When the node's API first showed the block; `null` if not observed |
| `gas`, `base_price`, `reward_address` | From the node. `base_price` is `null` since 0.7. `reward_address` is the producer's |
| `gas_exact` | `true` when the transactions' gas, computed by the exporter, adds up to `gas` |
| `tx_count`, `transfer_count` | Transactions and transfers |
| `volume` | Amount moved in the block: transfers paid in it and delayed transfers it released |
| `released_volume`, `queued_volume` | Amount released from earlier requests; amount requested here that waits |
| `releases` | What the block's release phase did, before its transactions: `hash` (of the request), `sender`, `outcome` (`released` or `dropped`; until 0.5 also `rescheduled`), `reason` (`canceled` or `insufficient_funds` when dropped), `release_time` (`null` since 0.6), `amount` |
| `fees_burned`, `fees_priority` | Fees burned and fees paid to the producer. Since 0.7 nothing is burned: `fees_burned` is `0` and `fees_priority` is the whole fee |
| `transactions` | In block order, see below |

Each transaction:

| Field | Content |
|---|---|
| `hash`, `sender`, `nonce`, `price`, `priority`, `transfers` (`recipient`, `amount`), `metadata` | From the node. `priority` is `null` since 0.7. `metadata` is 32 bytes as hex that the sender may attach, `null` for none |
| `definition` | For a config change since version 0.6, the config it proposes: `keys`, `transfer_rules` and `change_rules` (each with `owner_signatures`, `guardian`, `delay_seconds`), `guardian` and `watchtowers`. `null` for every other transaction, and for every transaction from 0.5 until this change |
| `action` | `transfers`, `change_definition` (a config change, the node's `change_policy`) or `alert` (raised by a watchtower). Only `transfers` has transfers |
| `effect` | For transfers: `paid` in this block, or `delayed` (the sender's transfers wait); `null` for other actions |
| `release_time` | For a delayed transfer, its last release time (until 0.5, the one the block queued it with) |
| `delayed` | For a delayed transfer, where it ended up in the run: `state` (`waiting`, `released` or `dropped`), `reason`, `release_time` (the latest), `height` (the block that released or dropped it), `rescheduled` (until 0.5: times an alert moved it) |
| `signed_by` | `owner` and `guardian`: whose keys signed. The guardian alone signs a recovery |
| `position` | Index in the block |
| `gas` | Computed with the node's gas schedule; checked by `gas_exact` on the block |
| `gas_derived` | Always `false` since 0.6. Until 0.5, `true` for a config change, whose gas was what the rest of the block left |
| `records_created` | Account records the transaction created, or for a delayed transfer paid for |
| `fee_burned`, `fee_priority`, `fee_total` | `gas` × base price; `gas` × the priority fee per gas (the price above the base price, up to `priority`); their sum. Since 0.7, `0`, `gas` × `price` and the same |
| `amount` | Sum of the transfers. For a delayed transfer, the amount requested: it moves when the transfer is released |

## account/&lt;xx&gt;.json

`{"<address>": {...}}`, each account:

| Field | Content |
|---|---|
| `balance`, `nonce`, `exists` | From the node, at the tip of the run |
| `first_height`, `last_height` | First and last block where it appears |
| `tx_sent`, `transfers_received` | Counts |
| `config` | The config (the node's policy) in force at the tip, `null` for an account that never changed the initial one: `transfer_rules` and `change_rules` (since 0.6; each rule has `owner_signatures`, `guardian` and `delay_seconds`), `keys`, and from the first rules `threshold`, `transfer_delay_seconds`, `owner_delay_seconds`, `recovery_delay_seconds`, `guardian`, `watchtowers`, `pending_change`; `cancel_count` and `transfers_blocked` are always `0` and `false` since 0.6 |
| `alert` | The active alert of a watchtower account: `level_seconds` and `raised_at`; `null` without one. Until 0.5, the last alert: `level`, `raised_at`, `expires_at` |
| `delayed_waiting` | Its delayed transfers still waiting at the end of the run |
| `sent_amount`, `received_amount`, `fees_paid` | Totals of what moved: a delayed transfer counts when it is released, a dropped one never |
| `history` | Newest first, up to 200: `hash`, `height`, `timestamp`, `direction` (`in` or `out`), `amount`, `fee`, `counterparties`. Sent entries add `action`, `effect` and, for a delayed transfer, `delayed` as on the transaction. A received entry with `kind: "release"` is a delayed transfer released in that block |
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
| `mining` | Miners, seals sent and stale, stale rate, hashes, difficulty at the end. A seal is a proof a miner handed in: sent when the producer accepted it, stale when it refused it |
| `reorgs` | `count`, `max_depth`, `blocks_dropped` |
| `producers` | Per `reward_address`: `blocks`, `share`, `last_height` |
| `arrival_secs` | `median` and `p95` of `seen_at` minus `timestamp`: mostly mining time, because the node stamps a block when it builds the candidate, before it is mined. It does not measure propagation: every node of the devnet runs on one machine |
| `series.blocks` | Per block: `height`, `timestamp`, `interval_secs`, `tx_count`, `gas`, `base_price`, `reward_address` |
| `series.difficulty` | `t` (seconds since the run began) and `hashes`, every 30 seconds |
| `series.hashrate` | `t`, `process` and `hashes_per_sec`, per miner, every 30 seconds |
| `processes_at_top_agree` | Whether the processes at the highest height had the same tip |
| `gas_check` | `blocks` and `mismatches`: blocks whose computed transaction gas does not add up |
