"""Explicit bit-ordering conventions shared by QUBO, Ising and future QAOA code.

Canonical representation in this project: character 0 (the leftmost character)
is variable 0. Qiskit's measurement strings use the opposite convention
(qubit 0 is the rightmost character), so converters live here and are tested
instead of being rediscovered inside the quantum solver later.
"""

from __future__ import annotations

from collections.abc import Iterable


def validate_bitstring(bitstring: str, expected_length: int | None = None) -> str:
    """Validate a canonical binary string (index 0 on the left)."""
    if expected_length is not None and len(bitstring) != expected_length:
        raise ValueError(
            f"bitstring {bitstring!r} has length {len(bitstring)}, expected {expected_length}"
        )
    if any(bit not in {"0", "1"} for bit in bitstring):
        raise ValueError(f"bitstring {bitstring!r} contains characters other than 0 and 1")
    return bitstring


def decode_canonical_bitstring(
    bitstring: str, expected_length: int | None = None
) -> tuple[int, ...]:
    """Return the indices whose canonical bit is 1, in ascending order."""
    validate_bitstring(bitstring, expected_length)
    return tuple(index for index, bit in enumerate(bitstring) if bit == "1")


def canonical_bitstring_from_indices(indices: Iterable[int], num_variables: int) -> str:
    """Build a canonical bitstring of fixed length from selected variable indices."""
    if num_variables <= 0:
        raise ValueError("num_variables must be positive")
    selected = set(indices)
    for index in selected:
        if not 0 <= index < num_variables:
            raise ValueError(f"variable index {index} is outside 0..{num_variables - 1}")
    return "".join("1" if index in selected else "0" for index in range(num_variables))


def qiskit_measurement_to_canonical(measurement: str, expected_length: int | None = None) -> str:
    """Convert a Qiskit-style MSB-left bitstring to canonical variable order.

    In Qiskit, a measured string of length n places qubit n-1 at position 0 and
    qubit 0 at position n-1. Reversing it puts variable 0 on the left.
    """
    validate_bitstring(measurement, expected_length)
    return measurement[::-1]


def canonical_to_qiskit_measurement(canonical: str, expected_length: int | None = None) -> str:
    """Convert a canonical bitstring into the display order Qiskit emits."""
    validate_bitstring(canonical, expected_length)
    return canonical[::-1]
