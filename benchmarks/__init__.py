"""Type the subset of pytest-benchmark used by this suite."""

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Callable


class Benchmark(Protocol):
    """Run an operation repeatedly with optional per-round setup."""

    def __call__(self, operation: Callable[[], None], /) -> None:
        """Measure a batch of products."""
        ...

    def pedantic(
        self,
        operation: Callable[[], int],
        /,
        *,
        setup: Callable[[], None],
        iterations: int,
        rounds: int,
    ) -> int:
        """Return the result of a timed multiplication."""
        ...
