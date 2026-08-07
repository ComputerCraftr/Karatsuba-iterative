# Karatsuba-iterative

An optimized iterative implementation of the Karatsuba multiplication algorithm in Python.

## Setup

Create a virtual environment and install development dependencies (`pytest`, `pytest-benchmark`):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Running Tests

Run the unit test suite:

```bash
pytest tests/ -v
```

## Running Benchmarks

Run routine performance benchmarks comparing iterative, recursive, schoolbook (up to 2048 bits), and native Python multiplication:

```bash
pytest benchmarks/ --benchmark-only -m "not slow"
```

To include the slow 4096-bit schoolbook benchmark:

```bash
pytest benchmarks/ --benchmark-only
```

