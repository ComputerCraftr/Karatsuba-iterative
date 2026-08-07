"""
Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka

MemoCache infrastructure for exact fixed-tree memoization with optional disabled cache mode.
"""

from dataclasses import dataclass


@dataclass(slots=True)
class MemoEntry:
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
        return self.exec_hits


def canonical_pair(x: int, y: int) -> tuple[int, int]:
    return (y, x) if x > y else (x, y)


class MemoCache:
    def __init__(self, cutoff_bits: int = 16, enabled: bool = True) -> None:
        self.cutoff_bits: int = cutoff_bits
        self.enabled: bool = enabled
        self._entries: dict[tuple[int, int], MemoEntry] = {}
        self.exec_probes: int = 0
        self.exec_hits: int = 0
        self.plan_probes: int = 0
        self.plan_hits: int = 0
        self.weighted_work_avoided: int = 0
        self.access_epoch: int = 0
        self.total_retained_bytes: int = 0

    def peek(self, x: int, y: int) -> MemoEntry | None:
        if not self.enabled:
            return None
        key = canonical_pair(abs(x), abs(y))
        return self._entries.get(key)

    def entries_snapshot(self) -> tuple[tuple[tuple[int, int], MemoEntry], ...]:
        if not self.enabled:
            return ()
        return tuple(self._entries.items())

    def get(self, x: int, y: int, is_plan_probe: bool = False) -> MemoEntry | None:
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
        ax, ay = abs(x), abs(y)
        bx, by = ax.bit_length(), ay.bit_length()
        bprod = abs(product).bit_length()
        est_bytes = (bx + 7) // 8 + (by + 7) // 8 + (bprod + 7) // 8 + 64

        entry = MemoEntry(
            product=product,
            operand_bits_x=bx,
            operand_bits_y=by,
            recompute_work=recompute_work,
            exec_hits=0,
            plan_hits=0,
            last_access_epoch=self.access_epoch,
            estimated_retained_bytes=est_bytes,
        )

        if not self.enabled:
            return entry

        self.access_epoch += 1
        key = canonical_pair(ax, ay)

        existing = self._entries.get(key)
        if existing is not None:
            assert existing.product == product, (
                f"Product mismatch for key {key}: {existing.product} vs {product}"
            )
            assert existing.recompute_work == recompute_work, (
                f"Recompute work mismatch for key {key}: {existing.recompute_work} vs {recompute_work}"
            )
            existing.last_access_epoch = self.access_epoch
            return existing

        self._entries[key] = entry
        self.total_retained_bytes += est_bytes
        return entry

    def clear_entries(self) -> None:
        self._entries.clear()
        self.total_retained_bytes = 0

    def reset_metrics(self) -> None:
        self.exec_probes = 0
        self.exec_hits = 0
        self.plan_probes = 0
        self.plan_hits = 0
        self.weighted_work_avoided = 0

    def reset_all(self) -> None:
        self.clear_entries()
        self.reset_metrics()
        self.access_epoch = 0

    def __len__(self) -> int:
        return len(self._entries)
