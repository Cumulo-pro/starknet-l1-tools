"""Builds the explorer data of a run from a node's JSON-RPC API. Format: docs/EXPLORER-DATA.md.

    python3 export_explorer.py <api url> <run dir> <upstream commit>

Reads <run dir>/summary.json, network.json, metrics-samples.jsonl and, if the tip monitor ran,
reorgs.jsonl and seen.jsonl. Writes <run dir>/explorer/.

Per-transaction gas is not in the API. It is computed with the node's gas schedule
(starknet-pq-ledger-core/src/inclusion_gas.rs) and checked against each block's gas, which the API gives and which is
the sum of its transactions' gas: a block whose transactions do not add up to it is marked
"gas_exact": false.

The files keep the names they had before the node renamed its own (docs/EXPLORER-DATA.md lists
them): "transfers" and "change_definition" are the node's "transfer" and "change_policy", and an
account's "config" is its policy.

A transaction pays its gas at the price it names, all of it to the producer. Until version 0.6 a
base price was burned and a priority fee paid on top, so the files still have "fees_burned" (now
always zero) beside "fees_priority" (now the whole fee), and "base_price" and "priority" are null.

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
FEE_MODEL = "first_price"  # the whole fee goes to the producer; absent from the data until 0.6
CHUNK = 100  # blocks per file
HISTORY_CAP = 200  # newest entries kept per account
RECENT = 25  # blocks and transactions on the home page
BATCH = 50  # the API's batch limit

# Gas schedule of the node (starknet-pq-ledger-core/src/inclusion_gas.rs, authorization.rs and
# transaction.rs) at the commit this repository was last checked against. The check against block
# gas tells when it changes.
BODY_BYTE_GAS = 16
SIGNATURE_BYTE_GAS = 2
SENDER_UPDATE_GAS = 1_000
POLICY_READ_GAS = 500  # the sender's policy, and the guardian's if it signs
WATCHER_READ_GAS = 4_000
CREDIT_GAS = 1_000
RECORD_CREATE_GAS = 1_000_000
QUEUE_REQUEST_GAS = 50_000
QUEUE_RECIPIENT_GAS = 35_000
FIRST_POLICY_GAS = 1_000_000
REPLACED_POLICY_BYTE_GAS = 256
NEW_POLICY_BYTE_GAS = 2_048
ALERT_GAS = 5_000
# Per scheme: the gas of verifying a signature, and the signature's bytes.
SCHEME_GAS = {"slh_blake2s_128s": (40_000, 7_856), "slh_dsa_sha2_128s": (50_000, 7_856),
              "slh_blake2s_128f": (110_000, 17_088), "slh_dsa_sha2_128f": (135_000, 17_088)}
PUBLIC_KEY_BYTES = 33  # with the scheme's tag
ROLE_COUNT_BYTES = 2  # how many keys of the sender and of the guardian signed
# A body: version 1, sender 32, nonce 8, price 16, action tag 1; then the payload;
# then the metadata flag 1.
BODY_FIXED_BYTES = 59
METADATA_BYTES = 32
TRIPLET_INDEX_BYTES = 1
TRANSFERS_COUNT_BYTES = 1
TRANSFER_BYTES = 48
ALERT_PAYLOAD_BYTES = 1
DIGEST_BYTES = 32
AMOUNT_BYTES = 16

# The node's names of the actions, and the names these files have used since version 0.4.
ACTIONS = {"transfer": "transfers", "change_policy": "change_definition", "alert": "alert"}
# The node's delay levels, 0 to 11, in seconds (starknet-pq-ledger-core/src/delay.rs).
DELAYS = (0, 600, 1_800, 7_200, 21_600, 86_400, 172_800, 345_600, 604_800, 1_209_600, 2_419_200, 4_838_400)
TWO_WEEKS = 1_209_600
# The rule of an account that never changed its policy: its one key, at once.
INITIAL_RULES = [{"guardian_required": False, "owner_threshold": 1, "delay_level": 0}]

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
        answers = call(url, [{"jsonrpc": "2.0", "id": i, "method": method} | ({"params": p} if p else {})
                             for i, p in enumerate(part)])
        by_id = {a["id"]: a for a in answers}
        for i in range(len(part)):
            a = by_id[i]
            if "error" in a:
                raise RuntimeError(f"{method}: {a['error']}")
            out.append(a["result"])
    return out


def policy_bytes(policy):
    """Bytes of an encoded policy (account_policy.rs, encoded_len)."""
    slots = sum(1 for key in policy["keys"] for slot in key if slot is not None)
    rows = len(policy["transfer_triplets"]) + len(policy["change_policy_triplets"])
    addresses = (policy["guardian"] is not None) + len(policy["watchers"])
    thresholds = (policy["threshold_as_guardian"] is not None) + (policy["threshold_as_watcher"] is not None)
    return (7 + AMOUNT_BYTES + len(policy["keys"]) + slots * (1 + DIGEST_BYTES) + rows * 3
            + addresses * DIGEST_BYTES + thresholds)


class Policies:
    """The policy of every account as the run goes on, which the gas of a transaction depends on.

    An account's first change applies at once. Later ones wait the delay of their rule and apply by
    themselves (account_policy_state.rs). Watchtower alerts, which can lengthen that wait, are not
    followed: the check against the block's gas tells if one mattered.
    """

    def __init__(self):
        self.stored, self.pending = {}, {}  # pending: address -> (policy, requested at, delay)

    def in_force(self, address, now):
        pending = self.pending.get(address)
        if pending and now >= pending[1] + pending[2]:
            return pending[0]
        return self.stored.get(address)

    def history_read(self, address, now):
        """The watchers whose past alerts the node reads to tell if a change is due."""
        pending = self.pending.get(address)
        if pending and pending[2] < TWO_WEEKS and now < pending[1] + TWO_WEEKS:
            return set(self.stored[address]["watchers"])
        return set()

    def change(self, address, policy, rule, now):
        active = self.in_force(address, now)
        self.pending.pop(address, None)
        delay = DELAYS[active["change_policy_triplets"][rule]["delay_level"]] if active else 0
        if delay:
            self.stored[address], self.pending[address] = active, (policy, now, delay)
        else:
            self.stored[address] = policy


def state_gas(tx, policies, now):
    """The part of a transaction's gas that depends on its sender's policy and its watchers."""
    active, watchers, gas = policies.in_force(tx["sender"], now), policies.history_read(tx["sender"], now), 0
    if tx["action"] != "alert" and active:
        watchers |= set(active["watchers"])
        if tx["signed_by"]["guardian"] and active["guardian"]:
            watchers |= policies.history_read(active["guardian"], now)
    if tx["action"] == "change_definition":
        size = policy_bytes(tx["proposed_policy"])
        if active is None:
            gas = FIRST_POLICY_GAS + size * NEW_POLICY_BYTE_GAS
        else:
            replaced = min(size, policy_bytes(active))
            gas = replaced * REPLACED_POLICY_BYTE_GAS + (size - replaced) * NEW_POLICY_BYTE_GAS
    return gas + len(watchers) * WATCHER_READ_GAS


def tx_gas(tx, created):
    """Gas of a transaction (inclusion_gas.rs, calculate).

    created: records the transaction creates (paid) or pays for (delayed).
    """
    n, effect_gas = len(tx["transfers"]), tx["state_gas"]
    if tx["action"] == "transfers":
        payload = TRIPLET_INDEX_BYTES + TRANSFERS_COUNT_BYTES + n * TRANSFER_BYTES
        effect_gas += n * CREDIT_GAS + created * RECORD_CREATE_GAS
        if tx["effect"] == "delayed":
            effect_gas += QUEUE_REQUEST_GAS + n * QUEUE_RECIPIENT_GAS
    elif tx["action"] == "change_definition":
        payload = TRIPLET_INDEX_BYTES + policy_bytes(tx["proposed_policy"])
    else:
        payload = ALERT_PAYLOAD_BYTES
        effect_gas += ALERT_GAS
    body = BODY_FIXED_BYTES + payload + (METADATA_BYTES if tx["metadata"] else 0)
    signatures = sum(verify + PUBLIC_KEY_BYTES * BODY_BYTE_GAS + size * SIGNATURE_BYTE_GAS
                     for verify, size in (SCHEME_GAS[scheme] for scheme in tx["schemes"]))
    policies_read = 2 if tx["signed_by"]["guardian"] else 1
    return (signatures + (body + ROLE_COUNT_BYTES) * BODY_BYTE_GAS + SENDER_UPDATE_GAS
            + policies_read * POLICY_READ_GAS + effect_gas)


def read_tx(entry):
    """A block's entry, flat and with numbers where the node writes strings that fit one."""
    body = entry["body"]
    if body is None:
        raise RuntimeError(f"the node does not hold the body of {entry['tx_hash']}")
    if body["action"] not in ACTIONS:
        raise RuntimeError(f"unknown action {body['action']!r}")
    owner, guardian = entry["sender_signers"], entry["guardian_signers"]
    return {"hash": entry["tx_hash"], "sender": body["sender"], "nonce": int(body["nonce"]),
            "price": body["price"], "action": ACTIONS[body["action"]],
            "transfers": body.get("transfers") or [], "proposed_policy": body.get("proposed_policy"),
            "triplet_index": body.get("triplet_index"), "metadata": body["metadata"], "effect": entry.get("effect"),
            "schemes": [key["scheme"] for key in owner + guardian],
            "signed_by": {"owner": bool(owner), "guardian": bool(guardian)}}


