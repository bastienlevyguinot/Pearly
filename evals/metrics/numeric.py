from __future__ import annotations

import math
import re
from dataclasses import asdict
from typing import Any, Optional

from evals.schemas import EvalCase, MetricResult


_NUM_RE = re.compile(
    r"(?P<num>-?\d+(?:[.,]\d+)?)\s*(?P<unit>%\s*PMSS|%|€|eur|euros)?",
    flags=re.IGNORECASE,
)


def _to_float(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", "."))
    except Exception:
        return None


def extract_numbers(text: str) -> list[float]:
    out: list[float] = []
    for m in _NUM_RE.finditer(text):
        num = _to_float(m.group("num"))
        if num is None:
            continue
        out.append(num)
    return out


def _match_expected(
    found: list[float],
    expected: list[float],
    abs_tol: float,
    rel_tol: float,
) -> dict[str, Any]:
    found_remaining = found[:]
    matches: list[dict[str, Any]] = []
    missing: list[float] = []

    for exp in expected:
        best_idx = None
        best_val = None
        for i, v in enumerate(found_remaining):
            if math.isclose(v, exp, abs_tol=abs_tol, rel_tol=rel_tol):
                best_idx = i
                best_val = v
                break
        if best_idx is None:
            missing.append(exp)
        else:
            matches.append({"expected": exp, "found": best_val})
            found_remaining.pop(best_idx)

    return {"matches": matches, "missing": missing, "found": found, "expected": expected}


def numeric_exact_match(
    case: EvalCase,
    abs_tol: float = 1e-6,
    rel_tol: float = 1e-6,
    require_all: bool = True,
) -> MetricResult:
    """
    Critical insurance metric: ensure the answer contains the expected numbers.
    """

    if not case.expected_numbers:
        return MetricResult(
            name="numeric_exact_match",
            score=None,
            passed=None,
            details={"reason": "no expected_numbers provided"},
        )

    found = extract_numbers(case.answer)
    match = _match_expected(found, case.expected_numbers, abs_tol=abs_tol, rel_tol=rel_tol)

    passed = len(match["missing"]) == 0 if require_all else len(match["matches"]) > 0
    score = 1.0 if passed else 0.0

    return MetricResult(
        name="numeric_exact_match",
        score=score,
        passed=passed,
        details=match,
    )

