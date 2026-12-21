#!/usr/bin/env bash
# Run from the project root with the development environment active.
set -euo pipefail
if [[ ${1:-} == --help ]]; then
    echo 'Usage: benchmarks/run_release.sh OUTPUT_DIRECTORY'
    echo 'Set CPU to an allowed core number to use taskset affinity.'
    exit 0
fi
out=${1:?provide an empty output directory}
cpu=${CPU:-}
mkdir -p "$out"
if [[ -n "$(ls -A "$out")" ]]; then
    echo 'Choose an empty results directory.' >&2
    exit 1
fi
exec 9>"${TMPDIR:-/tmp}/karatsuba-benchmark.lock"
flock -n 9 || { echo 'A benchmark run already holds the lock.' >&2; exit 1; }
if pgrep -af '^([^ ]*/)?python[0-9.]* (-m (pytest|benchmarks)|benchmarks/)' >&2; then
    echo 'Another test or benchmark is running.' >&2
    exit 1
fi
export PYTHONHASHSEED=0
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
run_python() {
    if [[ -n "$cpu" ]]; then
        taskset -c "$cpu" python "$@"
    else
        python "$@"
    fi
}
{
    git rev-parse HEAD
    python --version
    if [[ -r /proc/cpuinfo ]]; then
        grep -m1 'model name' /proc/cpuinfo || true
    fi
    if [[ -n "$cpu" ]]; then
        echo "CPU $cpu"
        cat "/sys/devices/system/cpu/cpu$cpu/cpufreq/scaling_governor" 2>/dev/null || true
    else
        echo 'CPU affinity not requested'
    fi
} > "$out/environment.txt"
for rev in f76f271 6422690; do
    mkdir "$scratch/$rev"
    git archive "$rev" | tar -x -C "$scratch/$rev"
    export PYTHONPATH="$scratch/$rev"
    run_python benchmarks/compare.py --revision "$(git rev-parse "$rev")" \
        --engines fixed toom native adaptive --cutoff 128 --runs 5 \
        --output "$out/$rev-replay.json" >/dev/null
    run_python benchmarks/release_audit.py --revision "$(git rev-parse "$rev")" \
        --bits 1024 2048 4096 8192 --runs 9 --output "$out/$rev-audit.json"
done
unset PYTHONPATH
run_python -m benchmarks.ablations --output "$out/ablation.json"
for seed in 6941 8147 9829; do
    run_python -m benchmarks.toom4 --seed "$seed" --repeats 9 --output "$out/toom4-$seed.json"
    run_python -m benchmarks.toom4 --seed "$seed" --repeats 9 --cutoff 1032 \
        --output "$out/padded-$seed.json"
done