def read_block(block):
    return block | {"height": int(block["height"]), "timestamp": int(block["timestamp"]),
                    "gas": int(block["gas_used"]), "txs": [read_tx(e) for e in block["tx_entries"]]}


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def policy_rules(policy):
    """A policy as the explorer shows it: key count, rules, guardian and watchtowers."""
    def rules(rows):
        return [{"owner_signatures": r["owner_threshold"], "guardian": r["guardian_required"],
                 "delay_seconds": DELAYS[r["delay_level"]]} for r in rows]

    return {"keys": len(policy["keys"]), "transfer_rules": rules(policy["transfer_triplets"]),
            "change_rules": rules(policy["change_policy_triplets"]),
            "guardian": policy["guardian"], "watchtowers": policy["watchers"]}


def config_summary(state):
    """The account's policy, or None while it has the initial one and no change pending."""
    policy, pending = state["policy_state"]["in_force"], state["policy_state"]["pending_change"]
    if policy is None and pending is None:
        return None
    policy = policy or {"keys": [None], "transfer_triplets": INITIAL_RULES,
                        "change_policy_triplets": INITIAL_RULES, "guardian": None, "watchers": []}
    rules = policy_rules(policy)
    transfers, changes = rules["transfer_rules"], rules["change_rules"]
    owner_alone = [r["delay_seconds"] for r in changes if not r["guardian"]]
    guardian_alone = [r["delay_seconds"] for r in changes if r["owner_signatures"] == 0]
    return {
        "keys": len(policy["keys"]),
        "threshold": transfers[0]["owner_signatures"],
        "transfer_delay_seconds": transfers[0]["delay_seconds"],
        "owner_delay_seconds": owner_alone[0] if owner_alone else None,
        "recovery_delay_seconds": guardian_alone[0] if guardian_alone else None,
        "guardian": policy["guardian"],
        "watchtowers": policy["watchers"],
        "transfer_rules": transfers,
        "change_rules": changes,
        "cancel_count": 0,
        "pending_change": None if not pending else {
            "signer_set": None, "requested_at": int(pending["requested_at"]),
            "own_due_time": int(pending["own_due_at"]),
            "expected_activation_at": int(pending["expected_activation_at"])},
        "transfers_blocked": False,
    }


