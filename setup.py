# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Build the optional native extension."""

import sys

from setuptools import Extension, setup

compile_args = ["/std:c++20", "/O2"] if sys.platform == "win32" else ["-std=c++20", "-O3"]
setup(
    name="karatsuba-iterative",
    version="0.1.0",
    packages=["karatsuba"],
    ext_modules=[
        Extension(
            "karatsuba._native",
            ["native/module.cpp"],
            language="c++",
            extra_compile_args=compile_args,
            optional=True,
        ),
    ],
)
