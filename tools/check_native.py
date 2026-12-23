# ruff: noqa: INP001
# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Check formatting and portable integer operations across the native sources."""

import re
import shutil
import subprocess
from pathlib import Path


def main() -> None:
    """Fail if formatting or portable-operation checks do not pass."""
    root = Path(__file__).resolve().parent.parent
    files = sorted(
        path
        for directory in ("native", "benchmarks")
        for path in (root / directory).iterdir()
        if path.suffix in {".cpp", ".hpp"}
    )
    formatter = shutil.which("clang-format")
    if formatter is None:
        msg = "clang-format is required for this check"
        raise SystemExit(msg)
    subprocess.run([formatter, "--dry-run", "--Werror", *map(str, files)], check=True)  # noqa: S603
    content = "\n".join(path.read_text(encoding="utf-8") for path in files)
    if re.search(r"\b__builtin_[A-Za-z0-9_]+\b", content):
        msg = "native code uses a compiler-specific builtin"
        raise SystemExit(msg)
    content = (root / "native" / "factors.cpp").read_text(encoding="utf-8")
    if "std::countr_zero" not in content or "std::bit_width" not in content:
        msg = "native/factors.cpp must use C++20 bit operations"
        raise SystemExit(msg)


if __name__ == "__main__":
    main()
