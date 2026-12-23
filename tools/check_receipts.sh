#!/bin/sh
# Check the index so partial staging and forced adds cannot bypass the policy.
set -eu
cd "$(git rev-parse --show-toplevel)"
bad=$(git ls-files -- 'benchmarks/results/**' 'benchmarks/*.csv' 'benchmarks/*.json' \
    'benchmarks/*.jsonl' 'benchmarks/*.gz' 'benchmarks/*.zip' 'benchmarks/*.xz' \
    'benchmarks/*.zst' 'benchmarks/*.bz2' 'runtime-cost-profile.json' \
    'iterative-*.json' 'recursive-*.json' 'native32-*.json' 'native64-*.json' \
    ':(exclude)benchmarks/results/*.md')
if [ -n "$bad" ]; then
    printf 'Keep raw benchmark results outside Git. Remove from the index:\n%s\n' "$bad" >&2
    exit 1
fi
# Reject machine-local paths in published text without printing the content.
if git grep --cached -IlE '(/(home|Users|tmp|private/var/folders|var/tmp)/|[A-Za-z]:[\\/]Users[\\/])' \
    -- '*.md' 'benchmarks/*.py' 'benchmarks/*.sh' 'benchmarks/*.cpp'; then
    echo 'Use repository-relative or caller-selected paths in benchmark materials.' >&2
    exit 1
else
    code=$?
    [ "$code" = 1 ] || exit "$code"
fi
