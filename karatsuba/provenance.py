# Copyright (c) 2021-2026 John "ComputerCraftr" Studnicka
"""Explicit, bounded algebraic provenance for integer products."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Node:
    """An immutable operation belonging to a single provenance graph."""

    graph: object
    index: int
    kind: str
    inputs: tuple[int, ...]
    value: int = 0


class Provenance:
    """Track supplied identities without inspecting opaque integer factors."""

    def __init__(
        self,
        *,
        max_nodes: int = 1024,
        max_bytes: int = 1 << 20,
        max_result_bits: int = 1 << 20,
    ) -> None:
        """Limit nodes, retained integer payloads, and intermediate result bits.

        Result checks use conservative upper bounds before allocation.
        """
        if max_nodes < 1 or max_bytes < 0 or max_result_bits < 1:
            msg = "invalid provenance budget"
            raise ValueError(msg)
        self._token = object()
        self._max_nodes = max_nodes
        self._max_bytes = max_bytes
        self._max_result_bits = max_result_bits
        self._nodes: list[Node] = []
        self._intern: dict[tuple[str, tuple[int, ...], int], Node] = {}
        self._cache: dict[tuple[int, int], int] = {}
        self._retained = 0
        self.cache_hits = 0
        self.squares = 0

    @staticmethod
    def _size(value: int) -> int:
        return (abs(value).bit_length() + 7) // 8

    def _node(self, kind: str, inputs: tuple[int, ...], value: int = 0) -> Node:
        key = (kind, inputs, value)
        existing = self._intern.get(key)
        if existing is not None:
            return existing
        payload = self._size(value) if kind in {"atom", "pow"} else 0
        if len(self._nodes) >= self._max_nodes or self._retained + payload > self._max_bytes:
            msg = "provenance budget exceeded"
            raise ValueError(msg)
        result = Node(self._token, len(self._nodes), kind, inputs, value)
        self._nodes.append(result)
        self._intern[key] = result
        self._retained += payload
        return result

    def _check(self, node: Node) -> int:
        if (
            node.graph is not self._token
            or node.index >= len(self._nodes)
            or self._nodes[node.index] is not node
        ):
            msg = "node belongs to another graph"
            raise ValueError(msg)
        return node.index

    def atom(self, value: int) -> Node:
        """Register an opaque integer supplied by the caller."""
        if not isinstance(value, int):
            msg = "value must be an integer"
            raise TypeError(msg)
        if abs(value).bit_length() > self._max_result_bits:
            msg = "result bit budget exceeded"
            raise ValueError(msg)
        return self._node("atom", (), value)

    def multiply(self, left: Node, right: Node) -> Node:
        """Record a product of two explicitly known nodes."""
        return self._node("mul", (self._check(left), self._check(right)))

    def power(self, node: Node, exponent: int) -> Node:
        """Record a nonnegative integer power without expanding occurrences."""
        if not isinstance(exponent, int) or exponent < 0:
            msg = "exponent must be a nonnegative integer"
            raise ValueError(msg)
        return self._node("pow", (self._check(node),), exponent)

    def divide(self, numerator: Node, denominator: Node) -> Node:
        """Record a division that must be exact when evaluated."""
        return self._node("div", (self._check(numerator), self._check(denominator)))

    def known_product(self, value: int, factors: tuple[Node, ...]) -> Node:
        """Validate and record caller-supplied factors of an integer."""
        if not factors:
            if value != 1:
                msg = "supplied factors do not match"
                raise ValueError(msg)
            return self.atom(1)
        for factor in factors:
            self._check(factor)
        actual = 1
        for factor in factors:
            actual = self._multiply_checked(actual, self.evaluate(factor))
        if actual != value:
            msg = "supplied factors do not match"
            raise ValueError(msg)
        result = factors[0]
        for factor in factors[1:]:
            result = self.multiply(result, factor)
        return result

    def _remember(self, key: tuple[int, int], value: int) -> int:
        size = self._size(value) + self._size(key[1])
        if self._retained + size <= self._max_bytes:
            self._cache[key] = value
            self._retained += size
        return value

    def _multiply_checked(self, left: int, right: int) -> int:
        if not left or not right:
            return 0
        if abs(left) == 1:
            return left * right
        if abs(right) == 1:
            return left * right
        if abs(left).bit_length() + abs(right).bit_length() > self._max_result_bits:
            msg = "result bit budget exceeded"
            raise ValueError(msg)
        return left * right

    def _power_checked(self, base: int, exponent: int) -> int:
        magnitude = abs(base)
        if magnitude > 1:
            width = magnitude.bit_length()
            bound = (
                (width - 1) * exponent + 1 if magnitude & (magnitude - 1) == 0 else width * exponent
            )
            if bound > self._max_result_bits:
                msg = "result bit budget exceeded"
                raise ValueError(msg)
        return int(pow(base, exponent))

    def _factors(self, root: int) -> dict[int, int]:
        counts: dict[int, int] = {root: 1}
        factors: dict[int, int] = {}
        for index in range(root, -1, -1):
            multiplicity = counts.pop(index, 0)
            if not multiplicity:
                continue
            current = self._nodes[index]
            if current.kind == "mul":
                for child in current.inputs:
                    counts[child] = counts.get(child, 0) + multiplicity
            elif current.kind == "pow":
                child = current.inputs[0]
                counts[child] = counts.get(child, 0) + multiplicity * current.value
            else:
                factors[index] = factors.get(index, 0) + multiplicity
        return factors

    def evaluate(self, node: Node) -> int:  # noqa: C901, PLR0912
        """Evaluate iteratively with a local memo, even when the retained cache is full.

        A zero exponent yields one without evaluating its base, including an
        inexact or zero-divisor expression. The bit guard uses conservative
        upper bounds and can reject a result that would fit.
        """
        root = self._check(node)
        local: dict[int, int] = {}
        work: list[tuple[str, int, bool]] = [("expr", root, False)]
        while work:
            kind, index, ready = work.pop()
            if kind == "div":
                if index in local:
                    continue
                numerator, denominator = self._nodes[index].inputs
                if not ready:
                    work.append(("div", index, True))
                    if denominator not in local:
                        work.append(("expr", denominator, False))
                    if numerator not in local:
                        work.append(("expr", numerator, False))
                    continue
                quotient, remainder = divmod(local[numerator], local[denominator])
                if remainder:
                    msg = "division is not exact"
                    raise ValueError(msg)
                local[index] = quotient
                continue
            if index in local:
                continue
            factors = self._factors(index)
            missing = [
                part for part in factors if self._nodes[part].kind == "div" and part not in local
            ]
            if missing:
                work.append(("expr", index, True))
                work.extend(("div", part, False) for part in missing)
                continue
            result = 1
            for part, exponent in factors.items():
                key = (part, exponent)
                if key in self._cache:
                    value = self._cache[key]
                    self.cache_hits += 1
                else:
                    current = self._nodes[part]
                    base = current.value if current.kind == "atom" else local[part]
                    if exponent == 2:  # noqa: PLR2004
                        self.squares += 1
                    value = self._remember(key, self._power_checked(base, exponent))
                result = self._multiply_checked(result, value)
            local[index] = result
        return local[root]
