"""Serves a miner's counters in the Prometheus text format, read from the miner's log.

    python3 miner_metrics.py <miner log> <port>

`spq-devnet miner` is no node and has no metrics endpoint. Every --status-secs it prints

    miner: hashes 123 | proofs accepted 4 refused 0 failed 0 | polls failed 0

This serves the figures of the last such line on GET http://127.0.0.1:<port>/metrics, under the
names the miner's metrics had before it moved to the producers' mining calls, so the dashboard,
the samples and the explorer read them as before:

    spq_miner_hashes_total        hashes, by all threads
    spq_miner_seals_sent_total    proofs the producer accepted: their block joined its chain
    spq_miner_seals_stale_total   proofs the producer refused: their block did not join its chain
    spq_miner_seals_failed_total  proofs not handed in, or whose call failed
    spq_miner_polls_failed_total  calls for work that gave none

Before the first status line it serves spq_info alone. Listens on 127.0.0.1 only. Only the
standard library is used.
"""

import http.server
import os
import re
import sys

STATUS = re.compile(
    r"miner: hashes (\d+) \| proofs accepted (\d+) refused (\d+) failed (\d+) \| polls failed (\d+)")
TAIL_BYTES = 8192


def last_status(path):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL_BYTES))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    found = STATUS.findall(text)
    return [int(x) for x in found[-1]] if found else None


def exposition(path):
    lines = ["# HELP spq_info The process, as this exporter of a miner's status lines serves it.",
             "# TYPE spq_info gauge", 'spq_info{role="miner"} 1']
    status = last_status(path)
    if status:
        hashes, accepted, refused, failed, polls_failed = status
        for name, help_text, value in (
            ("spq_miner_hashes_total", "Proof-of-work hashes, by all threads.", hashes),
            ("spq_miner_seals_sent_total", "Proofs the producer accepted: their block joined its chain.", accepted),
            ("spq_miner_seals_stale_total", "Proofs the producer refused: their block did not join its chain.", refused),
            ("spq_miner_seals_failed_total", "Proofs not handed in, or whose call failed.", failed),
            ("spq_miner_polls_failed_total", "Calls for work that gave none.", polls_failed),
        ):
            lines += [f"# HELP {name} {help_text}", f"# TYPE {name} counter", f"{name} {value}"]
    return ("\n".join(lines) + "\n").encode()


def main() -> None:
    path, port = sys.argv[1], int(sys.argv[2])

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (the name http.server calls)
            if self.path != "/metrics":
                self.send_error(404)
                return
            body = exposition(path)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    http.server.HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
