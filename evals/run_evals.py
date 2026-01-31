from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from statistics import mean
from typing import Any

from evals.metrics.judge import llm_as_judge
from evals.metrics.numeric import numeric_exact_match
from evals.metrics.semantic import semantic_similarity
from evals.metrics.traceability import traceability_check
from evals.schemas import CaseResult, EvalCase, Report


def load_jsonl(path: Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        obj = json.loads(line)
        cases.append(
            EvalCase(
                case_id=str(obj["case_id"]),
                question=str(obj["question"]),
                answer=str(obj["answer"]),
                reference_answer=obj.get("reference_answer"),
                expected_numbers=[float(x) for x in obj.get("expected_numbers", [])],
                expected_units=[str(x) for x in obj.get("expected_units", [])],
                expected_nodes=[str(x) for x in obj.get("expected_nodes", [])],
                trace=obj.get("trace", {}) or {},
                source=obj.get("source", {}) or {},
            )
        )
    return cases


def compute_overall(metrics: list[dict[str, Any]]) -> float | None:
    scores = [m["score"] for m in metrics if m.get("score") is not None]
    return float(mean(scores)) if scores else None


def main() -> None:
    p = argparse.ArgumentParser(description="Run evaluation suite for insurance advisor answers.")
    p.add_argument("--dataset", type=Path, required=True, help="Path to JSONL dataset of eval cases")
    p.add_argument("--out", type=Path, default=Path("evals_out.json"), help="Output report JSON path")
    args = p.parse_args()

    cases = load_jsonl(args.dataset)
    results: list[CaseResult] = []

    for case in cases:
        metrics = [
            numeric_exact_match(case),
            semantic_similarity(case),
            traceability_check(case),
            llm_as_judge(case),
        ]
        metrics_dicts = [asdict(m) for m in metrics]
        overall = compute_overall(metrics_dicts)
        results.append(CaseResult(case_id=case.case_id, metrics=metrics, overall_score=overall))

    # Summary
    overall_scores = [r.overall_score for r in results if r.overall_score is not None]
    summary = {
        "cases": len(results),
        "avg_overall": float(mean(overall_scores)) if overall_scores else None,
    }

    report = Report(dataset_path=str(args.dataset), results=results, summary=summary)
    args.out.write_text(json.dumps(asdict(report), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote report: {args.out}")


if __name__ == "__main__":
    main()

