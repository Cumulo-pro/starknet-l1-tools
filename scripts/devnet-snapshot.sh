#!/usr/bin/env bash
# Runs a Starknet L1 development network on localhost for a while and exports what happened:
# the blocks (from the JSON-RPC API), periodic metric samples of every process, and a summary.
#
# The network: three block producers in a line (producer-0 serves the API), miners on the
# producers' mining calls, and the transaction simulator (spq-tx-simulator), a node that sends
# signed payments. A miner is a program of its own (spq-miner) and no node: it asks
# one producer for work over that producer's mining port, with the credentials in the cookie file
# the producer writes, and its blocks pay the reward address the miner names. So that every producer
# makes blocks, each one has its own miner. The difficulty follows a schedule of one block per
# interval since the genesis block, so the interval holds whatever the machine's hash rate. For
# that the genesis block is stamped with the time the run starts.
#
#   SPQ_BIN=/path/to/spq-devnet scripts/devnet-snapshot.sh
#
# Environment:
#   SPQ_BIN               the spq-devnet binary (required)
#   SPQ_MINER_BIN         the spq-miner binary (default: spq-miner beside SPQ_BIN, where the same
#                         cargo build puts it)
#   SPQ_SIMULATOR_BIN     the spq-tx-simulator binary (default: spq-tx-simulator beside SPQ_BIN;
#                         build it with -p starknet-pq-tx-simulator)
#   OUT_DIR               where the export goes (default ./out)
#   DURATION_SECS         how long the network runs (default 3600)
#   SAMPLE_SECS           seconds between metric samples (default 30)
#   BLOCK_INTERVAL_SECS   target block interval (default 10)
#   MINERS                miners per producer, 1 or 2 (default 1); with 2 two miners race for
#                         each producer's blocks
#   MINER_THREADS         hashing threads of each miner (default 1)
#   DIFFICULTY            expected hashes per block at the start (default 3000000 x
#                         BLOCK_INTERVAL_SECS x the number of miners, about one CPU core of a CI
#                         runner per miner); the adjustment corrects it at every block
#   TXS_PER_BLOCK         payments the simulator sends per block interval (default 5)
#   BASE_PORT             first local port; the script uses BASE_PORT to BASE_PORT+199 (default 19000)
#   CHAIN_ID              the network's name, uppercase letters, digits and underscores (default
#                         SNL1_DEVNET, the node's own default)
#   UPSTREAM_COMMIT       the starknet-l1 commit the binary was built from, recorded in the summary
#   UPSTREAM_SKIPPED      a newer commit that failed and that this run replaces, recorded too (default
#                         none; see scripts/fallback_commit.sh)
#   MIN_HEIGHT            fail if the chain ends below this height (default 10)
#
# Everything listens on 127.0.0.1 only. Nothing is read from or sent to another host. The
# producers' cookie files go to a temporary directory, not to OUT_DIR, which is published.
set -euo pipefail

: "${SPQ_BIN:?set SPQ_BIN to the spq-devnet binary}"
miner_bin=${SPQ_MINER_BIN:-$(dirname "$SPQ_BIN")/spq-miner}
simulator_bin=${SPQ_SIMULATOR_BIN:-$(dirname "$SPQ_BIN")/spq-tx-simulator}
for binary in "$SPQ_BIN" "$miner_bin" "$simulator_bin"; do
    if [ ! -x "$binary" ]; then
        echo "FAIL  no program at $binary" >&2
        exit 2
    fi
done
out_dir=${OUT_DIR:-./out}
duration=${DURATION_SECS:-3600}
sample_secs=${SAMPLE_SECS:-30}
interval=${BLOCK_INTERVAL_SECS:-10}
miners_per_producer=${MINERS:-1}
miner_threads=${MINER_THREADS:-1}
txs=${TXS_PER_BLOCK:-5}
base=${BASE_PORT:-19000}
commit=${UPSTREAM_COMMIT:-unknown}
chain_id=${CHAIN_ID:-SNL1_DEVNET}
min_height=${MIN_HEIGHT:-10}
script_dir=$(cd "$(dirname "$0")" && pwd)
producers=3
if [ "$miners_per_producer" != 1 ] && [ "$miners_per_producer" != 2 ]; then
    echo "MINERS must be 1 or 2" >&2
    exit 2
