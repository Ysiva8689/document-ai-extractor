# document-ai-extractor

A document AI pipeline that turns an invoice-like document into
structured JSON: it acquires the document's text (OCR for images, text
layer for PDFs), extracts fields with regex patterns, and validates the
result before emitting it.

## What it extracts

- `invoice_number`, `invoice_date` (normalized to ISO), `due_date`
- `vendor` (first line of the document)
- `currency`, `subtotal`, `tax`, `total`
- `line_items` (description / quantity / unit price) for lines in the
  form `Description   2 x $10.00`
- `validation_issues` — e.g. missing required fields, unparseable dates,
  or `subtotal + tax != total` beyond a 2-cent tolerance

## Text acquisition paths

| Input | Method |
|---|---|
| `.png/.jpg/.tif` | OCR via `pytesseract` (needs the `tesseract` binary) |
| `.pdf` | embedded text via `pypdf`; scanned PDFs report that OCR is needed |
| `.txt` | read directly — handy for testing extraction without an OCR engine |

**Graceful OCR fallback:** if the `tesseract` binary is not installed,
the tool does not crash. For an image input it looks for a sidecar file
with the same stem (`sample_invoice.txt` next to `sample_invoice.png`)
and runs extraction on that text, clearly labelling the method as
`fallback-sidecar-text` in the output and printing a note to stderr. If
no sidecar exists it reports how to install tesseract.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# optional, for OCR of images:
#   Ubuntu/Debian: sudo apt install tesseract-ocr
#   macOS:         brew install tesseract
```

## Usage

```bash
python extractor.py samples/sample_invoice.txt --pretty
python extractor.py samples/sample_invoice.png --pretty   # OCR or fallback
```

Example output (for the bundled sample invoice):

```json
{
  "source_file": "samples/sample_invoice.txt",
  "text_method": "text-file",
  "fields": {
    "invoice_number": "INV-2026-1042",
    "invoice_date": "2026-11-15",
    "due_date": "2026-12-15",
    "vendor": "Acme Office Supplies LLC",
    "currency": "USD",
    "subtotal": 308.98,
    "tax": 24.72,
    "total": 333.7,
    "line_items": [
      {"description": "Copy Paper A4 (case)", "quantity": 4, "unit_price": 32.5},
      {"description": "Wireless Mouse", "quantity": 2, "unit_price": 24.99},
      {"description": "USB-C Docking Station", "quantity": 1, "unit_price": 129.0}
    ]
  },
  "validation_issues": []
}
```

Regenerate the sample image from the sample text at any time:

```bash
python make_sample_image.py
```

## Design notes

- Extraction is deliberately rule-based (regex + validation): for
  invoices this is transparent, testable, and easy to extend — add a
  pattern in `extract_fields()` for a new field.
- The sample invoice is fictional and exists only to exercise the
  pipeline.

## License

MIT — see [LICENSE](LICENSE).
