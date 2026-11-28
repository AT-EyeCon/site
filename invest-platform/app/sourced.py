"""Provenance for every number the app shows.

A `Source` says where a value came from, when that data was current (`as_of`) and when
we fetched it (`retrieved_at`). `kind` separates three things the UI must never blur:

- "verified":  read from a named external data source (Yahoo chart API, SEC EDGAR, FRED).
- "computed":  arithmetic we did over verified (or demo) inputs; inherits their sources.
- "demo":      synthetic data generated locally for offline use and tests. Never real.

AI-written text is not a Source; it is labelled separately as an interpretation.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


def utcnow() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Source:
    name: str
    kind: str  # verified | computed | demo
    as_of: str | None = None
    url: str | None = None
    retrieved_at: str = field(default_factory=utcnow)
    note: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class Fact:
    """One cited claim: a label, a value and the source behind it."""

    label: str
    value: object
    source: Source
    unit: str | None = None

    def to_dict(self) -> dict:
        d = {"label": self.label, "value": self.value, "source": self.source.to_dict()}
        if self.unit:
            d["unit"] = self.unit
        return d