fi
miner_count=$((producers * miners_per_producer))
difficulty=${DIFFICULTY:-$((3000000 * interval * miner_count))}

mkdir -p "$out_dir/logs"
rm -f "$out_dir/logs/rehearsed"
out_dir=$(cd "$out_dir" && pwd)
cookie_dir=$(mktemp -d)
# The processes outlive the sampling by a margin, so the last reads still find them.
run_secs=$((duration + 120))
# Without --devnet a node joins the testnet. Every process must be given the same network rules.
common=(--devnet --chain-id "$chain_id" --genesis-timestamp "$(date +%s)" --block-interval-secs "$interval"
    --difficulty "$difficulty" --run-secs "$run_secs" --status-secs 10)
api_port=$((base + 150))
# Ports: producers BASE+0..2 (peers), BASE+40..42 (mining calls), BASE+100..102 (metrics);
# transaction simulator BASE+99 (peer) and BASE+199 (metrics); the API on BASE+150; the miners'
# metrics on BASE+190 and up.
pids=()   # every process this script started
names=()  # the name of each, for the check that none exited early
cleanup() {
    kill "${pids[@]}" 2>/dev/null || true
    rm -rf "$cookie_dir"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Says which process failed and why. On GitHub the first and last lines of its log are also an
# annotation, which anyone can read on the run's page without signing in, unlike the job's log.
fail_process() { # fail_process <name> <what happened>
    local log="$out_dir/logs/$1.log"
    echo "FAIL  $1 $2; last lines:"
    tail -n 20 "$log" || true
    if [ -n "${GITHUB_ACTIONS:-}" ]; then
        echo "::error title=$1 $2::$(grep -v '^[[:space:]]*$' "$log" | sed -n '1p;$p' | cut -c1-200 | paste -sd '|')"
    fi
    exit 1
}

# The processes whose metrics are sampled, and the port of each.
sampled=()
sampled_ports=()

start() { # start <name> <program> <args...>: a node, with the options every node shares
    local name=$1 program=$2
    shift 2
    "$program" "$@" "${common[@]}" >"$out_dir/logs/$name.log" 2>&1 &
    pids+=($!)
    names+=("$name")
}

start_producer() { # start_producer <index> <peer args...>
    local index=$1
    shift
    start "producer-$index" "$SPQ_BIN" run --listen "127.0.0.1:$((base + index))" \
        --metrics-listen "127.0.0.1:$((base + 100 + index))" \
        --mining-listen "127.0.0.1:$((base + 40 + index))" \
        --mining-cookie-file "$cookie_dir/producer-$index.cookie" "$@"
    sampled+=("producer-$index")
    sampled_ports+=($((base + 100 + index)))
}

wait_for_cookie() { # wait_for_cookie <producer index>: a miner's calls fail until it is there
    local index=$1 deadline=$((SECONDS + 30))
    until [ -s "$cookie_dir/producer-$index.cookie" ]; do
        if [ "$SECONDS" -ge "$deadline" ]; then
            fail_process "producer-$index" "wrote no cookie file in 30 s"
        fi
        sleep 1
    done
}

# The export reads who signed every transaction, so producer-0 keeps all signatures.
start_producer 0 --api-listen "127.0.0.1:$api_port" --keep-signatures
start_producer 1 --peer "127.0.0.1:$base"
start_producer 2 --peer "127.0.0.1:$((base + 1))"
start tx-simulator "$simulator_bin" --listen "127.0.0.1:$((base + 99))" --peer "127.0.0.1:$base" \
    --txs-per-block "$txs" --metrics-listen "127.0.0.1:$((base + 199))"
sampled+=(tx-simulator)
sampled_ports+=($((base + 199)))

for ((m = 0; m < miner_count; m++)); do
    producer=$((m % producers))
    wait_for_cookie "$producer"
    name="miner-$m"
    # The blocks of producer number p pay the address p, in 64 hex digits.
    "$miner_bin" --mining-rpc "http://127.0.0.1:$((base + 40 + producer))/" \
        --mining-cookie-file "$cookie_dir/producer-$producer.cookie" \
        --reward-address "$(printf '%064x' "$((producer + 1))")" \
        --threads "$miner_threads" --metrics-listen "127.0.0.1:$((base + 190 + m))" \
        --status-secs 10 --run-secs "$run_secs" \
        >"$out_dir/logs/$name.log" 2>&1 &
    pids+=($!)
    names+=("$name")
    sampled+=("$name")
    sampled_ports+=($((base + 190 + m)))
done

echo "devnet up: $producers producers, $miner_count miner(s), a transaction simulator; running ${duration}s, block interval ${interval}s, difficulty $difficulty"

# Follow producer-0's tip for reorgs and block arrival (scripts/tip_monitor.py).
: >"$out_dir/reorgs.jsonl"
: >"$out_dir/seen.jsonl"
python3 -I "$script_dir/tip_monitor.py" "http://127.0.0.1:$api_port/v0" "$out_dir" "$duration" \
    >"$out_dir/logs/tip-monitor.log" 2>&1 &
pids+=($!)
names+=(tip-monitor)

samples="$out_dir/metrics-samples.jsonl"
: >"$samples"

# The export is read from producer-0's API: the blocks and the summary, then the explorer data
# (docs/EXPLORER-DATA.md).
export_run() { # export_run <run dir>
    local log="$out_dir/logs/export.log"
    {
        python3 -I "$script_dir/export_chain.py" "http://127.0.0.1:$api_port/v0" "$1" "$commit" \
            "$interval" "$duration" "$1/metrics-samples.jsonl" &&
            python3 -I "$script_dir/export_explorer.py" "http://127.0.0.1:$api_port/v0" "$1" "$commit"
    } >"$log" 2>&1 || fail_process export "failed"
}

# The upstream API changes often. A rehearsal of the export after the first minute tells at once,
# not after the whole run, that it no longer matches these scripts.
rehearsed=
rehearse() {
    local dir="$cookie_dir/rehearsal"
    mkdir -p "$dir"
    cp "$samples" "$out_dir/reorgs.jsonl" "$out_dir/seen.jsonl" "$dir/"
    export_run "$dir"
    rm -rf "$dir"
    rehearsed=1
    : >"$out_dir/logs/rehearsed"  # read by fallback_commit.sh
    echo "export rehearsed"
}

started=$SECONDS
while [ $((SECONDS - started)) -lt "$duration" ]; do
    sleep "$sample_secs"
    for i in "${!pids[@]}"; do
        # The tip monitor ends by itself with the sampling.
        [ "${names[$i]}" = tip-monitor ] && [ $((SECONDS - started)) -ge $((duration - 5)) ] && continue
        if ! kill -0 "${pids[$i]}" 2>/dev/null; then
            fail_process "${names[$i]}" "exited early"
        fi
    done
    for i in "${!sampled[@]}"; do
        curl --silent --max-time 3 --noproxy '*' "http://127.0.0.1:${sampled_ports[$i]}/metrics" |
            python3 -I "$script_dir/metrics_to_json.py" "${sampled[$i]}" "$((SECONDS - started))" \
                >>"$samples" || true
    done
    echo "t=$((SECONDS - started))s sampled"
    if [ -z "$rehearsed" ] && [ $((SECONDS - started)) -ge 60 ]; then
        rehearse
    fi
done

# The network still runs.
export_run "$out_dir"
cat "$out_dir/logs/export.log"

height=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["chain"]["height"])' \
    "$out_dir/summary.json")
if [ "$height" -lt "$min_height" ]; then
    echo "FAIL  the chain reached height $height, below $min_height"
    exit 1
fi
echo "PASS  height $height; export in $out_dir"
