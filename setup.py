# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Build the optional native extension."""

import os
import sys

from setuptools import Extension, setup

compile_args = ["/std:c++20", "/O2"] if sys.platform == "win32" else ["-std=c++20", "-O3"]
setup(
    name="karatsuba-iterative",
    version="0.1.0",
    packages=["karatsuba"],
    python_requires=">=3.14",
    package_data={"karatsuba": ["*.pyi"]},
    ext_modules=[]
    if os.environ.get("KARATSUBA_PURE") == "1"
    else [
        Extension(
            f"karatsuba._{name}",
            [f"native/{source}.cpp"],
            language="c++",
            extra_compile_args=compile_args,
            define_macros=[("NOMINMAX", "1")],
            optional=os.environ.get("KARATSUBA_REQUIRE_NATIVE") != "1",
        )
        for name, source in (
            ("native", "module"),
            ("radix", "radix"),
            ("factors", "factors"),
            ("dag", "dag"),
        )
    ],
)
