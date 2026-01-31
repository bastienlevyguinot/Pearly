from __future__ import annotations

import argparse
from pathlib import Path

from pypdf import PdfReader


def extract_text(pdf_path: Path) -> str:
    reader = PdfReader(str(pdf_path))
    parts: list[str] = []
    for i, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        parts.append(f"\n\n--- PAGE {i} ---\n{text}")
    return "".join(parts).strip() + "\n"


def should_skip(pdf_path: Path, out_path: Path, force: bool) -> bool:
    if force:
        return False
    if not out_path.exists():
        return False
    return out_path.stat().st_mtime >= pdf_path.stat().st_mtime


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract all PDFs under a directory into .txt files.")
    parser.add_argument(
        "root",
        type=Path,
        nargs="?",
        default=Path("Corpus_Offres-Produits_AGRICA"),
        help="Root directory to search for PDFs (default: Corpus_Offres-Produits_AGRICA)",
    )
    parser.add_argument("--force", action="store_true", help="Re-extract even if .txt is newer than .pdf")
    args = parser.parse_args()

    root: Path = args.root
    if not root.exists():
        raise SystemExit(f"Root not found: {root}")

    pdfs = sorted(root.rglob("*.pdf"))
    if not pdfs:
        print(f"No PDFs found under: {root}")
        return

    ok = 0
    skipped = 0
    failed = 0
    failures: list[str] = []

    for idx, pdf in enumerate(pdfs, start=1):
        out = pdf.with_suffix(".txt")
        rel = pdf.relative_to(root)
        if should_skip(pdf, out, force=args.force):
            skipped += 1
            print(f"[{idx}/{len(pdfs)}] SKIP {rel}")
            continue

        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(extract_text(pdf), encoding="utf-8")
            ok += 1
            print(f"[{idx}/{len(pdfs)}] OK   {rel} -> {out.name}")
        except Exception as e:
            failed += 1
            failures.append(f"{rel}: {type(e).__name__}: {e}")
            print(f"[{idx}/{len(pdfs)}] FAIL {rel} ({type(e).__name__})")

    print("\n--- SUMMARY ---")
    print(f"PDFs: {len(pdfs)} | OK: {ok} | SKIP: {skipped} | FAIL: {failed}")
    if failures:
        print("\nFailures:")
        for line in failures:
            print(f"- {line}")


if __name__ == "__main__":
    main()

