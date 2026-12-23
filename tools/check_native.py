# ruff: noqa: INP001
# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Run the Number Compiler C++ formatting and lint checks."""

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

_COMMON_WARNINGS = (
    "-Wall",
    "-Wextra",
    "-Wpedantic",
    "-Wcast-qual",
    "-Wconversion",
    "-Wdouble-promotion",
    "-Wfloat-equal",
    "-Wformat=2",
    "-Wimplicit-fallthrough",
    "-Wpointer-arith",
    "-Wsign-conversion",
    "-Wswitch-enum",
    "-Wundef",
    "-Wunused-but-set-parameter",
    "-Wunused-but-set-variable",
    "-Wunused-const-variable",
    "-Wunused-function",
    "-Wunused-local-typedefs",
    "-Wunused-macros",
    "-Wunused-parameter",
    "-Wunused-value",
    "-Wunused-variable",
    "-Wvla",
    "-Wwrite-strings",
)
_CLANG_WARNINGS = (
    "-Wcast-align",
    "-Wmissing-prototypes",
    "-Wnewline-eof",
    "-Wnull-dereference",
    "-Wshadow-all",
    "-Wunreachable-code",
    "-Wunreachable-code-break",
    "-Wunreachable-code-return",
    "-Wunused-lambda-capture",
    "-Wunused-private-field",
    "-Wunneeded-internal-declaration",
)
_GCC_WARNINGS = (
    "-Wcast-align=strict",
    "-Wduplicated-branches",
    "-Wduplicated-cond",
    "-Wformat-overflow=2",
    "-Wformat-truncation=2",
    "-Wlogical-op",
    "-Wmissing-declarations",
    "-Wshadow=local",
    "-Wstringop-overflow=4",
)


def portable_warnings(compiler: str) -> list[str]:
    """Probe the Number Compiler warning flags and report unsupported options."""
    macros = subprocess.check_output([compiler, "-dM", "-E", "-x", "c++", "-"], input=b"")  # noqa: S603
    specific: tuple[str, ...]
    if b"__clang__" in macros:
        specific = _CLANG_WARNINGS
    elif b"__GNUC__" in macros:
        specific = _GCC_WARNINGS
    else:
        msg = f"unsupported compiler {compiler}"
        raise ValueError(msg)
    supported = []
    for warning in (*_COMMON_WARNINGS, *specific):
        probe = subprocess.run(  # noqa: S603
            [compiler, "-Werror", "-x", "c++", "-fsyntax-only", warning, "-"],
            input="int native_quality_probe(void);\n",
            text=True,
            capture_output=True,
            check=False,
        )
        if probe.returncode:
            print(f"{compiler}: unavailable warning {warning}", file=sys.stderr)  # noqa: T201
        else:
            supported.append(warning)
    return supported


