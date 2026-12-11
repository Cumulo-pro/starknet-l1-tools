"""Builds the explorer data of a run from a node's JSON-RPC API. Format: docs/EXPLORER-DATA.md.

    python3 export_explorer.py <api url> <run dir> <upstream commit>

Reads <run dir>/summary.json, network.json, metrics-samples.jsonl and, if the tip monitor ran,
reorgs.jsonl and seen.jsonl. Writes <run dir>/explorer/.

Per-transaction gas is not in the API. It is computed with the node's gas schedule
(ledger_core/src/gas.rs) and checked against each block's gas, which the API gives: a block whose
transactions do not add up to its gas is marked "gas_exact": false. Only the standard library is
used.
"""

import json
import os
import statistics
import sys
import time
import urllib.request

FORMAT_VERSION = 1
CHUNK = 100  # blocks per file
HISTORY_CAP = 200  # newest entries kept per account
RECENT = 25  # blocks and transactions on the home page
BATCH = 50  # the API's batch limit

# Gas schedule of the node (ledger_core/src/gas.rs, transaction.rs) at the commit this repository
# was last checked against. The check against block gas tells when it changes.
SIGNATURE_GAS = 50_000
BALANCE_CHANGE_GAS = 500
BODY_BYTE_GAS = 16
RECORD_CREATE_GAS = 20_000
DEFINITION_BYTE_GAS = 64
MIN_BODY_BYTES = 80
TRANSFER_BYTES = 48

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(url, payload):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    with OPENER.open(request, timeout=60) as response:
        return json.loads(response.read())


def batch(url, method, params_list):
    out = []
    for start in range(0, len(params_list), BATCH):
        part = params_list[start:start + BATCH]
        answers = call(url, [{"jsonrpc": "2.0", "id": i, "method": method, "params": p}
                             for i, p in enumerate(part)])
        by_id = {a["id"]: a for a in answers}
        for i in range(len(part)):
            a = by_id[i]
            if "error" in a:
                raise RuntimeError(f"{method}: {a['error']}")
            out.append(a["result"])
    return out


def definition_bytes(tx):
    d = tx.get("definition")
    return (len(d) - 2) // 2 if d else 0


def tx_gas(tx, created):
    n = len(tx["transfers"])
    dbytes = definition_bytes(tx)
    body = MIN_BODY_BYTES + n * TRANSFER_BYTES + dbytes
    return (SIGNATURE_GAS + (1 + n) * BALANCE_CHANGE_GAS + body * BODY_BYTE_GAS
            + created * RECORD_CREATE_GAS + dbytes * DEFINITION_BYTE_GAS)


