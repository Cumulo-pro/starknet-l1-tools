"""Exports a Starknet L1 devnet's chain from a node's JSON-RPC API and writes a summary.

    python3 export_chain.py <api url> <out dir> <upstream commit> <block interval> <duration> <samples>

Writes, in <out dir>:
  network.json   the answer of spq_getNetwork, and the names of its signature schemes as `scheme`
  blocks.json    every block of the main chain from 1 to the tip, without transaction bodies
  summary.json   chain figures, block intervals, reorgs, mining and payments, per process

Only the standard library is used. The API is read with batches of up to 50 calls, its limit.
"""

import json
import os
import statistics
import sys
import time
import urllib.request

BATCH = 50

# The signature schemes by the name spq_getNetwork gives (starknet-pq-ledger-core/src/authorization.rs).
SCHEMES = {"slh_dsa_sha2_128s": "SLH-DSA-SHA2-128s", "slh_blake2s_128s": "SLH-BLAKE2s-128s",
           "slh_blake2s_128f": "SLH-BLAKE2s-128f", "slh_dsa_sha2_128f": "SLH-DSA-SHA2-128f"}


def call(url: str, payload):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=30) as response:
        return json.loads(response.read())


def rpc(url: str, method: str, params=None):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    answer = call(url, payload)
    if "error" in answer:
        raise RuntimeError(f"{method}: {answer['error']}")
    return answer["result"]


def network_info(answer):
    """spq_getNetwork's answer, with the names this repository's files use beside the node's.

    The node writes every integer wider than 32 bits as a string; the ones here fit a number.
    """
    info = dict(answer)
    # The node names its network since December 2026 (chain_id); it had a number before.
    info.setdefault("network_id", info.get("chain_id"))
    for key in ("block_interval_seconds", "max_future_timestamp_seconds", "funded_accounts"):
        if info.get(key) is not None:
            info[key] = int(info[key])
    info["block_interval_secs"] = info["block_interval_seconds"]
    # Since 25 December 2026 every network accepts all the schemes and the node no longer lists them.
    info.setdefault("schemes", list(SCHEMES))
    info["scheme"] = ", ".join(SCHEMES.get(s, str(s)) for s in info["schemes"])
    return info


def fetch_blocks(url: str, tip: int):
    blocks = []
    for start in range(1, tip + 1, BATCH):
        heights = range(start, min(start + BATCH, tip + 1))
        batch = [
            {"jsonrpc": "2.0", "id": h, "method": "spq_getBlock", "params": {"block_id": str(h)}}
            for h in heights
        ]
        for answer in sorted(call(url, batch), key=lambda a: a["id"]):
            if "error" in answer:
                raise RuntimeError(f"spq_getBlock {answer['id']}: {answer['error']}")
            block = answer["result"]
            block["height"], block["timestamp"] = int(block["height"]), int(block["timestamp"])
            block["gas"] = int(block.pop("gas_used"))
            block["tx_count"] = len(block.pop("tx_entries"))
            blocks.append(block)
    return blocks


def last_samples(path: str):
    """The last sample of each process."""
    last = {}
    with open(path) as samples:
        for line in samples:
            sample = json.loads(line)
            last[sample["process"]] = sample
    return last


def metric(sample, name, default=0):
    return sample["metrics"].get(name, default) if sample else default


