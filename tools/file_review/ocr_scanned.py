"""OCR the scanned pages of extracted PDFs that have at most MAX_PAGES scanned pages.

Usage: python ocr_scanned.py --work <work folder> [MAX_PAGES]   (default 15)

Rewrites text/<id>.txt for those documents with '[OCR]' page text and marks the manifest entry
method '... + OCR'. Long scans (old master agreements, for example) are skipped and stay flagged as scanned.
Needs the optional packages pymupdf, pytesseract and Pillow, and the Tesseract program itself: on PATH, or
named by the TESSERACT_CMD environment variable.
"""
import json
import os
import shutil
import sys
import time

import fitz
import pytesseract
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import WORK as HERE, require_root, strip_work_args  # noqa: E402

SRC = require_root()
_tess = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract")
if not _tess:
    sys.exit("Tesseract was not found: put it on PATH or set the TESSERACT_CMD environment variable")
pytesseract.pytesseract.tesseract_cmd = _tess
_a = strip_work_args(sys.argv[1:])
MAX_PAGES = int(_a[0]) if _a else 15
man_path = os.path.join(HERE, "text_manifest.json")
man = json.load(open(man_path, encoding="utf-8"))

todo = [(k, v) for k, v in man.items() if v.get("scanned_pages") and len(v["scanned_pages"]) <= MAX_PAGES
        and "OCR" not in v.get("method", "")]
print("docs", len(todo), "pages", sum(len(v["scanned_pages"]) for _, v in todo), flush=True)
t0 = time.time()
for i, (k, v) in enumerate(todo):
    try:
        doc = fitz.open(os.path.join(SRC, v["rel"]))
        out = []
        for n, page in enumerate(doc):
            t = page.get_text("text") or ""
            if n + 1 in v["scanned_pages"]:
                pix = page.get_pixmap(dpi=200)
                img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                t = "[OCR]\n" + pytesseract.image_to_string(img)
            out.append(f"=== page {n + 1} ===\n{t}")
        doc.close()
        text = "\n".join(out)[:120_000]
        with open(os.path.join(HERE, "text", k + ".txt"), "w", encoding="utf-8") as fh:
            fh.write(f"SOURCE: {v['rel']}\n\n{text}")
        v["method"] = v.get("method", "text layer") + " + OCR"
        v["chars"] = len(text)
    except Exception as exc:  # noqa: BLE001
        v["ocr_error"] = f"{type(exc).__name__}: {exc}"[:200]
    print(i, round(time.time() - t0), "s", v["rel"][:80], flush=True)
    if i % 10 == 9:
        json.dump(man, open(man_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
json.dump(man, open(man_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("done", round(time.time() - t0), "s")
