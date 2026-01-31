from __future__ import annotations

from evals.schemas import EvalCase, MetricResult


def llm_as_judge(case: EvalCase) -> MetricResult:
    """
    Placeholder for LLM-as-a-judge.

    You said you already have code to connect to LLMs. Instead of hardcoding a provider here,
    we standardize the interface:
      input: EvalCase (question, answer, source)
      output: MetricResult with score 0..1 and details (rubric, raw)

    For now: returns None so your eval pipeline runs without external dependencies.
    """

    return MetricResult(
        name="llm_as_judge",
        score=None,
        passed=None,
        details={
            "reason": "not configured",
            "expected_integration": "plug your judge call here and return score 0..1",
        },
    )

