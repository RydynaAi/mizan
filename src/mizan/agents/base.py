"""Shared agent machinery: prompt loading, fact tables and citation checks."""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from mizan.facts import Fact, FactSet
from mizan.llm.base import ChatMessage, LLMProvider

PROMPTS = Path(__file__).parent / "prompts"
CITATION = re.compile(r"\[(F|S):([A-Za-z0-9_.\-]+)\]")
NUMBER = re.compile(r"(?<![A-Za-z_.:\-])[-+]?\d[\d,]*(?:\.\d+)?%?")

T = TypeVar("T", bound=BaseModel)


@cache
def load_prompt(name: str) -> str:
    """Read a prompt file, expanding `{{rules}}` with the shared rules."""
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    return text.replace("{{rules}}", (PROMPTS / "_rules.md").read_text(encoding="utf-8"))


def format_value(fact: Fact) -> str:
    """Human-readable value shown to the model next to the raw number."""
    v = fact.value
    if isinstance(v, str):
        return v
    if v is None:
        return "n/a"
    if fact.unit == "ratio":
        return f"{v:.4f} ({v * 100:.1f}%)"
    if fact.unit == "SAR" and abs(v) >= 1e6:
        return f"{v:,.0f} (SAR {v / 1e9:.2f} bn)" if abs(v) >= 1e9 else f"{v:,.0f}"
    if fact.unit in {"x", "index", "SAR/share"}:
        return f"{v:.2f}"
    return f"{v:,.4g}"


def fact_table(facts: Iterable[Fact]) -> str:
    """Compact table of facts for a prompt."""
    lines = ["id | label | value | unit | period"]
    for f in facts:
        lines.append(f"{f.id} | {f.label} | {format_value(f)} | {f.unit} | {f.period or '-'}")
    return "\n".join(lines)


def select(facts: FactSet, prefixes: Iterable[str]) -> list[Fact]:
    pre = tuple(prefixes)
    return [f for f in facts.facts if f.id.startswith(pre)]


def cited_ids(text: str) -> tuple[set[str], set[str]]:
    """Fact ids and source ids cited inline in text."""
    facts, sources = set(), set()
    for kind, ident in CITATION.findall(text):
        (facts if kind == "F" else sources).add(ident)
    return facts, sources


def strip_citations(text: str) -> str:
    return CITATION.sub("", text)


def check_claims(
    claims: list, known_facts: set[str], known_sources: set[str], warnings: list[str]
) -> None:
    """Drop unknown ids from claims in place and record warnings.

    Inline citations are merged into each claim's id lists so downstream checks see one set.
    """
    for claim in claims:
        inline_f, inline_s = cited_ids(claim.text)
        all_f = set(claim.fact_ids) | inline_f
        all_s = set(claim.source_ids) | inline_s
        unknown = (all_f - known_facts) | (all_s - known_sources)
        if unknown:
            warnings.append(f"Unknown citation(s) {sorted(unknown)} in: {claim.text[:80]}")
        claim.fact_ids = sorted(all_f & known_facts)
        claim.source_ids = sorted(all_s & known_sources)
        if NUMBER.search(strip_citations(claim.text)) and not claim.fact_ids:
            warnings.append(f"Number without a fact citation: {claim.text[:80]}")


class Agent:
    """Base agent. Subclasses set `name`, `prompt` and implement `run`."""

    name: str = "agent"
    prompt: str = ""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    max_tokens: int | None = None  # per-agent output budget; None uses the provider default

    def ask(self, user_content: str, schema: type[T]) -> T:
        messages = [
            ChatMessage(role="system", content=load_prompt(self.prompt)),
            ChatMessage(role="user", content=user_content),
        ]
        with self.llm.budget(self.max_tokens):
            return self.llm.structured(messages, schema)
