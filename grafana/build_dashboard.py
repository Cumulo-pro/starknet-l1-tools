"""Builds grafana/starknet-l1.json, the Grafana dashboard for Starknet L1 nodes.

    python3 grafana/build_dashboard.py

The dashboard reads the Prometheus metrics every Starknet L1 process exposes with
--metrics-listen (spq_*, documented upstream in docs/DEVNET.md). It works on any network the
processes join (devnet today, testnet later): nothing in it is specific to this repository's
workflows. Edit this file, not the JSON, and run it again.
"""

import json
import os

DS = {"type": "prometheus", "uid": "${datasource}"}
S = 'job=~"$job",instance=~"$instance"'

ORANGE = "#FFA500"
OLIVE = "#606C37"
GREEN = "#A6B85C"
BROWN = "#A86A24"
RED = "#B03A2E"

panels = []
_next_id = 1
_y = 0


def _id():
    global _next_id
    _next_id += 1
    return _next_id - 1


def row(title):
    global _y
    panels.append(
        {"type": "row", "id": _id(), "title": title, "collapsed": False,
         "gridPos": {"x": 0, "y": _y, "w": 24, "h": 1}, "panels": []}
    )
    _y += 1


def target(expr, legend="", ref="A", fmt=None, instant=False):
    t = {"datasource": DS, "expr": expr, "legendFormat": legend, "refId": ref, "range": not instant,
         "instant": instant}
    if fmt:
        t["format"] = fmt
    return t


def place(panel, x, w, h):
    panel["gridPos"] = {"x": x, "y": _y, "w": w, "h": h}
    panel["id"] = _id()
    panel["datasource"] = DS
    panels.append(panel)
    return panel


def stat(title, expr, x, w=4, h=4, unit="none", decimals=None, thresholds=None, desc="",
         color_mode="value", text_mode="auto"):
    steps = thresholds or [{"color": OLIVE, "value": None}]
    p = {
        "type": "stat", "title": title, "description": desc,
        "targets": [target(expr, instant=True)],
        "fieldConfig": {"defaults": {"unit": unit, "decimals": decimals,
                                     "thresholds": {"mode": "absolute", "steps": steps},
                                     "color": {"mode": "thresholds"}}, "overrides": []},
        "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                    "colorMode": color_mode, "graphMode": "none", "textMode": text_mode,
                    "justifyMode": "center", "orientation": "auto", "wideLayout": True},
    }
    return place(p, x, w, h)


