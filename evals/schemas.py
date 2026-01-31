from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class EvalCase:
    """
    One evaluation example.

    Minimal fields:
    - case_id, question, answer

    Optional fields:
    - reference_answer: ground truth text (FAQ, curated answer)
    - expected_numbers: list of numbers that must appear in answer (critical numeric validation)
    - expected_units: list of units to pair with numbers (e.g. "%", "€", "% PMSS") - optional
    - expected_nodes: list of node IDs that should have been consulted (traceability)
    - trace: free-form trace object (e.g. {"consulted_nodes":[...]} or log path)
    - source: free-form source object (e.g. extracted PDF text snippet or JSON node)
    """

    case_id: str
    question: str
    answer: str
    reference_answer: Optional[str] = None
    expected_numbers: list[float] = field(default_factory=list)
    expected_units: list[str] = field(default_factory=list)
    expected_nodes: list[str] = field(default_factory=list)
    trace: dict[str, Any] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MetricResult:
    name: str
    score: Optional[float]
    passed: Optional[bool]
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    metrics: list[MetricResult]
    overall_score: Optional[float]


@dataclass(frozen=True)
class Report:
    """
    Top-level report returned by the runner.
    """

    dataset_path: str
    results: list[CaseResult]
    summary: dict[str, Any]

