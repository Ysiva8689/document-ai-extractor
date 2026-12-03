"""Document AI extractor: invoice-like document -> structured JSON.

Pipeline:
  1. Text acquisition
       - image (.png/.jpg/.tif)  -> OCR with pytesseract (if the tesseract
         binary is installed); if it is missing, a clear fallback message is
         printed and, when a same-stem .txt file exists, that text is used.
       - PDF                     -> embedded text via pypdf first; if the PDF
         has no embedded text layer, falls back to OCR guidance.
       - plain text (.txt)       -> read directly (useful for testing the
         extraction logic without an OCR engine).
  2. Field extraction (regex)
       invoice number, invoice date, due date, vendor (first line),
       currency, subtotal, tax, total, and simple line items.
  3. Validation
       - amounts parsed to floats; total ~= subtotal + tax checked
       - date normalized to ISO format when parseable
       - missing required fields reported in the output

Usage:
    python extractor.py samples/sample_invoice.txt
    python extractor.py samples/sample_invoice.png --pretty
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path


# --------------------------------------------------------------------------
# 1. Text acquisition
# --------------------------------------------------------------------------
def ocr_image(path: Path) -> str | None:
    """OCR an image with pytesseract; return None if tesseract is missing."""
    import shutil

    if shutil.which("tesseract") is None:
        return None
    import pytesseract
    from PIL import Image

    return pytesseract.image_to_string(Image.open(path))


def text_from_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def acquire_text(path: str | Path) -> tuple[str, str]:
    """Return (text, method) where method records how the text was obtained."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    suffix = path.suffix.lower()

    if suffix == ".txt":
        return path.read_text(encoding="utf-8"), "text-file"

    if suffix == ".pdf":
        text = text_from_pdf(path)
        if text.strip():
            return text, "pdf-text-layer"
        return "", "pdf-no-text-layer (scanned PDF: install tesseract and OCR the pages)"

    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}:
        text = ocr_image(path)
        if text is not None:
            return text, "ocr-pytesseract"
        sidecar = path.with_suffix(".txt")
        if sidecar.exists():
            print(
                "[fallback] tesseract binary not found - using sidecar text "
                f"file {sidecar.name} so the extraction logic can still run.",
                file=sys.stderr,
            )
            return sidecar.read_text(encoding="utf-8"), "fallback-sidecar-text"
        print(
            "[fallback] tesseract binary not found and no sidecar .txt file "
            "exists. Install tesseract (e.g. `apt install tesseract-ocr` or "
            "`brew install tesseract`) to OCR images.",
            file=sys.stderr,
        )
        return "", "ocr-unavailable"

    raise ValueError(f"Unsupported file type: {suffix}")


# --------------------------------------------------------------------------
# 2. Field extraction
# --------------------------------------------------------------------------
MONEY = r"\$?\s?([\d,]+\.\d{2})"


def _money(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text, re.IGNORECASE)
    if not m:
        return None
    return float(m.group(1).replace(",", ""))


def _parse_date(raw: str) -> str | None:
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%B %d, %Y", "%b %d, %Y",
                "%d %B %Y", "%m-%d-%Y"):
        try:
            return datetime.strptime(raw.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def extract_fields(text: str) -> dict:
    fields: dict = {}

    m = re.search(r"invoice\s*(?:no\.?|number|#)\s*[:#]?\s*([A-Za-z0-9\-]+)",
                  text, re.IGNORECASE)
    fields["invoice_number"] = m.group(1) if m else None

    m = re.search(r"invoice\s*date\s*[:#]?\s*([A-Za-z0-9,/\- ]+)", text, re.IGNORECASE)
    fields["invoice_date"] = _parse_date(m.group(1)) if m else None
    fields["invoice_date_raw"] = m.group(1).strip() if m else None

    m = re.search(r"due\s*date\s*[:#]?\s*([A-Za-z0-9,/\- ]+)", text, re.IGNORECASE)
    fields["due_date"] = _parse_date(m.group(1)) if m else None

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    fields["vendor"] = lines[0] if lines else None

    fields["currency"] = "USD" if "$" in text else None
    fields["subtotal"] = _money(r"subtotal\s*[:#]?\s*" + MONEY, text)
    fields["tax"] = _money(r"(?:tax|vat|gst)\s*(?:\([\d.]+%\)\s*)?[:#]?\s*" + MONEY, text)
    fields["total"] = _money(r"(?<![A-Za-z])(?:total\s*due|amount\s*due|total)\s*[:#]?\s*" + MONEY, text)

    # Simple line items: "Description .... 2 x $10.00" or "Description  $20.00"
    items = []
    item_re = re.compile(
        r"^(.{3,60}?)\s{2,}(\d+)\s*x\s*" + MONEY + r"\s*$", re.MULTILINE
    )
    for desc, qty, price in item_re.findall(text):
        items.append({
            "description": desc.strip(),
            "quantity": int(qty),
            "unit_price": float(price.replace(",", "")),
        })
    fields["line_items"] = items
    return fields


# --------------------------------------------------------------------------
# 3. Validation
# --------------------------------------------------------------------------
def validate(fields: dict) -> list[str]:
    issues: list[str] = []
    for required in ("invoice_number", "total"):
        if fields.get(required) is None:
            issues.append(f"missing required field: {required}")
    sub, tax, total = fields.get("subtotal"), fields.get("tax"), fields.get("total")
    if None not in (sub, tax, total):
        if abs((sub + tax) - total) > 0.02:
            issues.append(
                f"amount check failed: subtotal {sub} + tax {tax} != total {total}"
            )
    if fields.get("invoice_date_raw") and fields.get("invoice_date") is None:
        issues.append(f"unparseable invoice date: {fields['invoice_date_raw']!r}")
    return issues


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract structured fields from an invoice")
    parser.add_argument("file", help="Invoice image, PDF, or .txt file")
    parser.add_argument("--pretty", action="store_true", help="Pretty-print the JSON")
    args = parser.parse_args(argv)

    text, method = acquire_text(args.file)
    if not text.strip():
        print(json.dumps({"source_file": str(args.file), "text_method": method,
                          "error": "no text could be acquired from the document"}))
        return 1

    fields = extract_fields(text)
    result = {
        "source_file": str(args.file),
        "text_method": method,
        "fields": fields,
        "validation_issues": validate(fields),
    }
    print(json.dumps(result, indent=2 if args.pretty else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
