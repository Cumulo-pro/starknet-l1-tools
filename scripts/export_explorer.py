"""Builds the explorer data of a run from a node's JSON-RPC API. Format: docs/EXPLORER-DATA.md.

    python3 export_explorer.py <api url> <run dir> <upstream commit>

Reads <run dir>/summary.json, network.json, metrics-samples.jsonl and, if the tip monitor ran,
reorgs.jsonl and seen.jsonl. Writes <run dir>/explorer/.

Per-transaction gas is not in the API. It is computed with the node's gas schedule
(ledger_core/src/gas.rs) and checked against each block's gas, which the API gives and which is
the sum of its transactions' gas: a block whose transactions do not add up to it is marked
"gas_exact": false. A config change's gas depends on the change, which the API does not show, so
it is what is left of the block's gas; with two or more in one block they share it and the block
is not exact.

Transfers either pay in their block or wait (an account with a transfer delay): a delayed transfer
pays its fee in the block that includes it and moves its amounts in the block whose release phase
releases it, unless it is dropped. The volume of a block is what moved in it. Only the standard
library is used.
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

# Gas schedule of the node (ledger_core/src/gas.rs and transaction_kinds.rs) at the commit this
# repository was last checked against. The check against block gas tells when it changes.
SIGNATURE_GAS = 50_000
BALANCE_CHANGE_GAS = 500
BODY_BYTE_GAS = 16
RECORD_CREATE_GAS = 20_000
DEFINITION_BYTE_GAS = 64
DELAYED_ROW_GAS = 20_000
# An action body: version 1, network 8, sender 32, nonce 8, price 16, priority 16, signer set 1,
# declaration flag 1, action tag 1.
ACTION_BODY_FIXED_BYTES = 84
SALT_BYTES = 32  # a declaration is the definition and a salt
TRANSFER_BYTES = 48
ALERT_PAYLOAD_BYTES = 1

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


def tx_gas(tx, signatures, created):
    """Gas of a transfers or alert action (gas.rs, action_gas); None for a config change.

    signatures: required signatures (the owner's threshold, plus the guardian's when it signs).
    created: records the transaction creates (paid) or pays for (delayed).
    """
    action = tx.get("action", "transfers")
    if action == "change_definition":
        return None
    dbytes = definition_bytes(tx)
    declared = dbytes + SALT_BYTES if dbytes else 0
    n = len(tx["transfers"])
    payload = 4 + n * TRANSFER_BYTES if action == "transfers" else ALERT_PAYLOAD_BYTES
    body = ACTION_BODY_FIXED_BYTES + declared + payload
    gas = signatures * SIGNATURE_GAS + body * BODY_BYTE_GAS + BALANCE_CHANGE_GAS + dbytes * DEFINITION_BYTE_GAS
    if action == "transfers":
        gas += n * BALANCE_CHANGE_GAS + created * RECORD_CREATE_GAS
        if tx.get("effect") == "delayed":
            gas += DELAYED_ROW_GAS
    return gas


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


def threshold_of(state):
    in_force = ((state or {}).get("config") or {}).get("in_force") or {}
    return in_force.get("threshold") or 1


def config_summary(state):
    config = state.get("config")
    if not config:
        return None
    in_force = config.get("in_force") or {}
    pending = config.get("pending_change")
    return {
        "keys": len(in_force.get("key_hashes") or []),
        "threshold": in_force.get("threshold"),
        "transfer_delay_seconds": in_force.get("transfer_delay_seconds"),
        "owner_delay_seconds": in_force.get("owner_delay_seconds"),
        "recovery_delay_seconds": in_force.get("recovery_delay_seconds"),
        "guardian": in_force.get("guardian"),
        "watchtowers": in_force.get("watchtowers") or [],
        "cancel_count": config.get("cancel_count", 0),
        "pending_change": None if not pending else {
            "signer_set": pending.get("signer_set"), "requested_at": pending.get("requested_at"),
            "own_due_time": pending.get("own_due_time")},
        "transfers_blocked": config.get("transfers_blocked", False),
    }


def new_account(addr, height):
    return {"address": addr, "first_height": height, "last_height": height, "tx_sent": 0,
            "transfers_received": 0, "sent_amount": 0, "received_amount": 0, "fees_paid": 0,
            "history": []}


def main() -> None:
    url, run_dir, commit = sys.argv[1], sys.argv[2], sys.argv[3]
    out = os.path.join(run_dir, "explorer")
    with open(os.path.join(run_dir, "summary.json")) as f:
        run_summary = json.load(f)
    with open(os.path.join(run_dir, "network.json")) as f:
        network = json.load(f)
    tip = call(url, {"jsonrpc": "2.0", "id": 1, "method": "spq_getTip"})["result"]
    seen_at = {s["hash"]: s["seen_at"] for s in read_jsonl(os.path.join(run_dir, "seen.jsonl"))}

    raw = batch(url, "spq_getBlock", [{"block_id": h, "bodies": True, "releases": True}
                                      for h in range(0, tip["height"] + 1)])

    # Every account the run touched, and the guardians of those with one, read at the tip: the
    # balance, the nonce and the config, whose thresholds give the signatures each action needs.
    touched = set()
    for block in raw:
        for tx in block.get("transactions") or []:
            touched.add(tx["sender"])
            touched.update(t["recipient"] for t in tx["transfers"])
    states = dict(zip(sorted(touched), batch(url, "spq_getAccount", [{"address": a} for a in sorted(touched)])))
    guardians = {((s.get("config") or {}).get("in_force") or {}).get("guardian") for s in states.values()}
    missing = sorted(g for g in guardians if g and g not in states)
    states.update(zip(missing, batch(url, "spq_getAccount", [{"address": a} for a in missing])))

    def signatures(tx, keys):
        owner_signed = keys.get("owner") is not None if keys else True
        guardian_signed = keys.get("guardian") is not None if keys else False
        state = states.get(tx["sender"])
        n = threshold_of(state) if owner_signed else 0
        if guardian_signed:
            guardian = ((state or {}).get("config") or {}).get("in_force", {}).get("guardian")
            n += threshold_of(states.get(guardian))
        return n

    known = set()  # addresses with a record, as far as this run shows
    accounts = {}
    tx_index = {}
    delayed = {}  # hash of a delayed transfer's request -> its tx entry
    blocks = []
    gas_mismatches = 0
    prev_ts = None
    actions = {"transfers": 0, "change_definition": 0, "alert": 0}

    def account(addr, height):
        acct = accounts.setdefault(addr, new_account(addr, height))
        acct["last_height"] = height
        return acct

    for block in raw:
        base = int(block["base_price"])
        height = block["height"]
        txs = block.get("transactions") or []
        key_hashes = block.get("tx_key_hashes") or [None] * len(txs)

        # The release phase runs before the block's transactions.
        releases, released_volume = [], 0
        for rel in block.get("releases") or []:
            entry = {"hash": rel["hash"], "sender": rel["sender"], "outcome": rel["outcome"],
                     "reason": rel.get("reason"), "release_time": rel.get("release_time"), "amount": None}
            req = delayed.get(rel["hash"])
            if req is not None:
                entry["amount"] = req["amount"]
                state = req["delayed"]
                if rel["outcome"] == "released":
                    state.update(state="released", height=height)
                    value = int(req["amount"])
                    released_volume += value
                    sender = account(req["sender"], height)
                    sender["sent_amount"] += value
                    for t in req["transfers"]:
                        acct = account(t["recipient"], height)
                        acct["transfers_received"] += 1
                        acct["received_amount"] += int(t["amount"])
                        acct["history"].append({"hash": req["hash"], "height": height,
                                                "timestamp": block["timestamp"], "direction": "in",
                                                "amount": t["amount"], "fee": "0",
                                                "counterparties": [req["sender"]], "kind": "release"})
                        known.add(t["recipient"])
                elif rel["outcome"] == "rescheduled":
                    state["release_time"] = rel.get("release_time")
                    state["rescheduled"] = state.get("rescheduled", 0) + 1
                elif rel["outcome"] == "dropped":
                    state.update(state="dropped", reason=rel.get("reason"), height=height)
            releases.append(entry)

        # Records each transaction creates (paid) or pays for (delayed): recipients never seen
        # before. Genesis-funded accounts are only known once they appear, so the block's gas
        # decides when unsure.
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
        sigs = [signatures(tx, keys) for tx, keys in zip(txs, key_hashes)]
        unknown = [i for i, tx in enumerate(txs) if tx.get("action", "transfers") == "change_definition"]
        known_ids = [i for i in range(len(txs)) if i not in unknown]
        zero = sum(tx_gas(txs[i], sigs[i], 0) for i in known_ids)
        with_guesses = sum(tx_gas(txs[i], sigs[i], guesses[i]) for i in known_ids)
        created_list = list(guesses)
        if not unknown:
            extra = block["gas"] - zero
            if extra % RECORD_CREATE_GAS == 0 and extra // RECORD_CREATE_GAS == sum(guesses):
                exact = True
            elif extra == 0:
                created_list, exact = [0] * len(txs), True
            else:
                exact = False
            residual_each = None
        else:
            left = block["gas"] - with_guesses
            exact = len(unknown) == 1 and left > 0
            residual_each = left // len(unknown) if left > 0 else 0
        if not exact:
            gas_mismatches += 1
        known |= seen_here

        out_txs, burned_total, prio_total, paid_volume, queued_volume, transfers_count = [], 0, 0, 0, 0, 0
        for pos, (tx, created) in enumerate(zip(txs, created_list)):
            action = tx.get("action", "transfers")
            actions[action] = actions.get(action, 0) + 1
            gas = residual_each if pos in unknown else tx_gas(tx, sigs[pos], created)
            p = priority_per_gas(int(tx["price"]), int(tx["priority"]), base)
            burned, prio = gas * base, gas * p
            amount = sum(int(t["amount"]) for t in tx["transfers"])
            effect = tx.get("effect") or ("paid" if action == "transfers" and "action" not in tx else None)
            burned_total += burned
            prio_total += prio
            transfers_count += len(tx["transfers"])
            keys = key_hashes[pos] or {}
            entry = {
                "hash": tx["hash"], "position": pos, "sender": tx["sender"], "nonce": tx["nonce"],
                "price": tx["price"], "priority": tx["priority"], "gas": gas, "records_created": created,
                "fee_burned": str(burned), "fee_priority": str(prio), "fee_total": str(burned + prio),
                "amount": str(amount), "transfers": tx["transfers"], "definition": tx.get("definition"),
                "action": action, "effect": effect, "release_time": tx.get("release_time"),
                "signed_by": {"owner": keys.get("owner") is not None if keys else True,
                              "guardian": keys.get("guardian") is not None},
                "gas_derived": pos in unknown,
            }
            if effect == "delayed":
                entry["delayed"] = {"state": "waiting", "reason": None,
                                    "release_time": tx.get("release_time"), "height": None}
                delayed[tx["hash"]] = entry
                queued_volume += amount
            elif effect == "paid":
                paid_volume += amount
            out_txs.append(entry)
            tx_index[tx["hash"]] = [height, pos]

            sender = account(tx["sender"], height)
            sender["tx_sent"] += 1
            sender["fees_paid"] += burned + prio
            hist = {"hash": tx["hash"], "height": height, "timestamp": block["timestamp"],
                    "direction": "out", "amount": str(amount), "fee": str(burned + prio),
                    "counterparties": [t["recipient"] for t in tx["transfers"]], "action": action,
                    "effect": effect}
            if effect == "delayed":
                hist["delayed"] = entry["delayed"]  # the same object: it ends in its final state
            sender["history"].append(hist)
            if effect == "paid":
                sender["sent_amount"] += amount
                for t in tx["transfers"]:
                    acct = account(t["recipient"], height)
                    acct["transfers_received"] += 1
                    acct["received_amount"] += int(t["amount"])
                    acct["history"].append({"hash": tx["hash"], "height": height, "timestamp": block["timestamp"],
                                            "direction": "in", "amount": t["amount"], "fee": "0",
                                            "counterparties": [tx["sender"]]})
            else:
                for t in tx["transfers"]:
                    account(t["recipient"], height)

        # Genesis carries a fixed timestamp, so block 1 has no meaningful interval.
        interval = None if prev_ts is None or height <= 1 else block["timestamp"] - prev_ts
        prev_ts = block["timestamp"]
        blocks.append({
            "hash": block["hash"], "height": height, "parent_hash": block["parent_hash"],
            "timestamp": block["timestamp"], "interval_secs": interval,
            "seen_at": seen_at.get(block["hash"]),
            "gas": block["gas"], "gas_exact": exact, "base_price": block["base_price"],
            "reward_address": block["reward_address"], "tx_count": len(txs),
            "transfer_count": transfers_count, "volume": str(paid_volume + released_volume),
            "queued_volume": str(queued_volume), "released_volume": str(released_volume),
            "fees_burned": str(burned_total), "fees_priority": str(prio_total),
            "tx_list_commitment": block["tx_list_commitment"],
            "release_commitment": block.get("release_commitment"),
            "releases": releases, "transactions": out_txs,
        })

    # Balances, nonces and configs at the tip, for every account the run touched.
    for addr, acct in accounts.items():
        state = states.get(addr)
        if state is None:
            state = call(url, {"jsonrpc": "2.0", "id": 1, "method": "spq_getAccount",
                               "params": {"address": addr}})["result"]
        acct["balance"], acct["nonce"], acct["exists"] = state["balance"], state["nonce"], state["exists"]
        acct["config"] = config_summary(state)
        acct["alert"] = state.get("alert")
        acct["delayed_waiting"] = sum(1 for d in delayed.values()
                                      if d["sender"] == addr and d["delayed"]["state"] == "waiting")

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
        "actions": actions,
        "delayed": {state: sum(1 for d in delayed.values() if d["delayed"]["state"] == state)
                    for state in ("waiting", "released", "dropped")}
                   | {"requested": len(delayed),
                      "queued_volume": str(sum(int(d["amount"]) for d in delayed.values()
                                               if d["delayed"]["state"] == "waiting"))},
    }
    recent_txs = []
    for b in reversed(blocks):
        for t in reversed(b["transactions"]):
            recent_txs.append({"hash": t["hash"], "height": b["height"], "timestamp": b["timestamp"],
                               "sender": t["sender"], "transfers": len(t["transfers"]),
                               "amount": t["amount"], "fee_total": t["fee_total"],
                               "action": t["action"], "effect": t["effect"]})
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
