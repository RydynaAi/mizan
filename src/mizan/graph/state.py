"""Graph state. Values are plain JSON-compatible data so checkpoints stay portable and safe."""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def merge_dicts(left: dict[str, Any] | None, right: dict[str, Any] | None) -> dict[str, Any]:
    return {**(left or {}), **(right or {})}


class MizanState(TypedDict, total=False):
    ticker: str
    as_of: str
    rounds: int
    bundle: dict[str, Any]
    reports: Annotated[dict[str, Any], merge_dicts]
    extra_facts: Annotated[list[dict[str, Any]], operator.add]
    debate: Annotated[list[dict[str, Any]], operator.add]
    round: int
    risk: dict[str, Any]
    decision: dict[str, Any]
    draft: dict[str, Any]
    verification: dict[str, Any]
    attempts: int
    final_report: dict[str, Any]
    language: str
    final_report_ar: dict[str, Any]
    verification_ar: dict[str, Any]
    progress: Annotated[list[dict[str, Any]], operator.add]
