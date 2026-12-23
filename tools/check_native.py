# ruff: noqa: INP001
# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Check formatting and portable integer operations in the factor extension."""

import re
import shutil
import subprocess
from pathlib import Path


def main() -> None:
    """Fail if formatting or portable-operation checks do not pass."""
    root = Path(__file__).resolve().parent.parent
    source = root / "native" / "factors.cpp"
    formatter = shutil.which("clang-format")
    if formatter is None:
        msg = "clang-format is required for this check"
        raise SystemExit(msg)
    subprocess.run([formatter, "--dry-run", "--Werror", str(source)], check=True)  # noqa: S603
    content = source.read_text(encoding="utf-8")
    if re.search(r"\b__builtin_[A-Za-z0-9_]+\b", content):
        msg = "native/factors.cpp uses a compiler-specific builtin"
        raise SystemExit(msg)
    if "std::countr_zero" not in content or "std::bit_width" not in content:
        msg = "native/factors.cpp must use C++20 bit operations"
        raise SystemExit(msg)


if __name__ == "__main__":
    main()