def priority_per_gas(price, priority, base):
    above = price - base
    return 0 if above < 0 else min(above, priority)


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def main() -> None:
    url, run_dir, commit = sys.argv[1], sys.argv[2], sys.argv[3]
    out = os.path.join(run_dir, "explorer")
    with open(os.path.join(run_dir, "summary.json")) as f:
        run_summary = json.load(f)
    with open(os.path.join(run_dir, "network.json")) as f:
        network = json.load(f)
    tip = call(url, {"jsonrpc": "2.0", "id": 1, "method": "spq_getTip"})["result"]
    seen_at = {s["hash"]: s["seen_at"] for s in read_jsonl(os.path.join(run_dir, "seen.jsonl"))}

    raw = batch(url, "spq_getBlock", [{"block_id": h, "bodies": True} for h in range(0, tip["height"] + 1)])

    known = set()  # addresses with a record, as far as this run shows
    accounts = {}
    tx_index = {}
    blocks = []
    gas_mismatches = 0
    prev_ts = None
    for block in raw:
        base = int(block["base_price"])
        txs = block.get("transactions") or []
        # Records each transaction creates: recipients never seen before. Genesis-funded
        # accounts are only known once they appear, so the block's gas decides when unsure.
        guesses, seen_here = [], set()
        for tx in txs:
            known.add(tx["sender"])
            created = 0
            for t in tx["transfers"]:
                r = t["recipient"]
                if r not in known and r not in seen_here:
                    created += 1
                    seen_here.add(r)
            guesses.append(created)
        zero = sum(tx_gas(tx, 0) for tx in txs)
        extra = block["gas"] - zero
        if extra % RECORD_CREATE_GAS == 0 and extra // RECORD_CREATE_GAS == sum(guesses):
            created_list, exact = guesses, True
        elif extra == 0:
            created_list, exact = [0] * len(txs), True
        else:
            created_list, exact = guesses, False
            gas_mismatches += 1
        known |= seen_here

        out_txs, burned_total, prio_total, volume, transfers_count = [], 0, 0, 0, 0
        for pos, (tx, created) in enumerate(zip(txs, created_list)):
            gas = tx_gas(tx, created)
            p = priority_per_gas(int(tx["price"]), int(tx["priority"]), base)
            burned, prio = gas * base, gas * p
            amount = sum(int(t["amount"]) for t in tx["transfers"])
            burned_total += burned
            prio_total += prio
            volume += amount
            transfers_count += len(tx["transfers"])
            entry = {
                "hash": tx["hash"], "position": pos, "sender": tx["sender"], "nonce": tx["nonce"],
                "price": tx["price"], "priority": tx["priority"], "gas": gas, "records_created": created,
                "fee_burned": str(burned), "fee_priority": str(prio), "fee_total": str(burned + prio),
                "amount": str(amount), "transfers": tx["transfers"], "definition": tx.get("definition"),
            }
            out_txs.append(entry)
            tx_index[tx["hash"]] = [block["height"], pos]
            for addr, direction, counterparty, value in (
                [(tx["sender"], "out", None, amount)]
                + [(t["recipient"], "in", tx["sender"], int(t["amount"])) for t in tx["transfers"]]
            ):
                acct = accounts.setdefault(addr, {"address": addr, "first_height": block["height"],
                                                  "tx_sent": 0, "transfers_received": 0,
                                                  "sent_amount": 0, "received_amount": 0,
                                                  "fees_paid": 0, "history": []})
                acct["last_height"] = block["height"]
                if direction == "out":
                    acct["tx_sent"] += 1
                    acct["sent_amount"] += value
                    acct["fees_paid"] += burned + prio
                    hist = {"hash": tx["hash"], "height": block["height"], "timestamp": block["timestamp"],
                            "direction": "out", "amount": str(value), "fee": str(burned + prio),
                            "counterparties": [t["recipient"] for t in tx["transfers"]]}
                else:
                    acct["transfers_received"] += 1
                    acct["received_amount"] += value
                    hist = {"hash": tx["hash"], "height": block["height"], "timestamp": block["timestamp"],
                            "direction": "in", "amount": str(value), "fee": "0", "counterparties": [counterparty]}
                acct["history"].append(hist)

        # Genesis carries a fixed timestamp, so block 1 has no meaningful interval.
        interval = None if prev_ts is None or block["height"] <= 1 else block["timestamp"] - prev_ts
        prev_ts = block["timestamp"]
        blocks.append({
            "hash": block["hash"], "height": block["height"], "parent_hash": block["parent_hash"],
            "timestamp": block["timestamp"], "interval_secs": interval,
            "seen_at": seen_at.get(block["hash"]),
            "gas": block["gas"], "gas_exact": exact, "base_price": block["base_price"],
            "reward_address": block["reward_address"], "tx_count": len(txs),
            "transfer_count": transfers_count, "volume": str(volume),
            "fees_burned": str(burned_total), "fees_priority": str(prio_total),
            "tx_list_commitment": block["tx_list_commitment"], "transactions": out_txs,
        })

    # Balances and nonces at the tip, for every account the run touched.
    addresses = sorted(accounts)
    for acct, state in zip((accounts[a] for a in addresses),
                           batch(url, "spq_getAccount", [{"address": a} for a in addresses])):
        acct["balance"], acct["nonce"], acct["exists"] = state["balance"], state["nonce"], state["exists"]

    # ---- files
    if os.path.exists(out):
        for root, _, files in os.walk(out, topdown=False):
            for name in files:
                os.remove(os.path.join(root, name))
    for start in range(0, len(blocks), CHUNK):
        write(f"{out}/blocks/{start}.json", {"from": start, "to": min(start + CHUNK, len(blocks)) - 1,
                                             "blocks": blocks[start:start + CHUNK]})

    shards_tx, shards_block, shards_acct = {}, {}, {}
    for h, (height, pos) in tx_index.items():
        shards_tx.setdefault(h[2:4], {})[h] = {"height": height, "position": pos}
    for b in blocks:
        shards_block.setdefault(b["hash"][2:4], {})[b["hash"]] = b["height"]
    for a, acct in accounts.items():
        acct = dict(acct)
        for k in ("sent_amount", "received_amount", "fees_paid"):
            acct[k] = str(acct[k])
        acct["history_total"] = len(acct["history"])
        acct["history"] = list(reversed(acct["history"]))[:HISTORY_CAP]
        shards_acct.setdefault(a[2:4], {})[a] = acct
    for prefix, content in shards_tx.items():
        write(f"{out}/tx/{prefix}.json", content)
    for prefix, content in shards_block.items():
        write(f"{out}/block-hash/{prefix}.json", content)
    for prefix, content in shards_acct.items():
        write(f"{out}/account/{prefix}.json", content)

    # Reorgs, from the tip monitor.
    reorgs = read_jsonl(os.path.join(run_dir, "reorgs.jsonl"))
    for r in reorgs:
        r["depth"] = len(r["dropped"])
    write(f"{out}/reorgs.json", {"monitored": os.path.exists(os.path.join(run_dir, "reorgs.jsonl")),
                                 "reorgs": list(reversed(reorgs))})

    # Health: per-block series and the run's figures.
    intervals = [b["interval_secs"] for b in blocks if b["interval_secs"] is not None]
    bounds = [1, 2, 5, 10, 15, 20, 30, 60, 120, 300]
    hist = [{"le": le, "blocks": sum(1 for x in intervals if x <= le)} for le in bounds]
    hist.append({"le": None, "blocks": len(intervals)})
    producers = {}
    for b in blocks[1:]:
        p = producers.setdefault(b["reward_address"], {"address": b["reward_address"], "blocks": 0})
        p["blocks"] += 1
        p["last_height"] = b["height"]
    total_produced = max(1, sum(p["blocks"] for p in producers.values()))
    for p in producers.values():
        p["share"] = round(p["blocks"] / total_produced, 4)
    samples = read_jsonl(os.path.join(run_dir, "metrics-samples.jsonl"))
    difficulty, hashrate = [], []
    prev_hashes = {}
    for s in samples:
        m = s["metrics"]
        if s["process"] == "producer-0" and "spq_difficulty_hashes" in m:
            difficulty.append({"t": s["t"], "hashes": m["spq_difficulty_hashes"]})
        if s["process"].startswith("miner") and "spq_miner_hashes_total" in m:
            prev = prev_hashes.get(s["process"])
            if prev:
                dt = s["t"] - prev[0]
                if dt > 0:
                    hashrate.append({"t": s["t"], "process": s["process"],
                                     "hashes_per_sec": round((m["spq_miner_hashes_total"] - prev[1]) / dt)})
            prev_hashes[s["process"]] = (s["t"], m["spq_miner_hashes_total"])
    arrival = [round(seen_at[b["hash"]] - b["timestamp"], 3) for b in blocks[1:] if b["hash"] in seen_at]
    health = {
        "interval_secs": {
            "target": network.get("block_interval_secs"),
            "mean": round(statistics.mean(intervals), 2) if intervals else None,
            "median": statistics.median(intervals) if intervals else None,
            "p95": sorted(intervals)[int(len(intervals) * 0.95)] if intervals else None,
            "max": max(intervals) if intervals else None,
            "histogram": hist,
        },
        "mining": run_summary.get("mining"),
        "reorgs": {"count": len(reorgs), "max_depth": max((r["depth"] for r in reorgs), default=0),
                   "blocks_dropped": sum(r["depth"] for r in reorgs)},
        "producers": sorted(producers.values(), key=lambda p: -p["blocks"]),
        "arrival_secs": {
            "note": "Seconds from a block's timestamp to the moment the API of the node the explorer reads first showed it.",
            "median": statistics.median(arrival) if arrival else None,
            "p95": sorted(arrival)[int(len(arrival) * 0.95)] if arrival else None,
        },
        "series": {
            "blocks": [{"height": b["height"], "timestamp": b["timestamp"], "interval_secs": b["interval_secs"],
                        "tx_count": b["tx_count"], "gas": b["gas"], "base_price": b["base_price"],
                        "reward_address": b["reward_address"]} for b in blocks],
            "difficulty": difficulty,
            "hashrate": hashrate,
        },
        "processes_at_top_agree": run_summary.get("processes_at_top_agree"),
        "gas_check": {"blocks": len(blocks), "mismatches": gas_mismatches},
    }
    write(f"{out}/health.json", health)

    # Home page: everything it shows in one file.
    totals = {
        "blocks": len(blocks), "transactions": len(tx_index),
        "transfers": sum(b["transfer_count"] for b in blocks),
        "accounts": len(accounts),
        "volume": str(sum(int(b["volume"]) for b in blocks)),
        "fees_burned": str(sum(int(b["fees_burned"]) for b in blocks)),
        "fees_priority": str(sum(int(b["fees_priority"]) for b in blocks)),
    }
    recent_txs = []
    for b in reversed(blocks):
        for t in reversed(b["transactions"]):
            recent_txs.append({"hash": t["hash"], "height": b["height"], "timestamp": b["timestamp"],
                               "sender": t["sender"], "transfers": len(t["transfers"]),
                               "amount": t["amount"], "fee_total": t["fee_total"]})
            if len(recent_txs) >= RECENT:
                break
        if len(recent_txs) >= RECENT:
            break
    status = {
        "format_version": FORMAT_VERSION,
        "source": {"kind": "devnet-daily",
                   "description": "A one-hour devnet run on a GitHub runner by Cumulo's starknet-l1-tools. Not a public network.",
                   "upstream_commit": commit, "run": run_summary.get("run"),
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        "network": network,
        "tip": {"hash": tip["hash"], "height": tip["height"], "timestamp": tip["timestamp"],
                "next_base_price": tip.get("next_base_price")},
        "totals": totals,
        "health": {k: health[k] for k in ("interval_secs", "reorgs", "producers", "arrival_secs", "processes_at_top_agree")}
                  | {"stale_rate": (run_summary.get("mining") or {}).get("stale_rate")},
        "recent_blocks": [{k: b[k] for k in ("hash", "height", "timestamp", "interval_secs", "tx_count", "gas",
                                             "base_price", "fees_burned", "fees_priority", "reward_address")}
                          for b in reversed(blocks[-RECENT:])],
        "recent_transactions": recent_txs,
        "chunk_size": CHUNK,
    }
    write(f"{out}/status.json", status)
    print(f"explorer: {len(blocks)} blocks, {len(tx_index)} txs, {len(accounts)} accounts, "
          f"{len(reorgs)} reorgs, gas mismatches {gas_mismatches}")


if __name__ == "__main__":
    main()
