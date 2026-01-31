from __future__ import annotations

import math
import re
from typing import Optional

from evals.schemas import EvalCase, MetricResult


def _tokenize(s: str) -> set[str]:
    s = s.lower()
    s = re.sub(r"[^a-zàâçéèêëîïôûùüÿ0-9]+", " ", s)
    toks = {t for t in s.split() if len(t) >= 3}
    return toks


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def semantic_similarity(case: EvalCase) -> MetricResult:
    """
    Lightweight semantic similarity (no external deps): Jaccard over token sets.

    If you later install sentence-transformers / bertscore, you can replace this scorer.
    """

    if not case.reference_answer:
        return MetricResult(
            name="semantic_similarity",
            score=None,
            passed=None,
            details={"reason": "no reference_answer provided"},
        )

    a = _tokenize(case.answer)
    b = _tokenize(case.reference_answer)
    score = _jaccard(a, b)

    # Default threshold is intentionally low; treat as "soft" metric.
    passed = score >= 0.2
    return MetricResult(
        name="semantic_similarity",
        score=float(score),
        passed=passed,
        details={"threshold": 0.2, "token_counts": {"answer": len(a), "reference": len(b)}},
    )

