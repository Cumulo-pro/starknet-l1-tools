"""Follows a node's tip while the devnet runs and records reorgs and when each block was seen.

    python3 tip_monitor.py <api url> <out dir> <seconds> [poll interval, default 0.5]

Writes, in <out dir>:
  reorgs.jsonl   one line per reorg: when, fork height, old and new tip, the blocks it took
                 out of the main chain (with their summaries) and the blocks it added
  seen.jsonl     one line per block that became part of the observed main chain: hash, height,
                 and the time this node's API first showed it

The node's API has no reorg feed, so a reorg is found by polling: when the new tip does not
extend the last one, the monitor walks back by parent hash to the fork. A reorg that starts and
ends between two polls is not seen; the counters in the metrics still count it.
"""

import json
import sys
import time
import urllib.request

OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def rpc(url, method, params=None):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    request = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"})
    with OPENER.open(request, timeout=10) as response:
        answer = json.loads(response.read())
    if "error" in answer:
        raise RuntimeError(f"{method}: {answer['error']}")
    return answer["result"]


def numbers(answer):
    """The answer with its height and timestamp, which the API writes as strings, as numbers."""
    return answer | {"height": int(answer["height"]), "timestamp": int(answer["timestamp"])}


def summary(block):
    return {k: block[k] for k in ("hash", "height", "parent_hash", "timestamp", "reward_address")} | {
        "gas": int(block["gas_used"]), "tx_count": len(block["tx_entries"])}


def main() -> None:
    url, out_dir, seconds = sys.argv[1], sys.argv[2], float(sys.argv[3])
    poll = float(sys.argv[4]) if len(sys.argv) > 4 else 0.5
    main_chain = {}  # height -> hash, as last observed
    summaries = {}  # hash -> summary, for the blocks we saw
    reorgs = open(f"{out_dir}/reorgs.jsonl", "a")
    seen = open(f"{out_dir}/seen.jsonl", "a")
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        # A node that does not answer is asked again. An answer that is an error is not caught:
        # it means the API changed, and a monitor that goes on would record nothing.
        try:
            tip = numbers(rpc(url, "spq_getHead"))
            changed = last is None or tip["hash"] != last["hash"]
            if changed:
                now = round(time.time(), 3)
                # Walk back from the new tip until a block that is already on the observed chain.
                added = []
                block = numbers(rpc(url, "spq_getBlock", {"block_id": tip["hash"]}))
                while main_chain.get(block["height"]) != block["hash"]:
                    added.append(block)
                    if block["height"] == 0:
                        break
                    block = numbers(rpc(url, "spq_getBlock", {"block_id": block["parent_hash"]}))
        except OSError:
            time.sleep(poll)
            continue
        if changed:
            fork_height = added[-1]["height"] - 1 if added else tip["height"]
            dropped = [summaries.get(h_hash, {"hash": h_hash, "height": h})
                       for h, h_hash in sorted(main_chain.items()) if h > fork_height]
            if dropped:
                reorgs.write(json.dumps({
                    "detected_at": now, "fork_height": fork_height,
                    "old_tip": {"hash": last["hash"], "height": last["height"]},
                    "new_tip": {"hash": tip["hash"], "height": tip["height"]},
                    "dropped": dropped,
                    "added": [summary(b) for b in reversed(added)],
                }) + "\n")
                reorgs.flush()
                for h in [h for h in main_chain if h > fork_height]:
                    del main_chain[h]
            for b in reversed(added):
                main_chain[b["height"]] = b["hash"]
                if b["hash"] not in summaries:
                    summaries[b["hash"]] = summary(b)
                    seen.write(json.dumps({"hash": b["hash"], "height": b["height"], "seen_at": now}) + "\n")
            seen.flush()
            last = tip
        time.sleep(poll)
    reorgs.close()
    seen.close()


if __name__ == "__main__":
    main()
