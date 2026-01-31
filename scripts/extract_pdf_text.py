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


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract text from a PDF into a .txt file.")
    parser.add_argument("pdf", type=Path, help="Path to PDF")
    parser.add_argument("--out", type=Path, default=None, help="Output .txt path (default: <pdf>.txt)")
    args = parser.parse_args()

    pdf_path: Path = args.pdf
    if not pdf_path.exists():
        raise SystemExit(f"PDF not found: {pdf_path}")

    out_path: Path = args.out if args.out else pdf_path.with_suffix(".txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)

    out_path.write_text(extract_text(pdf_path), encoding="utf-8")
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()

