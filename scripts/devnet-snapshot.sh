#!/usr/bin/env bash
# Runs a Starknet L1 development network on localhost for a while and exports what happened:
# the blocks (from the JSON-RPC API), periodic metric samples of every process, and a summary.
#
# The network: three block producers in a line (producer-0 serves the API), one miner that dials
# all three, and one wallet that sends signed payments. The difficulty adjustment is on, so the
# block interval holds whatever the machine's hash rate.
#
#   SPQ_BIN=/path/to/spq-devnet scripts/devnet-snapshot.sh
#
# Environment:
#   SPQ_BIN               the spq-devnet binary (required)
#   OUT_DIR               where the export goes (default ./out)
#   DURATION_SECS         how long the network runs (default 3600)
#   SAMPLE_SECS           seconds between metric samples (default 30)
#   BLOCK_INTERVAL_SECS   target block interval (default 10)
#   DIFFICULTY            expected hashes per block at the start (default 3000000 x BLOCK_INTERVAL_SECS,
#                         about one CPU core of a CI runner); the adjustment corrects it every 60 blocks
#   TXS_PER_BLOCK         payments the wallet sends per block interval (default 5)
#   MINERS                miners, 1 or 2 (default 1); with 2 the miners race for every block
#   BASE_PORT             first local port; the script uses BASE_PORT to BASE_PORT+199 (default 19000)
#   UPSTREAM_COMMIT       the starknet-l1 commit the binary was built from, recorded in the summary
#   MIN_HEIGHT            fail if the chain ends below this height (default 10)
#
# Everything listens on 127.0.0.1 only. Nothing is read from or sent to another host.
set -euo pipefail

: "${SPQ_BIN:?set SPQ_BIN to the spq-devnet binary}"
out_dir=${OUT_DIR:-./out}
duration=${DURATION_SECS:-3600}
sample_secs=${SAMPLE_SECS:-30}
interval=${BLOCK_INTERVAL_SECS:-10}
difficulty=${DIFFICULTY:-$((3000000 * interval))}
txs=${TXS_PER_BLOCK:-5}
miners=${MINERS:-1}
base=${BASE_PORT:-19000}
commit=${UPSTREAM_COMMIT:-unknown}
min_height=${MIN_HEIGHT:-10}
script_dir=$(cd "$(dirname "$0")" && pwd)

mkdir -p "$out_dir/logs"
out_dir=$(cd "$out_dir" && pwd)
# The processes outlive the sampling by a margin, so the last reads still find them.
run_secs=$((duration + 120))
common=(--network 4242 --block-interval-secs "$interval" --difficulty "$difficulty" --run-secs "$run_secs" --status-secs 10)
api_port=$((base + 150))
names=(producer-0 producer-1 producer-2 miner wallet)
metrics_ports=($((base + 100)) $((base + 101)) $((base + 102)) $((base + 198)) $((base + 199)))
if [ "$miners" -eq 2 ]; then
    names+=(miner-2)
    metrics_ports+=($((base + 197)))
elif [ "$miners" -ne 1 ]; then
    echo "MINERS must be 1 or 2" >&2
    exit 2
fi

pids=()
cleanup() { kill "${pids[@]}" 2>/dev/null || true; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

start() { # start <name> <args...>
    local name=$1
    shift
    "$SPQ_BIN" "$@" "${common[@]}" >"$out_dir/logs/$name.log" 2>&1 &
    pids+=($!)
}

start producer-0 run --listen "127.0.0.1:$base" --producer 1 \
    --api-listen "127.0.0.1:$api_port" --metrics-listen "127.0.0.1:${metrics_ports[0]}"
start producer-1 run --listen "127.0.0.1:$((base + 1))" --producer 2 \
    --peer "127.0.0.1:$base" --metrics-listen "127.0.0.1:${metrics_ports[1]}"
start producer-2 run --listen "127.0.0.1:$((base + 2))" --producer 3 \
    --peer "127.0.0.1:$((base + 1))" --metrics-listen "127.0.0.1:${metrics_ports[2]}"
start miner miner --listen "127.0.0.1:$((base + 98))" --peer "127.0.0.1:$base" \
    --peer "127.0.0.1:$((base + 1))" --peer "127.0.0.1:$((base + 2))" \
    --metrics-listen "127.0.0.1:${metrics_ports[3]}"
start wallet wallet --listen "127.0.0.1:$((base + 99))" --peer "127.0.0.1:$base" \
    --txs-per-block "$txs" --metrics-listen "127.0.0.1:${metrics_ports[4]}"
if [ "$miners" -eq 2 ]; then
    start miner-2 miner --listen "127.0.0.1:$((base + 97))" --peer "127.0.0.1:$base" \
        --peer "127.0.0.1:$((base + 1))" --peer "127.0.0.1:$((base + 2))" \
        --metrics-listen "127.0.0.1:${metrics_ports[5]}"
fi

echo "devnet up: ${#pids[@]} processes ($miners miner(s)), running ${duration}s, block interval ${interval}s"

# Follow producer-0's tip for reorgs and block arrival (scripts/tip_monitor.py).
: >"$out_dir/reorgs.jsonl"
: >"$out_dir/seen.jsonl"
python3 -I "$script_dir/tip_monitor.py" "http://127.0.0.1:$api_port/v0" "$out_dir" "$duration" \
    >"$out_dir/logs/tip-monitor.log" 2>&1 &
pids+=($!)
names+=(tip-monitor)
metrics_ports+=(0)

samples="$out_dir/metrics-samples.jsonl"
: >"$samples"
started=$SECONDS
while [ $((SECONDS - started)) -lt "$duration" ]; do
    sleep "$sample_secs"
    for i in "${!pids[@]}"; do
        [ "${names[$i]}" = tip-monitor ] && continue
        if ! kill -0 "${pids[$i]}" 2>/dev/null; then
            echo "FAIL  ${names[$i]} exited early; last lines:"
            tail -n 20 "$out_dir/logs/${names[$i]}.log"
            exit 1
        fi
    done
    for i in "${!names[@]}"; do
        [ "${metrics_ports[$i]}" = 0 ] && continue
        curl --silent --max-time 3 --noproxy '*' "http://127.0.0.1:${metrics_ports[$i]}/metrics" |
            python3 -I "$script_dir/metrics_to_json.py" "${names[$i]}" "$((SECONDS - started))" \
                >>"$samples" || true
    done
    echo "t=$((SECONDS - started))s sampled"
done

# The export is read while the network still runs, from producer-0's API.
python3 -I "$script_dir/export_chain.py" "http://127.0.0.1:$api_port/v0" "$out_dir" "$commit" \
    "$interval" "$duration" "$samples"

# The explorer data (docs/EXPLORER-DATA.md), read from producer-0's API while it still runs.
python3 -I "$script_dir/export_explorer.py" "http://127.0.0.1:$api_port/v0" "$out_dir" "$commit"

height=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["chain"]["height"])' \
    "$out_dir/summary.json")
if [ "$height" -lt "$min_height" ]; then
    echo "FAIL  the chain reached height $height, below $min_height"
    exit 1
fi
echo "PASS  height $height; export in $out_dir"