def series(title, targets, x, w=12, h=8, unit="none", desc="", stack=False, draw="line",
           decimals=None, fill=10, min_zero=True):
    p = {
        "type": "timeseries", "title": title, "description": desc, "targets": targets,
        "fieldConfig": {
            "defaults": {
                "unit": unit, "decimals": decimals, "min": 0 if min_zero else None,
                "color": {"mode": "palette-classic"},
                "custom": {"drawStyle": draw, "lineWidth": 2, "fillOpacity": fill,
                           "showPoints": "never", "spanNulls": True,
                           "stacking": {"mode": "normal" if stack else "none", "group": "A"},
                           "barAlignment": 0},
            },
            "overrides": [],
        },
        "options": {"legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
    }
    return place(p, x, w, h)


def bars(title, expr, legend, x, w=12, h=8, unit="none", desc="", names="left"):
    p = {
        "type": "bargauge", "title": title, "description": desc,
        "targets": [target(expr, legend, instant=True, fmt="time_series")],
        "fieldConfig": {"defaults": {"unit": unit, "min": 0, "color": {"mode": "fixed", "fixedColor": ORANGE},
                                     "thresholds": {"mode": "absolute", "steps": [{"color": ORANGE, "value": None}]}},
                        "overrides": []},
        "options": {"orientation": "horizontal", "displayMode": "basic", "showUnfilled": True,
                    "valueMode": "text", "namePlacement": names, "sizing": "auto",
                    "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False}},
    }
    return place(p, x, w, h)


def table(title, targets, x, w=24, h=7, desc="", rename=None, hide=(), overrides=None):
    exclude = {k: True for k in ("Time", "__name__", *hide)}
    p = {
        "type": "table", "title": title, "description": desc, "targets": targets,
        "fieldConfig": {"defaults": {"custom": {"align": "auto"}}, "overrides": overrides or []},
        "options": {"showHeader": True, "cellHeight": "sm", "footer": {"show": False}},
        "transformations": [
            {"id": "merge", "options": {}},
            {"id": "organize", "options": {"excludeByName": exclude, "renameByName": rename or {}}},
        ],
    }
    return place(p, x, w, h)


def advance(h):
    global _y
    _y += h


# ---------------------------------------------------------------- Overview
row("Overview")
stat("Tip height", f"max(spq_chain_height{{{S}}})", 0, desc="Highest tip among the selected processes.")
stat("Distinct tips", f"count(count by (spq_chain_tip_hash_prefix) (spq_chain_tip_hash_prefix{{{S}}}))", 4,
     thresholds=[{"color": OLIVE, "value": None}, {"color": ORANGE, "value": 2}],
     desc="How many different tips the selected processes report. 1 means they agree; more is a fork in progress or a process falling behind.")
stat("Since last block", f"time() - max(spq_chain_tip_timestamp_seconds{{{S}}})", 8, unit="s", decimals=0,
     thresholds=[{"color": OLIVE, "value": None}, {"color": ORANGE, "value": 60}, {"color": RED, "value": 300}],
     desc="Seconds since the timestamp of the newest tip. Proof of work makes long gaps normal now and then; a gap that keeps growing is a stall.")
stat("Mean block interval", f"sum(increase(spq_block_interval_seconds_sum{{{S}}}[$__range])) / sum(increase(spq_block_interval_seconds_count{{{S}}}[$__range]))",
     12, unit="s", decimals=1, desc="Mean time between consecutive blocks over the time range, from block timestamps.")
stat("Target interval", f"max(spq_block_interval_target_seconds{{{S}}})", 16, unit="s",
     desc="The network's block interval, which the difficulty adjustment holds.")
stat("Processes", f"count(spq_info{{{S}}})", 20, desc="Selected processes that answer Prometheus.")
advance(4)
stat("Reorgs in range", f"max(increase(spq_chain_reorgs_total{{{S}}}[$__range]))", 0, decimals=0,
     thresholds=[{"color": OLIVE, "value": None}, {"color": ORANGE, "value": 1}],
     desc="Tip changes that took blocks out of the main chain, on the process that saw the most.")
stat("Deepest reorg", f"max(spq_chain_reorg_max_depth{{{S}}})", 4, decimals=0,
     thresholds=[{"color": OLIVE, "value": None}, {"color": ORANGE, "value": 2}, {"color": RED, "value": 6}],
     desc="Blocks taken out by the deepest reorg each process has seen since it started.")
stat("Stale seal rate", f"sum(increase(spq_miner_proofs_total{{{S},outcome=\"refused\"}}[$__range])) / clamp_min(sum(increase(spq_miner_proofs_total{{{S},outcome=\"accepted\"}}[$__range])) + sum(increase(spq_miner_proofs_total{{{S},outcome=\"refused\"}}[$__range])), 1)",
     8, unit="percentunit", decimals=1,
     thresholds=[{"color": OLIVE, "value": None}, {"color": ORANGE, "value": 0.02}, {"color": RED, "value": 0.1}],
     desc="Proofs a producer refused because their block no longer joined its chain, over all proofs it answered, in the time range. One of the three figures the design asks the testnet to measure.")
stat("Transactions in range", f"max(increase(spq_chain_txs_connected_total{{{S}}}[$__range]) - increase(spq_chain_txs_disconnected_total{{{S}}}[$__range]))",
     12, decimals=0, desc="Transactions the main chain gained in the time range.")
stat("Invalid signatures", f"sum(increase(spq_signatures_invalid_total{{{S}}}[$__range]))", 16, decimals=0,
     thresholds=[{"color": OLIVE, "value": None}, {"color": RED, "value": 1}],
     desc="Transaction signatures that did not verify, in the time range.")
stat("Invalid blocks", f"sum(increase(spq_blocks_invalid_total{{{S}}}[$__range]))", 20, decimals=0,
     thresholds=[{"color": OLIVE, "value": None}, {"color": RED, "value": 1}],
     desc="Blocks that failed stateless or state validation, in the time range.")
advance(4)

# ---------------------------------------------------------------- Chain
row("Chain")
series("Height by process", [target(f"spq_chain_height{{{S}}}", "{{instance}}")], 0, w=12,
       min_zero=False, fill=0, desc="Each process's tip height. Lines apart for long mean a process is behind.")
series("Block interval quantiles", [
    target(f"histogram_quantile(0.5, sum by (le) (rate(spq_block_interval_seconds_bucket{{{S}}}[15m])))", "p50", "A"),
    target(f"histogram_quantile(0.95, sum by (le) (rate(spq_block_interval_seconds_bucket{{{S}}}[15m])))", "p95", "B"),
    target(f"max(spq_block_interval_target_seconds{{{S}}})", "target", "C"),
], 12, w=12, unit="s", fill=0, desc="Median and 95th percentile of the time between blocks over 15 minutes, against the target.")
advance(8)
bars("Block interval distribution (time range)",
     f"round(max by (le) (increase(spq_block_interval_seconds_bucket{{{S}}}[$__range])))", "≤ {{le}} s", 0, w=8, h=9,
     desc="Blocks whose interval was at most each bound, cumulative, over the time range. Proof of work spreads intervals widely around the target.")
series("Blocks per minute", [target(f"max(rate(spq_chain_blocks_connected_total{{{S}}}[5m])) * 60", "blocks/min")], 8, w=8, h=9,
       desc="Blocks joining the main chain, per minute, over 5 minutes.")
bars("Blocks by producer", f"max by (instance) (spq_chain_own_blocks{{{S}}}) > 0", "{{instance}}", 16, w=8, h=9, names="top",
     desc="Main-chain blocks each producer made, since it started. Only producers have any.")
advance(9)
series("Difficulty", [target(f"max(spq_difficulty_hashes{{{S}}})", "expected hashes per block")], 0, w=12, h=7,
       unit="short", fill=0, desc="Expected hashes per block at the tip's target. It follows the hash rate to hold the interval.")
series("Gas and base price at the tip", [
    target(f"max(spq_chain_tip_gas{{{S}}})", "gas", "A"),
    target(f"max(spq_chain_tip_base_price{{{S}}})", "base price", "B"),
], 12, w=12, h=7, unit="short", fill=0, desc="Gas used by the tip block (left axis) and the base price it set (right axis).")
panels[-1]["fieldConfig"]["overrides"] = [{"matcher": {"id": "byName", "options": "base price"},
                                           "properties": [{"id": "custom.axisPlacement", "value": "right"},
                                                          {"id": "min", "value": 0}]}]
advance(7)

# ---------------------------------------------------------------- Mining and forks
row("Mining and forks")
series("Hash rate", [target(f"sum by (instance) (rate(spq_miner_hashes_total{{{S}}}[5m])) > 0", "{{instance}}")], 0, w=8,
       unit="short", stack=True, desc="Proof-of-work hashes per second, per miner, over 5 minutes. Start each miner with --metrics-listen.")
series("Seals per minute", [
    target(f"sum(rate(spq_miner_proofs_total{{{S},outcome=\"accepted\"}}[5m])) * 60", "sent", "A"),
    target(f"sum(rate(spq_miner_proofs_total{{{S},outcome=\"refused\"}}[5m])) * 60", "stale", "B"),
], 8, w=8, desc="Proofs the producers accepted (sent) and refused because their block no longer joined the chain (stale).")
series("Reorgs and dropped blocks", [
    target(f"max(increase(spq_chain_reorgs_total{{{S}}}[15m]))", "reorgs (15 min)", "A"),
    target(f"max(increase(spq_chain_blocks_dropped_total{{{S}}}[15m]))", "blocks dropped (15 min)", "B"),
], 16, w=8, draw="bars", fill=60, desc="Reorgs and the blocks they took out of the main chain, per 15 minutes, on the process that saw the most.")
advance(8)
series("Distinct tips over time", [target(f"count(count by (spq_chain_tip_hash_prefix) (spq_chain_tip_hash_prefix{{{S}}}))", "distinct tips")],
       0, w=12, h=7, fill=20, desc="1 when every selected process is on the same tip.")
series("Expected interval from hash rate", [
    target(f"max(spq_difficulty_hashes{{{S}}}) / clamp_min(sum(rate(spq_miner_hashes_total{{{S}}}[5m])), 1)", "difficulty / hash rate", "A"),
    target(f"max(spq_block_interval_target_seconds{{{S}}})", "target", "B"),
], 12, w=12, h=7, unit="s", fill=0, desc="The interval the current difficulty and the miners' hash rate imply. Above the target until the adjustment catches up with a drop in hash rate.")
advance(7)

# ---------------------------------------------------------------- Transactions
row("Transactions")
series("Transactions per minute", [target(f"max(rate(spq_chain_txs_connected_total{{{S}}}[5m]) - rate(spq_chain_txs_disconnected_total{{{S}}}[5m])) * 60", "included/min")],
       0, w=8, desc="Transactions the main chain gained per minute, over 5 minutes.")
series("Pool and waiting", [
    target(f"spq_pool_txs{{{S}}}", "pool {{instance}}", "A"),
    target(f"spq_waiting_txs{{{S}}}", "waiting {{instance}}", "B"),
], 8, w=8, fill=0, desc="Transactions in each process's pool, and in its waiting cache (a nonce ahead of the account's).")
series("Signatures verified per second", [
    target(f"sum by (instance) (rate(spq_signatures_verified_total{{{S}}}[5m]))", "{{instance}}"),
], 16, w=8, unit="short", fill=0, desc="Hash-based transaction signatures verified per second, per process.")
advance(8)
series("Simulator: time to inclusion", [
    target(f"sum(rate(spq_tx_simulator_inclusion_seconds_sum{{{S}}}[15m])) / sum(rate(spq_tx_simulator_inclusion_seconds_count{{{S}}}[15m]))", "mean", "A"),
    target(f"histogram_quantile(0.95, sum by (le) (rate(spq_tx_simulator_inclusion_seconds_bucket{{{S}}}[15m])))", "p95", "B"),
], 0, w=12, h=7, unit="s", fill=0, desc="From sending a payment to seeing it in a block, as the transaction simulator (tx-simulator) sees it. Empty on a network without one.")
series("Simulator: payments", [
    target(f"sum(rate(spq_tx_simulator_txs_sent_total{{{S}}}[5m])) * 60", "sent/min", "A"),
    target(f"sum(spq_tx_simulator_txs_pending{{{S}}})", "pending", "B"),
    target(f"sum(increase(spq_tx_simulator_txs_reverted_total{{{S}}}[15m]))", "reverted by reorgs (15 min)", "C"),
], 12, w=12, h=7, fill=0, desc="Payments sent per minute, waiting for a block, and confirmed payments that a reorg took out.")
advance(7)

# ---------------------------------------------------------------- Network
row("Peer-to-peer")
series("Peers", [target(f"spq_peers{{{S}}}", "{{instance}}")], 0, w=8, fill=0, desc="Connected peers per process.")
series("Traffic by message", [
    target(f'sum by (message) (rate(spq_message_bytes_total{{{S},direction="sent"}}[5m]))', "{{message}}"),
], 8, w=8, unit="Bps", stack=True, desc="Bytes sent per second over the selected processes, by kind of message.")
series("Send wait p95 for block messages", [
    target(f'histogram_quantile(0.95, sum by (le, message) (rate(spq_message_send_wait_seconds_bucket{{{S},message=~"BlockAnnounce|Candidate|CandidateSeal|BlockTxIds"}}[15m])))', "{{message}}"),
], 16, w=8, unit="s", fill=0, desc="Time a block message waited in a peer's queue before being written. Upstream reads 100 ms and more as announcements waiting behind replies.")
advance(8)
series("Handling time by message", [
    target(f"sum by (message) (rate(spq_message_handling_seconds_total{{{S}}}[5m]))", "{{message}}"),
], 0, w=12, h=7, unit="percentunit", stack=True, desc="Share of a second spent handling received messages, by kind. Txs is mostly signature verification; BlockAnnounce and BlockTxIds are validation and execution.")
series("Messages per second", [
    target(f"sum by (direction) (rate(spq_messages_total{{{S}}}[5m]))", "{{direction}}"),
], 12, w=12, h=7, unit="short", fill=0, desc="Protocol messages received and sent per second, over the selected processes.")
advance(7)

# ---------------------------------------------------------------- Processes
row("Processes")
table("Processes", [
    target(f"spq_info{{{S}}}", "", "A", fmt="table", instant=True),
    target(f"spq_chain_height{{{S}}} * 1", "", "B", fmt="table", instant=True),
    target(f"spq_peers{{{S}}} * 1", "", "C", fmt="table", instant=True),
    target(f"time() - spq_process_start_time_seconds{{{S}}}", "", "D", fmt="table", instant=True),
], 0, w=24, h=7, desc="Every selected process: its role, network, signature scheme, height, peers and uptime.",
    rename={"Value #B": "height", "Value #C": "peers", "Value #D": "uptime"}, hide=("Value #A", "process"),
    overrides=[{"matcher": {"id": "byName", "options": "uptime"},
                "properties": [{"id": "unit", "value": "dtdurations"}]}])
advance(7)

dashboard = {
    "uid": "starknet-l1",
    "title": "Starknet L1 node",
    "description": "Starknet L1 processes (producers, miners, relays, the transaction simulator) from their spq_* Prometheus metrics. By Cumulo. https://github.com/Cumulo-pro/starknet-l1-tools",
    "tags": ["starknet", "starknet-l1", "cumulo"],
    "timezone": "utc",
    "editable": True,
    "graphTooltip": 1,
    "refresh": "30s",
    "time": {"from": "now-1h", "to": "now"},
    "schemaVersion": 39,
    "version": 1,
    "links": [{"title": "starknet-l1-tools", "type": "link", "url": "https://github.com/Cumulo-pro/starknet-l1-tools",
               "targetBlank": True, "icon": "external link"}],
    "templating": {"list": [
        {"name": "datasource", "label": "Data source", "type": "datasource", "query": "prometheus",
         "current": {}, "hide": 0, "refresh": 1, "regex": "", "includeAll": False, "multi": False},
        {"name": "job", "label": "Job", "type": "query", "datasource": DS,
         "query": {"query": "label_values(spq_info, job)", "refId": "job"}, "definition": "label_values(spq_info, job)",
         "refresh": 2, "includeAll": True, "multi": True, "allValue": ".*", "current": {}, "sort": 1, "hide": 0},
        {"name": "instance", "label": "Process", "type": "query", "datasource": DS,
         "query": {"query": 'label_values(spq_info{job=~"$job"}, instance)', "refId": "instance"},
         "definition": 'label_values(spq_info{job=~"$job"}, instance)',
         "refresh": 2, "includeAll": True, "multi": True, "allValue": ".*", "current": {}, "sort": 1, "hide": 0},
    ]},
    "annotations": {"list": [
        {"name": "Reorgs", "datasource": DS, "enable": True, "iconColor": ORANGE,
         "expr": f"changes(spq_chain_reorgs_total{{{S}}}[1m]) > 0", "step": "60s",
         "titleFormat": "Reorg on {{instance}}", "textFormat": "", "tagKeys": "instance"},
    ]},
    "panels": panels,
}

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "starknet-l1.json")
with open(out, "w", encoding="utf-8", newline="\n") as f:
    json.dump(dashboard, f, indent=1, ensure_ascii=False)
    f.write("\n")
print(f"wrote {out}: {len(panels)} panels")
