from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

# Allow running as `python scripts/parse_all_txts.py ...` from repo root.
# When executing a script inside `scripts/`, Python puts `scripts/` on sys.path,
# not the repository root, so `parsers.*` imports would fail without this.
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from parsers.oda_tableau_garanties import parse_oda_tableau_garanties_text  # noqa: E402
from parsers.ref125_bareme import parse_ref125_text  # noqa: E402


def is_effectively_empty(text: str) -> bool:
    # Cas typique: extraction qui donne surtout des "•"
    meaningful = re.findall(r"[A-Za-zÀ-ÿ0-9]", text)
    return len(meaningful) < 50


def parse_txt(path: Path, text: str) -> Optional[dict[str, Any]]:
    """
    Essaie les parseurs connus et retourne un dict JSON-serializable.
    """

    # Ref125
    if "Ref125" in path.name or "BAREME_CCN 52" in path.name:
        parsed = parse_ref125_text(text)
        return {
            "doc_type": "CCN52_REF125_BAREME",
            "source_txt": str(path),
            "counts": {
                "offers": len(parsed.offers),
                "pricing_rules": len(parsed.pricing_rules),
                "guarantees": len(parsed.guarantees),
            },
            "offers": [asdict(o) for o in parsed.offers],
            "guarantees": [asdict(g) for g in parsed.guarantees],
            "pricing_rules": [asdict(r) for r in parsed.pricing_rules],
        }

    # ODA tableaux garanties (AM/HAM)
    if "ODA_Tableau de garanties" in path.name or "Tableau des garanties" in text[:500]:
        parsed = parse_oda_tableau_garanties_text(text)
        if parsed:
            return {
                "doc_type": parsed.doc_type,
                "source_txt": str(path),
                "regime": parsed.regime,
                "counts": {"rows": len(parsed.rows)},
                "rows": [asdict(r) for r in parsed.rows],
            }

    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse all extracted .txt files under the corpus into JSON.")
    parser.add_argument(
        "root",
        type=Path,
        nargs="?",
        default=Path("Corpus_Offres-Produits_AGRICA"),
        help="Root directory to search for .txt (default: Corpus_Offres-Produits_AGRICA)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("parsed"),
        help="Directory to write JSON outputs (default: parsed/)",
    )
    args = parser.parse_args()

    root: Path = args.root
    if not root.exists():
        raise SystemExit(f"Root not found: {root}")

    txts = sorted(root.rglob("*.txt"))
    if not txts:
        print(f"No .txt found under: {root} (run extraction first)")
        return

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    ok = 0
    skipped = 0
    empty = 0
    failed = 0

    for idx, txt_path in enumerate(txts, start=1):
        rel = txt_path.relative_to(root)
        try:
            text = txt_path.read_text(encoding="utf-8")
        except Exception:
            failed += 1
            print(f"[{idx}/{len(txts)}] FAIL read {rel}")
            continue

        if is_effectively_empty(text):
            empty += 1
            print(f"[{idx}/{len(txts)}] EMPTY {rel} (OCR likely required)")
            continue

        parsed = parse_txt(txt_path, text)
        if parsed is None:
            skipped += 1
            print(f"[{idx}/{len(txts)}] SKIP {rel} (no parser yet)")
            continue

        out_path = out_dir / (str(rel) + ".json")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
        ok += 1
        print(f"[{idx}/{len(txts)}] OK   {rel} -> {out_path.relative_to(out_dir)}")

    print("\n--- SUMMARY ---")
    print(f"TXT: {len(txts)} | OK: {ok} | SKIP: {skipped} | EMPTY: {empty} | FAIL: {failed}")


if __name__ == "__main__":
    main()

