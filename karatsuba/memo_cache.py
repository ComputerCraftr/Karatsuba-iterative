# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Share unsigned products across splits, signs and operand order."""

from dataclasses import dataclass
from itertools import islice


@dataclass(slots=True)
class MemoEntry:
    """Store a magnitude, its work estimate and access metadata."""

    product: int
    operand_bits_x: int
    operand_bits_y: int
    recompute_work: int  # Un-pruned cold subtree base limb work W_cold
    exec_hits: int = 0
    plan_hits: int = 0
    last_access_epoch: int = 0
    estimated_retained_bytes: int = 0

    @property
    def hits(self) -> int:
        """Return execution hits only."""
        return self.exec_hits


def canonical_pair(x: int, y: int) -> tuple[int, int]:
    """Order operands without changing their signs."""
    return (y, x) if x > y else (x, y)


class MemoCache:
    """Cache exact unsigned products, separating execution hits from planning."""

    def __init__(
        self, cutoff_bits: int = 16, *, enabled: bool = True, min_cache_bits: int | None = None
    ) -> None:
        """Start with no entries or recorded accesses."""
        self.cutoff_bits: int = cutoff_bits
        self.enabled: bool = enabled
        if min_cache_bits is None:
            min_cache_bits = min(768, 2 * max(cutoff_bits, 16))
        self.min_cache_bits = min_cache_bits
        if self.min_cache_bits < 0:
            message = "min_cache_bits must be nonnegative"
            raise ValueError(message)
        self._entries: dict[tuple[int, int], MemoEntry] = {}
        self.exec_probes: int = 0
        self.exec_hits: int = 0
        self.plan_probes: int = 0
        self.plan_hits: int = 0
        self.weighted_work_avoided: int = 0
        self.access_epoch: int = 0
        self.generation = 0
        self.total_retained_bytes: int = 0

    def peek(self, x: int, y: int) -> MemoEntry | None:
        """Look up a magnitude without changing metrics."""
        if not self.enabled:
            return None
        key = canonical_pair(abs(x), abs(y))
        return self._entries.get(key)

    def recent_entries(self) -> tuple[MemoEntry, ...]:
        """Return the four most recent inserts for split selection."""
        return tuple(islice(reversed(self._entries.values()), 4)) if self.enabled else ()

    def entries_snapshot(self) -> tuple[tuple[tuple[int, int], MemoEntry], ...]:
        """Return the current pairs and their entries."""
        if not self.enabled:
            return ()
        return tuple(self._entries.items())

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Record one plan or execution probe and return a hit if present."""
        if not self.enabled:
            return None

        if is_plan_probe:
            self.plan_probes += 1
            key = canonical_pair(abs(x), abs(y))
            entry = self._entries.get(key)
            if entry is not None:
                self.plan_hits += 1
                entry.plan_hits += 1
                return entry
            return None

        self.access_epoch += 1
        self.exec_probes += 1

        key = canonical_pair(abs(x), abs(y))
        entry = self._entries.get(key)
        if entry is not None:
            self.exec_hits += 1
            self.weighted_work_avoided += entry.recompute_work
            entry.exec_hits += 1
            entry.last_access_epoch = self.access_epoch
            return entry
        return None

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Store a product magnitude and its recomputation cost."""
        ax, ay = abs(x), abs(y)
        bx, by = ax.bit_length(), ay.bit_length()
        bprod = abs(product).bit_length()
        est_bytes = (bx + 7) // 8 + (by + 7) // 8 + (bprod + 7) // 8 + 64

        entry = MemoEntry(abs(product), bx, by, recompute_work, 0, 0, self.access_epoch, est_bytes)
        if not self.enabled:
            return entry
        self.access_epoch += 1
        key = canonical_pair(ax, ay)
        existing = self._entries.setdefault(key, entry)
        if existing is entry:
            self.total_retained_bytes += est_bytes
        elif existing.product != entry.product:
            msg = "Product mismatch for existing operands"
            raise AssertionError(msg)
        elif existing.recompute_work != recompute_work:
            msg = "Recompute work mismatch for existing operands"
            raise AssertionError(msg)
        existing.last_access_epoch = self.access_epoch
        return existing

    def discard(self, x: int, y: int) -> None:
        """Evict a single product, leaving any caller-owned width hints intact."""
        entry = self._entries.pop(canonical_pair(abs(x), abs(y)), None)
        if entry is not None:
            self.total_retained_bytes -= entry.estimated_retained_bytes

    def clear_entries(self) -> None:
        """Discard entries without resetting probe counts."""
        self._entries.clear()
        self.generation += 1
        self.total_retained_bytes = 0

    def reset_metrics(self) -> None:
        """Clear aggregate hit and probe statistics."""
        self.exec_probes = 0
        self.exec_hits = 0
        self.plan_probes = 0
        self.plan_hits = 0
        self.weighted_work_avoided = 0

    def reset_all(self) -> None:
        """Reset all cache state."""
        self.clear_entries()
        self.reset_metrics()
        self.access_epoch = 0

    def __len__(self) -> int:
        """Count stored products."""
        return len(self._entries)
