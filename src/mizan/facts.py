"""Citable facts. Every number in a report must map to one of these by id."""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Unit = Literal[
    "SAR",
    "SAR/share",
    "ratio",
    "x",
    "pct_points",
    "count",
    "shares",
    "index",
    "score",
    "text",
    "date",
]


class Fact(BaseModel):
    """A single computed or sourced value, valid on `as_of`."""

    id: str
    label: str
    value: float | str | None
    unit: Unit
    as_of: date
    period: str | None = None
    source: str
    source_url: str | None = None
    method: str | None = None


class Source(BaseModel):
    """An external document a claim can cite."""

    id: str
    kind: Literal["news", "dataset", "filing", "web"]
    title: str | None = None
    url: str
    publisher: str | None = None
    published_at: datetime | None = None


class FactSet(BaseModel):
    facts: list[Fact] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)

    def add(
        self,
        id: str,
        label: str,
        value: float | str | None,
        unit: Unit,
        as_of: date,
        source: str,
        **extra: str | None,
    ) -> None:
        """Add a fact, skipping missing or non-finite numbers."""
        if value is None:
            return
        if isinstance(value, float) and not math.isfinite(value):
            return
        self.facts.append(
            Fact(id=id, label=label, value=value, unit=unit, as_of=as_of, source=source, **extra)
        )

    def by_id(self) -> dict[str, Fact]:
        return {f.id: f for f in self.facts}

    def merge(self, other: FactSet) -> FactSet:
        facts = {**self.by_id(), **other.by_id()}
        sources = {s.id: s for s in [*self.sources, *other.sources]}
        return FactSet(facts=list(facts.values()), sources=list(sources.values()))
