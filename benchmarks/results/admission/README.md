# Adaptive cache admission audit

The planner agent implemented the admission checks, the tooling agent tested probe and write boundaries, the research agent timed the public APIs, and the integration lead tuned the cap, optimized root hits and checked the results.

We retained fixed Karatsuba. Adaptive multiplication still costs more on cold inputs. At a 128-bit cutoff, the new default reduced cold time by 25–27% and warm time by 31% against the previous adaptive engine. At 1024 bits the cold result was mixed, while warm time fell 13–16%. The two groups each stayed within the 5% regression budget in both passes.

## Timings

Each cell gives the ratio of new adaptive time to comparator time in the first and second passes. Lower is faster. We took the median per seed, size and workload and the geometric mean of paired ratios. Preloading was outside timing. The [comparison driver](../../compare.py) includes full hint construction on adaptive misses. Warm without exact repeats includes misses as well as useful child hits.

| Cutoff | Workload | Previous adaptive | Fixed Karatsuba |
| ---: | --- | ---: | ---: |
| 16 | Cold | 0.671 / 0.674 | 2.329 / 2.364 |
| 16 | Warm | 0.633 / 0.635 | 1.056 / 1.069 |
| 128 | Cold | 0.734 / 0.747 | 2.783 / 2.784 |
| 128 | Warm | 0.694 / 0.686 | 1.561 / 1.545 |
| 128 | Warm without exact repeats | 0.679 / 0.670 | 2.657 / 2.627 |
| 1024 | Cold | 0.980 / 1.030 | 3.571 / 3.470 |
| 1024 | Warm | 0.837 / 0.873 | 3.376 / 3.317 |
| 1024 | Warm without exact repeats | 0.845 / 0.882 | 4.728 / 4.654 |

One cell exceeded 10% slowdown in both passes. At cutoff 1024, the 512-bit one-operand repeat for seed 1101 took 4068 vs 3697 ns and 7144 vs 3937 ns. A 101-trial recheck gave 3617 vs 3467 ns (+4.3%). These operands fit the base case and have no descendants.

## Reuse and pressure

The [release audit](../../release_audit.py) uses default hints and verifies signed products against Python. With the uncapped floor of twice the cutoff, all six signed nonroot hits at cutoff 1024 disappeared. Capping the default at 768 bits restored all six. At cutoff 128 all nine signed nonroot hits survived. Exact signed repeats retained all hits and ran 19–24% faster across the two cutoffs and passes.

At cutoff 128 the 4096-bit 2:1 trap lost one of two hits on each seed. The 2:1 group still ran 27–31% faster. At cutoff 1024 the 4:1 group took 3.9% and 7.2% longer. No individual release audit cell exceeded 10% slowdown twice. Use `min_cache_bits=0` for workloads that need tiny child hits.

On a cold 4096-bit product with seed 1101, execution probes and writes each fell from 331 to 31 at cutoff 128 and from 31 to 6 at cutoff 1024. The production cache remains unbounded. The separate 64-entry FIFO simulation started with 32 or 64 unrelated entries. At full capacity the ratios against previous adaptive were 0.476 / 0.478 at cutoff 128 and 0.801 / 0.808 at cutoff 1024.

## Reproduction

[Raw samples and counters](https://github.com/ComputerCraftr/Karatsuba-iterative/blob/6097f3cec78ca73008e73c5502d551eb4f4efb4c/benchmarks/results/admission/samples.json.gz) use the following prefixes. Paths have been normalized. The first pass measured the previous engine first with nine trials. The second pass reversed the order with 15 trials. Suffix 3 identifies the 101-trial recheck at cutoff 1024 on 128 and 512 bits only.

| Prefix | Revision |
| --- | --- |
| candidate, candidate2, candidate3 | `2016b73090531c2135c6ac50afd2f5ce2fd886e3` |
| floor, uncapped trial | `ef5dcc594d79bf32d4c2423c048c5a5e35c3f1ef` |
| final, final2, final3 | `d3ef25d774168f446ae1daffcd23d92c182135dd` |

Runs used CPython 3.14.10 on an AMD Ryzen 9 5900XT, one pinned logical CPU (recorded affinity 4), powersave governor and hash seed zero. Run serially with the development environment active and full Git history. The example needs Bash, Git, tar and mktemp. Set CPU to an allowed core for Linux taskset pinning. Choose an empty output directory.

```bash
set -eu
export PYTHONHASHSEED=0
out=admission-results
mkdir "$out"
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
run=(python)
if [[ -n ${CPU:-} ]]; then run=(taskset -c "$CPU" python); fi
for pass in 1 2; do
    runs=9
    refs=(2016b73 d3ef25d)
    if [[ $pass == 2 ]]; then runs=15; refs=(d3ef25d 2016b73); fi
    for ref in "${refs[@]}"; do
        rev=$(git rev-parse "$ref")
        export PYTHONPATH="$scratch/$pass-$ref"
        mkdir "$PYTHONPATH"
        git archive "$rev" | tar -x -C "$PYTHONPATH"
        base="$out/$pass-$ref"
        args=(--revision "$rev" --runs "$runs" --seeds 1101 1102 1103)
        for cutoff in 128 1024; do
            "${run[@]}" benchmarks/compare.py "${args[@]}" --engines fixed adaptive \
                --cutoff "$cutoff" --output "$base-$cutoff.json"
        done
        "${run[@]}" benchmarks/compare.py --revision "$rev" --runs "$runs" --seeds 1101 \
            --sizes 128 256 512 1024 --engines fixed adaptive --cutoff 16 --output "$base-16.json"
        "${run[@]}" benchmarks/release_audit.py "${args[@]}" --output "$base-audit.json"
    done
done
```