def main() -> None:  # noqa: C901, PLR0912, PLR0915
    """Check all C++ files, or a selected file using the same compile flags."""
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="*", type=Path)
    parser.add_argument("--format-only", action="store_true")
    parser.add_argument("--compiler", default=os.environ.get("CXX", "c++"))
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    files = args.files or sorted(
        path
        for directory in ("native", "benchmarks")
        for path in (root / directory).iterdir()
        if path.suffix in {".cpp", ".hpp"}
    )
    formatter = shutil.which("clang-format")
    if formatter is None:
        msg = "clang-format is required"
        raise SystemExit(msg)
    subprocess.run([formatter, "--dry-run", "--Werror", *map(str, files)], check=True)  # noqa: S603
    for path in files:
        if re.search(r"\b__builtin_[A-Za-z0-9_]+\b", path.read_text(encoding="utf-8")):
            msg = f"{path} uses a compiler-specific builtin"
            raise SystemExit(msg)
    if args.format_only:
        return
    tidy = shutil.which("clang-tidy")
    if tidy is None:
        msg = "clang-tidy is required"
        raise SystemExit(msg)
    includes = [
        sysconfig.get_path("include"),
        sysconfig.get_path("platinclude"),
        *os.environ.get("CPLUS_INCLUDE_PATH", "").split(os.pathsep),
    ]
    flags = ["-std=c++20", "-O2", "-fPIC", "-DPY_SSIZE_T_CLEAN", f"-I{root}"]
    for include in dict.fromkeys(path for path in includes if path):
        flags.extend(["-isystem", include])
    if sys.platform == "darwin":
        sdk = subprocess.check_output(["xcrun", "--show-sdk-path"], text=True).strip()  # noqa: S607
        flags.extend(["-isysroot", sdk])
    compiler = shutil.which(args.compiler)
    if compiler is None:
        msg = f"compiler not found: {args.compiler}"
        raise SystemExit(msg)
    is_msvc = Path(compiler).stem.lower() == "cl"
    if is_msvc:
        flags.remove("-fPIC")
    warnings = [] if is_msvc else portable_warnings(compiler)
    owner_map = {
        "bridge.hpp": root / "native" / "module.cpp",
        "kernel.hpp": root / "native" / "module.cpp",
    }
    for path in files:
        if path.suffix == ".hpp" and path.name not in owner_map:
            msg = f"no owning translation unit registered for {path}"
            raise SystemExit(msg)
    units = list(dict.fromkeys(owner_map.get(path.name, path) for path in files))
    with tempfile.TemporaryDirectory() as tmp:
        for path in units:
            unit_flags = list(flags)
            if path.name in {"native_libs.cpp", "factor_libs.cpp"}:
                if is_msvc:
                    print(  # noqa: T201
                        f"Skipping {path}: optional libraries are not configured for MSVC",
                        file=sys.stderr,
                    )
                    continue
                pkg_config = shutil.which("pkg-config")
                if pkg_config is None:
                    msg = "pkg-config is required for GMP and FLINT benchmark checks"
                    raise SystemExit(msg)
                for library in ("gmp", "flint"):
                    metadata = subprocess.run(  # noqa: S603
                        [pkg_config, "--cflags", library],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if metadata.returncode:
                        # Some distributions ship headers without .pc files.
                        print(f"{library}: using system header search", file=sys.stderr)  # noqa: T201
                    for flag in shlex.split(metadata.stdout):
                        if flag.startswith("-I"):
                            unit_flags.extend(["-isystem", flag[2:]])
                        else:
                            unit_flags.append(flag)
                if path.name == "native_libs.cpp":
                    unit_flags.extend(
                        ["-DKARATSUBA_BENCH_GMP", "-DKARATSUBA_BENCH_FLINT", "-pthread"]
                    )
            for define in ([], ["-DKARATSUBA_FORCE32"]):
                subprocess.run(  # noqa: S603
                    [tidy, str(path), "--", "-x", "c++", *unit_flags, *define], check=True
                )
                if is_msvc:
                    include_flags = [
                        f"/I{root}",
                        "/external:W0",
                        *(f"/external:I{inc}" for inc in includes if inc),
                    ]
                    msvc_defines = [flag.replace("-D", "/D", 1) for flag in define]
                    subprocess.run(  # noqa: S603
                        [
                            compiler,
                            "/nologo",
                            "/std:c++20",
                            "/EHsc",
                            "/W4",
                            "/WX",
                            "/O2",
                            "/c",
                            "/DPY_SSIZE_T_CLEAN",
                            *include_flags,
                            *msvc_defines,
                            str(path),
                            f"/Fo{Path(tmp) / 'check.obj'}",
                        ],
                        check=True,
                    )
                    continue
                subprocess.run(  # noqa: S603
                    [
                        compiler,
                        "-Werror",
                        "-x",
                        "c++",
                        *warnings,
                        *unit_flags,
                        *define,
                        "-c",
                        str(path),
                        "-o",
                        str(Path(tmp) / "check.o"),
                    ],
                    check=True,
                )


if __name__ == "__main__":
    main()