def alert_summary(state):
    alert = state["alert"]
    return None if alert is None else {"level_seconds": DELAYS[alert["level"]],
                                       "raised_at": int(alert["level_set_at"])}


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
    tip = batch(url, "spq_getHead", [{}])[0]
    tip["height"], tip["timestamp"] = int(tip["height"]), int(tip["timestamp"])
    seen_at = {s["hash"]: s["seen_at"] for s in read_jsonl(os.path.join(run_dir, "seen.jsonl"))}

    raw = [read_block(b) for b in batch(url, "spq_getBlock", [
        {"block_id": str(h), "bodies": True, "releases": True} for h in range(0, tip["height"] + 1)])]

    # Where each delayed transfer stands: its last release time, and why it was dropped.
    waits = [tx["hash"] for block in raw for tx in block["txs"] if tx["effect"] == "delayed"]
    status_of = {h: s["delayed"] for h, s in zip(waits, batch(
        url, "spq_getTransactionStatus", [{"hash": h} for h in waits])) if s.get("delayed")}

    known = set()  # addresses with a record, as far as this run shows
    policies = Policies()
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
        height = block["height"]
        txs = block["txs"]

        # The release phase runs before the block's transactions.
        releases, released_volume = [], 0
        for rel in block["releases"] or []:
            last = status_of.get(rel["tx_hash"]) or {}
            entry = {"hash": rel["tx_hash"], "sender": None, "outcome": rel["outcome"],
                     "reason": last.get("reason"), "release_time": None, "amount": None}
            req = delayed.get(rel["tx_hash"])
            if req is not None:
                entry["sender"], entry["amount"] = req["sender"], req["amount"]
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
                elif rel["outcome"] == "dropped":
                    state.update(state="dropped", reason=entry["reason"], height=height)
            releases.append(entry)

        # Records each transaction creates (paid) or pays for (delayed): recipients never seen
        # before. Genesis funds a few accounts, known only once they appear, so the block's gas
        # decides when unsure.
        guesses, seen_here = [], set()
        for tx in txs:
            # In block order: a change of policy can alter the gas of the next transaction.
            tx["state_gas"] = state_gas(tx, policies, block["timestamp"])
            if tx["action"] == "change_definition":
                policies.change(tx["sender"], tx["proposed_policy"], tx["triplet_index"], block["timestamp"])
            known.add(tx["sender"])
            created = 0
            for t in tx["transfers"]:
                r = t["recipient"]
                if r not in known and r not in seen_here:
                    created += 1
                    # A delayed transfer pays for the record, which exists once it is released.
                    if tx["effect"] == "paid":
                        seen_here.add(r)
            guesses.append(created)
        extra = block["gas"] - sum(tx_gas(tx, 0) for tx in txs)
        created_list, exact = guesses, extra == sum(guesses) * RECORD_CREATE_GAS
        if not exact and extra == 0:
            created_list, exact = [0] * len(txs), True
        if not exact:
            gas_mismatches += 1
        known |= seen_here | {block["reward_address"]}

        out_txs, fees_total, paid_volume, queued_volume, transfers_count = [], 0, 0, 0, 0
        for pos, (tx, created) in enumerate(zip(txs, created_list)):
            action, effect = tx["action"], tx["effect"]
            actions[action] += 1
            gas = tx_gas(tx, created)
            fee = gas * int(tx["price"])
            amount = sum(int(t["amount"]) for t in tx["transfers"])
            fees_total += fee
            transfers_count += len(tx["transfers"])
            release_at = (status_of.get(tx["hash"]) or {}).get("release_at")
            release_time = int(release_at) if release_at is not None else None
            entry = {
                "hash": tx["hash"], "position": pos, "sender": tx["sender"], "nonce": tx["nonce"],
                "price": tx["price"], "priority": None, "gas": gas, "records_created": created,
                "fee_burned": "0", "fee_priority": str(fee), "fee_total": str(fee),
                "amount": str(amount), "transfers": tx["transfers"],
                "definition": policy_rules(tx["proposed_policy"]) if tx["proposed_policy"] else None,
                "metadata": tx["metadata"],
                "action": action, "effect": effect, "release_time": release_time,
                "signed_by": tx["signed_by"], "gas_derived": False,
            }
            if effect == "delayed":
                entry["delayed"] = {"state": "waiting", "reason": None,
                                    "release_time": release_time, "height": None}
                delayed[tx["hash"]] = entry
                queued_volume += amount
            elif effect == "paid":
                paid_volume += amount
            out_txs.append(entry)
            tx_index[tx["hash"]] = [height, pos]

            sender = account(tx["sender"], height)
            sender["tx_sent"] += 1
            sender["fees_paid"] += fee
            hist = {"hash": tx["hash"], "height": height, "timestamp": block["timestamp"],
                    "direction": "out", "amount": str(amount), "fee": str(fee),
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

        # Genesis carries the time the run started, before any miner was up: block 1 has no
        # meaningful interval.
        interval = None if prev_ts is None or height <= 1 else block["timestamp"] - prev_ts
        prev_ts = block["timestamp"]
        blocks.append({
            "hash": block["hash"], "height": height, "parent_hash": block["parent_hash"],
            "timestamp": block["timestamp"], "interval_secs": interval,
            "seen_at": seen_at.get(block["hash"]),
            "gas": block["gas"], "gas_exact": exact, "base_price": None,
            "reward_address": block["reward_address"], "tx_count": len(txs),
            "transfer_count": transfers_count, "volume": str(paid_volume + released_volume),
            "queued_volume": str(queued_volume), "released_volume": str(released_volume),
            "fees_burned": "0", "fees_priority": str(fees_total),
            "tx_list_commitment": block["tx_list_commitment"],
            "release_commitment": block["release_commitment"],
            "releases": releases, "transactions": out_txs,
        })

    # Balances, nonces and configs at the tip, for every account the run touched.
    states = batch(url, "spq_getAccount", [{"address": a} for a in accounts])
    for (addr, acct), state in zip(accounts.items(), states):
        acct["balance"], acct["nonce"], acct["exists"] = state["balance"], int(state["nonce"]), state["exists"]
        acct["config"] = config_summary(state)
        acct["alert"] = alert_summary(state)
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
            "note": "Seconds from a block's timestamp, set when its candidate was built, to the moment the API of the "
                    "node the explorer reads first showed it. Mostly mining time, not propagation.",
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
        "fees_burned": "0",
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
                   "upstream_commit": commit, "upstream_skipped": run_summary.get("upstream_skipped"),
                   "run": run_summary.get("run"),
                   "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        "network": network,
        "tip": {"hash": tip["hash"], "height": tip["height"], "timestamp": tip["timestamp"],
                "next_base_price": None},
        "fee_model": FEE_MODEL,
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
