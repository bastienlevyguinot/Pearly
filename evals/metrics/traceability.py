from __future__ import annotations

from evals.schemas import EvalCase, MetricResult


def traceability_check(case: EvalCase) -> MetricResult:
    """
    Verify that expected nodes/labels were consulted, based on a trace payload.

    Convention (very simple):
    - case.trace["consulted_nodes"] = ["nodeA", "nodeB", ...]
    """

    if not case.expected_nodes:
        return MetricResult(
            name="traceability",
            score=None,
            passed=None,
            details={"reason": "no expected_nodes provided"},
        )

    consulted = case.trace.get("consulted_nodes", [])
    if not isinstance(consulted, list):
        consulted = []
    consulted_set = {str(x) for x in consulted}

    missing = [n for n in case.expected_nodes if n not in consulted_set]
    passed = len(missing) == 0
    return MetricResult(
        name="traceability",
        score=1.0 if passed else 0.0,
        passed=passed,
        details={"consulted_nodes": sorted(consulted_set), "expected_nodes": case.expected_nodes, "missing": missing},
    )

