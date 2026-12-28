#!/usr/bin/env bash
# Decides what the daily snapshot does when the newest upstream commit fails. Prints the commit
# to run in its place, the one of the last published snapshot, or fails if there is none to try.
#
#   scripts/fallback_commit.sh <out dir of the failed run> <commit that failed> <summary.json, URL or path>
#
# Only a failure at the start counts: the build, the first processes or the rehearsal of the export
# after the first minute, which is how an upstream change shows. A run that passed the rehearsal
# and failed later is a real failure, and is not hidden behind an older commit.
set -euo pipefail

out_dir=$1 failed=$2 summary=$3

if [ -e "$out_dir/logs/rehearsed" ]; then
    echo "the run failed after its export was rehearsed: not an upstream change, no fallback" >&2
    exit 1
fi
if [ -f "$summary" ]; then
    json=$(cat "$summary")
else
    json=$(curl -fsS --retry 3 "$summary")
fi
good=$(python3 -I -c 'import json,sys; print(json.load(sys.stdin)["upstream_commit"])' <<<"$json" | tr -d '\r')
if ! [[ $good =~ ^[0-9a-f]{40}$ ]]; then
    echo "the last published snapshot names no commit" >&2
    exit 1
fi
if [ "$good" = "$failed" ]; then
    echo "$failed is the commit of the last published snapshot: nothing older to fall back to" >&2
    exit 1
fi
echo "$good"
