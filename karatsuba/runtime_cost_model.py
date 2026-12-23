# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Local, cutoff-specific prices for the iterative adaptive kernel."""

import json
import platform
import sys
from bisect import bisect_left
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Self

from karatsuba.adaptive_multiply import _MIN_SEARCH_BITS, _VISIT, _schedule
from karatsuba.memo_cache import canonical_pair
from karatsuba.planner import PlannerCacheSynopsis
from karatsuba.splits import choose_split

if TYPE_CHECKING:
    from pathlib import Path

    from karatsuba.memo_cache import MemoCache

# Independent from the historical schema 2, which measured a different kernel.
WIDTHS = (16, 128, 256, 512, 1024, 2048, 4096, 8192, 16384)


def _environment() -> list[str]:
    return [
        "iterative-v3",
        sys.implementation.name,
        platform.python_version(),
        sys.platform,
        platform.machine(),
    ]


def _index(bits: int) -> int:
    pos = min(bisect_left(WIDTHS, bits), len(WIDTHS) - 1)
    if pos and bits - WIDTHS[pos - 1] < WIDTHS[pos] - bits:
        return pos - 1
    return pos


@dataclass(frozen=True, slots=True)
class RuntimeCostProfile:
    """Measured median nanoseconds for fresh roots, probing and block assembly."""

    cutoff: int
    floor: int
    kernel: tuple[tuple[int, ...], ...]
    probe: int
    cell: int
    scan: int
    engine: str = "iterative"

    def __post_init__(self) -> None:
        """Reject stale dimensions, invalid costs and non-integral values."""
        if len(self.kernel) != len(WIDTHS) or any(len(row) != len(WIDTHS) for row in self.kernel):
            msg = "invalid kernel dimensions"
            raise ValueError(msg)
        if self.engine not in {"iterative", "recursive", "native64", "native32"}:
            msg = "unknown calibration engine"
            raise ValueError(msg)
        if self.cutoff not in WIDTHS[:-1]:
            msg = "unsupported calibration cutoff"
            raise ValueError(msg)
        costs = (
            self.probe,
            self.cell,
            self.scan,
            self.cutoff,
            *(n for row in self.kernel for n in row),
        )
        if (
            type(self.floor) is not int
            or self.floor < 0
            or any(type(n) is not int or not 0 < n < 2**63 for n in costs)
        ):
            msg = "invalid calibration values"
            raise ValueError(msg)

    def save(self, path: Path) -> None:
        """Write portable JSON without hostnames or local paths."""
        path.write_text(
            json.dumps({"environment": _environment(), **asdict(self)}, indent=2) + "\n",
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path) -> Self:
        """Require a matching implementation, interpreter, platform and architecture."""
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.pop("environment", None) != _environment():
            msg = "incompatible runtime profile"
            raise ValueError(msg)
        try:
            data["kernel"] = tuple(tuple(row) for row in data["kernel"])
            return cls(**data)
        except (KeyError, TypeError) as exc:
            msg = "invalid runtime profile"
            raise ValueError(msg) from exc

    @property
    def max_bits(self) -> int:
        """Largest calibrated root width."""
        return WIDTHS[-1]

    def price(self, x: int, y: int) -> int:
        """Look up the nearest measured size pair, keeping the base case separate."""
        return self.price_bits(x.bit_length(), y.bit_length())

    def price_bits(self, bits_x: int, bits_y: int) -> int:
        """Estimate fresh-root time in ns from sizes, clamping to the measured grid."""
        if min(bits_x, bits_y) <= 0:
            return 0
        a, b = sorted((bits_x, bits_y))
        i, j = _index(a), _index(b)
        boundary = bisect_left(WIDTHS, self.cutoff + 1)
        if a > self.cutoff:
            i = max(i, boundary)
            j = max(j, boundary)
        else:
            i = min(i, max(0, boundary - 1))
        return self.kernel[i][j]

    def incumbent(
        self,
        x: int,
        y: int,
        cache: MemoCache,
        synopsis: PlannerCacheSynopsis | None,
        *,
        toom3_min_bits: int = 512,
    ) -> int:
        """Price the actual root split with ordered, admission-aware child reuse."""
        if self.engine.startswith("native"):
            msg = "native profiles only price root timings"
            raise ValueError(msg)
        if cache.peek(x, y) is not None:
            return self.probe
        x, y = abs(x), abs(y)
        if min(x.bit_length(), y.bit_length()) <= self.cutoff:
            return self.price(x, y)
        hints = None
        if min(x.bit_length(), y.bit_length()) >= _MIN_SEARCH_BITS:
            hints = synopsis or PlannerCacheSynopsis.recent(cache)
        kind, shift = choose_split(x, y, cache, hints, toom3_min_bits, record_probes=False)
        stack: list[tuple[int, int, int, int]] = []
        _schedule(stack, (kind, x, y, shift), 1)
        warmed: set[tuple[int, int]] = set()
        cold = saved = 0
        for op, a, b, _ in reversed(stack):
            if op != _VISIT or not a or not b:
                continue
            cost = self.price(a, b)
            cold += cost
            if min(a.bit_length(), b.bit_length()) >= cache.min_cache_bits:
                key = canonical_pair(a, b)
                if key in warmed or cache.peek(a, b) is not None:
                    saved += max(0, cost - self.probe)
                warmed.add(key)
        # Scale the measured parent time by the fraction of child time remaining.
        return max(self.probe, self.price(x, y) * (cold - saved) // max(1, cold))
