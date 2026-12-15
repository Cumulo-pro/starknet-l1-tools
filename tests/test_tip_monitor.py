"""Tests scripts/tip_monitor.py against a fake node whose chain reorgs.

    python3 tests/test_tip_monitor.py
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))


def h(name):
    return "0x" + name.encode().hex().ljust(64, "0")


def block(name, height, parent):
    return {"hash": h(name), "height": height, "parent_hash": h(parent) if parent else h("none"),
            "timestamp": 1000 + height, "reward_address": h("p"), "gas": 0, "tx_hashes": []}


# Chain A: g-a1-a2-a3, then chain B from a1: b2-b3-b4 replaces a2-a3.
BLOCKS = {b["hash"]: b for b in [block("g", 0, None), block("a1", 1, "g"), block("a2", 2, "a1"),
                                  block("a3", 3, "a2"), block("b2", 2, "a1"), block("b3", 3, "b2"),
                                  block("b4", 4, "b3")]}
TIPS = [h("a1"), h("a3"), h("b4")]
state = {"tip": 0}


class Node(BaseHTTPRequestHandler):
    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if req["method"] == "spq_getTip":
            b = BLOCKS[TIPS[state["tip"]]]
            result = {"hash": b["hash"], "height": b["height"], "timestamp": b["timestamp"]}
        else:
            result = BLOCKS.get(req["params"]["block_id"])
        body = json.dumps({"jsonrpc": "2.0", "id": req["id"], "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    server = HTTPServer(("127.0.0.1", 0), Node)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/v0"
    with tempfile.TemporaryDirectory() as out:
        proc = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "..", "scripts", "tip_monitor.py"),
                                 url, out, "3", "0.1"])
        for i in (1, 2):
            time.sleep(0.8)
            state["tip"] = i
        proc.wait(timeout=10)
        reorgs = [json.loads(line) for line in open(os.path.join(out, "reorgs.jsonl"))]
        seen = [json.loads(line) for line in open(os.path.join(out, "seen.jsonl"))]
    server.shutdown()
    assert len(reorgs) == 1, reorgs
    r = reorgs[0]
    assert r["fork_height"] == 1, r
    assert [d["hash"] for d in r["dropped"]] == [h("a2"), h("a3")], r["dropped"]
    assert [a["hash"] for a in r["added"]] == [h("b2"), h("b3"), h("b4")], r["added"]
    assert r["old_tip"]["hash"] == h("a3") and r["new_tip"]["hash"] == h("b4")
    assert [s["hash"] for s in seen] == [h(n) for n in ("g", "a1", "a2", "a3", "b2", "b3", "b4")], seen
    print("ok: one reorg at height 1, 2 blocks dropped, 3 added; 7 blocks seen")


if __name__ == "__main__":
    main()
