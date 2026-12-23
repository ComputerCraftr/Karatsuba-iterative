# Development and verification

From the root of a clean checkout with Python 3.14, install the development dependencies.

```sh
python3.14 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```


```sh
python -m mypy --strict karatsuba tests benchmarks tools
ruff check .
ruff format --check .
python -m pytest tests
python -m pytest benchmarks --benchmark-only
python -m benchmarks.diagnostics
```

Ruff enables all stable rules with documented exclusions for formatter conflicts and test conventions. The benchmarks run separately from the default pytest suite. See the [benchmark summaries](../benchmarks/results/README.md) for inputs, timing boundaries and reproduction commands.

See the [release audit and Toom-4 measurements](../benchmarks/results/release/README.md) for the pinned cold comparison, bounded cache experiments and experimental dispatch results.

The [cross-call audit](../benchmarks/results/cross-call/README.md) measures two distinct multiplications starting with an empty cache and verifies which products the second call actually reused.

### Native quality checks

Install the Python 3.14 development headers, GCC and Clang with C++20 support, clang-format and clang-tidy 23.1.8, pkg-config and the Boost, GMP and FLINT development headers for the full Unix gate. The optional comparison libraries are independent of wheel dependencies.

```sh
python tools/check_native.py --compiler g++
python tools/check_native.py --compiler clang++
git config --local core.hooksPath .githooks
```

The hook checks the index for raw receipts and local paths. Staged native or tooling changes also trigger checks of the working tree. Set `CXX` to select one compiler or `PYTHON` to select the interpreter. Each gate runs formatting, clang-tidy and an optimized warnings-as-errors compile in ordinary and forced 32-bit modes. On Windows use a Visual Studio developer shell and `python tools/check_native.py --compiler cl` for the extension units. That job skips the optional library benchmarks. Release builds retain their original optimization settings.

Keep generated outputs outside the checkout. See [reproduction commands](../benchmarks/results/phase-reconciliation/README.md#reproduction) and the [release runner](../benchmarks/run_release.sh). For the latter use Bash with flock, pgrep and an empty caller-selected output directory. Set CPU only when taskset is available.
