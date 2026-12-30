from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class _Override:
    base: str
    slot: str
    child: str
    geometry: dict
    spans: tuple
    line: int
