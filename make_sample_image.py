"""Render samples/sample_invoice.txt to samples/sample_invoice.png.

Lets the OCR path be exercised on a real image wherever the tesseract
binary is installed. Run once:  python make_sample_image.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
text = (HERE / "samples" / "sample_invoice.txt").read_text(encoding="utf-8")

lines = text.splitlines()
img = Image.new("RGB", (900, 40 + 26 * len(lines)), "white")
draw = ImageDraw.Draw(img)
for i, line in enumerate(lines):
    draw.text((30, 20 + 26 * i), line, fill="black")

out = HERE / "samples" / "sample_invoice.png"
img.save(out)
print(f"wrote {out}")