def main() -> None:
    url, out_dir, commit = sys.argv[1], sys.argv[2], sys.argv[3]
    interval, duration, samples_path = int(sys.argv[4]), int(sys.argv[5]), sys.argv[6]

    network = network_info(rpc(url, "spq_getNetwork"))
    tip = rpc(url, "spq_getHead")
    tip["height"] = int(tip["height"])
    blocks = fetch_blocks(url, tip["height"])

    timestamps = [b["timestamp"] for b in blocks]
    gaps = [b - a for a, b in zip(timestamps, timestamps[1:])]
    by_producer = {}
    for block in blocks:
        by_producer[block["reward_address"]] = by_producer.get(block["reward_address"], 0) + 1

    last = last_samples(samples_path)
    processes = {}
    for name, sample in sorted(last.items()):
        # Only nodes have a chain: a miner mines through a producer and exposes no chain metrics.
        if not any(k.startswith("spq_chain_height") for k in sample["metrics"]):
            continue
        processes[name] = {
            "height": metric(sample, "spq_chain_height"),
            "tip_hash_prefix": metric(sample, "spq_chain_head_hash_prefix"),
            "peers": metric(sample, "spq_peers"),
            "reorgs": metric(sample, "spq_chain_reorgs_total"),
            "blocks_dropped": metric(sample, "spq_chain_blocks_dropped_total"),
            "reorg_max_depth": metric(sample, "spq_chain_reorg_max_depth"),
            "own_blocks": metric(sample, "spq_chain_own_blocks"),
            "invalid_signatures": metric(sample, "spq_signatures_invalid_total"),
            "invalid_blocks": sum(
                v for k, v in sample["metrics"].items() if k.startswith("spq_blocks_invalid_total")
            ),
        }
    miners = [s for name, s in last.items() if name.startswith("miner")]
    simulator = last.get("tx-simulator")
    included = metric(simulator, "spq_tx_simulator_inclusion_seconds_count")
    seals = sum(metric(m, "spq_miner_proofs_total{outcome=\"accepted\"}") for m in miners)
    stale = sum(metric(m, "spq_miner_proofs_total{outcome=\"refused\"}") for m in miners)

    summary = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "upstream_commit": commit,
        "upstream_skipped": os.environ.get("UPSTREAM_SKIPPED") or None,
        "run": {"duration_secs": duration, "block_interval_target_secs": interval},
        "network": {
            "network_id": network.get("network_id"),
            "scheme": network.get("scheme"),
            "genesis_hash": network.get("genesis_hash"),
        },
        "chain": {
            "height": tip["height"],
            "tip_hash": tip["hash"],
            "blocks_exported": len(blocks),
            "transactions": sum(b["tx_count"] for b in blocks),
            "blocks_with_txs": sum(1 for b in blocks if b["tx_count"]),
            "blocks_by_reward_address": by_producer,
        },
        "block_interval_secs": {
            "mean": round(statistics.mean(gaps), 2) if gaps else None,
            "median": statistics.median(gaps) if gaps else None,
            "p95": sorted(gaps)[int(len(gaps) * 0.95)] if gaps else None,
            "max": max(gaps) if gaps else None,
        },
        "mining": {
            "miners": len(miners),
            "seals_sent": seals,
            "seals_stale": stale,
            "stale_rate": round(stale / (seals + stale), 4) if (seals + stale) else 0,
            "hashes": sum(metric(m, "spq_miner_hashes_total") for m in miners),
            "difficulty_hashes": metric(last.get("producer-0"), "spq_difficulty_hashes"),
        },
        "payments": {
            "sent": metric(simulator, "spq_tx_simulator_txs_sent_total"),
            "confirmed_now": metric(simulator, "spq_tx_simulator_txs_confirmed"),
            # None until the first payment is in a block, which can take over a minute: the
            # simulator funds its own accounts first.
            "mean_inclusion_secs": round(
                metric(simulator, "spq_tx_simulator_inclusion_seconds_sum") / included, 2
            )
            if included
            else None,
        },
        "processes": processes,
        # Samples are not taken at one instant, so only processes at the highest height are compared.
        "processes_at_top_agree": len(
            {
                p["tip_hash_prefix"]
                for p in processes.values()
                if p["height"] == max(q["height"] for q in processes.values())
            }
        )
        == 1,
    }

    with open(f"{out_dir}/network.json", "w") as f:
        json.dump(network, f, indent=1)
    with open(f"{out_dir}/blocks.json", "w") as f:
        json.dump(blocks, f, separators=(",", ":"))
    with open(f"{out_dir}/summary.json", "w") as f:
        json.dump(summary, f, indent=1)
    print(json.dumps(summary["chain"]), flush=True)


if __name__ == "__main__":
    main()
