# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Read-only snapshots for comparing warm reuse with planning-only replay."""

from dataclasses import replace

from karatsuba.memo_cache import MemoCache, MemoEntry


class SnapshotWarmView(MemoCache):
    """Copy a cache and allow lookups while discarding new admissions."""

    def __init__(self, cache: MemoCache) -> None:
        """Copy policy, entry metadata and insertion order with fresh counters."""
        super().__init__(
            cutoff_bits=cache.cutoff_bits,
            enabled=cache.enabled,
            min_cache_bits=cache.min_cache_bits,
        )
        self._entries = {key: replace(entry) for key, entry in cache.entries_snapshot()}
        self.access_epoch = cache.access_epoch
        self.total_retained_bytes = sum(
            entry.estimated_retained_bytes for entry in self._entries.values()
        )

    def insert(self, x: int, y: int, product: int, recompute_work: int) -> MemoEntry:
        """Return an ephemeral entry without mutating this snapshot."""
        bx, by = abs(x).bit_length(), abs(y).bit_length()
        value = abs(product)
        size = (bx + 7) // 8 + (by + 7) // 8 + (value.bit_length() + 7) // 8 + 64
        return MemoEntry(value, bx, by, recompute_work, estimated_retained_bytes=size)


class SnapshotReplayView(SnapshotWarmView):
    """Expose planning hits but force execution probes to miss."""

    def get(self, x: int, y: int, *, is_plan_probe: bool = False) -> MemoEntry | None:
        """Track plan and execution probes independently."""
        if is_plan_probe:
            return super().get(x, y, is_plan_probe=True)
        if self.enabled:
            self.exec_probes += 1
            self.access_epoch += 1
        return None
