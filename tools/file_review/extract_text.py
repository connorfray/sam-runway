"""Extract text from the files selected in inventory.json (new documents only, one copy per name and size).

Usage: python extract_text.py --work <work folder> [--all] [--ocr] [--folders "A,B,C"]
  default: only files that are NOT already in the compare folders
  --all   : every unique document, including ones the compare folders already hold
  --ocr   : OCR scanned PDF pages with Tesseract while extracting (slow; off by default, see ocr_scanned.py)

Needs the optional packages pymupdf (PDF), python-docx (Word), openpyxl (Excel) and extract-msg (Outlook .msg);
a file type whose package is missing is recorded with an error and skipped. Paths that contain any text listed
in collection.json "exclude_paths" are not read.

Writes text/<id>.txt (pages delimited '=== page N ===') and text_manifest.json:
  {id: {rel, folder, ext, method, pages, scanned_pages, chars, error}}
The id is the SHA-1 of the inventory key (name|size). Read-only on the source folders.
"""
import email
import email.policy
import json
import hashlib
import os
import shutil
import sys
import time
import zipfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import WORK as HERE, EXCLUDE_PATHS, INVENTORY_FILE, require_root, strip_work_args  # noqa: E402

SRC = require_root()
# Tesseract: the TESSERACT_CMD environment variable, else whatever "tesseract" is on PATH
TESS = os.environ.get("TESSERACT_CMD") or shutil.which("tesseract") or ""
OUT = os.path.join(HERE, "text")
os.makedirs(OUT, exist_ok=True)
MAX_CHARS = 120_000
MIN_PAGE_CHARS = 40

args = strip_work_args(sys.argv[1:])
ALL = "--all" in args
OCR = "--ocr" in args
only_folders = None
if "--folders" in args:
    only_folders = {f.strip().lower() for f in args[args.index("--folders") + 1].split(",") if f.strip()}

inv = json.load(open(os.path.join(HERE, INVENTORY_FILE), encoding="utf-8"))
man_path = os.path.join(HERE, "text_manifest.json")
manifest = json.load(open(man_path, encoding="utf-8")) if os.path.exists(man_path) else {}


def pdf_text(path):
    import fitz  # pymupdf
    doc = fitz.open(path)
    out, scanned = [], []
    try:
        for i, page in enumerate(doc):
            t = page.get_text("text") or ""
            if len(t.strip()) < MIN_PAGE_CHARS:
                scanned.append(i + 1)
                if OCR and TESS:
                    try:
                        import pytesseract
                        from PIL import Image
                        pytesseract.pytesseract.tesseract_cmd = TESS
                        pix = page.get_pixmap(dpi=300)
                        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                        t = "[OCR]\n" + pytesseract.image_to_string(img)
                    except Exception as exc:  # noqa: BLE001
                        t = f"[OCR failed: {exc}]"
            out.append(f"=== page {i + 1} ===\n{t}")
        return "\n".join(out), len(doc), scanned
    finally:
        doc.close()


def docx_text(path):
    import docx
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for ti, table in enumerate(d.tables):
        parts.append(f"--- table {ti + 1} ---")
        for row in table.rows:
            cells = []
            for c in row.cells:
                v = c.text.strip().replace("\n", " ")
                if not cells or cells[-1] != v:
                    cells.append(v)
            parts.append(" | ".join(cells))
    return "\n".join(parts), None, []


def xlsx_text(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    parts = []
    try:
        for ws in wb.worksheets:
            parts.append(f"=== sheet {ws.title} ===")
            n = 0
            for row in ws.iter_rows(values_only=True):
                if not any(v is not None and str(v).strip() for v in row):
                    continue
                parts.append("\t".join("" if v is None else str(v) for v in row))
                n += 1
                if n >= 400:
                    parts.append("[... more rows not extracted]")
                    break
    finally:
        wb.close()
    return "\n".join(parts), None, []


def msg_text(path):
    import extract_msg
    m = extract_msg.Message(path)
    try:
        atts = [getattr(a, "longFilename", None) or getattr(a, "shortFilename", None) or "?" for a in (m.attachments or [])]
        head = f"From: {m.sender}\nTo: {m.to}\nCc: {m.cc}\nDate: {m.date}\nSubject: {m.subject}\nAttachments: {atts}\n\n"
        return head + (m.body or ""), None, []
    finally:
        m.close()


def eml_text(path):
    with open(path, "rb") as fh:
        msg = email.message_from_binary_file(fh, policy=email.policy.default)
    body = msg.get_body(preferencelist=("plain", "html"))
    text = body.get_content() if body else ""
    atts = [p.get_filename() for p in msg.iter_attachments()]
    head = f"From: {msg['from']}\nTo: {msg['to']}\nDate: {msg['date']}\nSubject: {msg['subject']}\nAttachments: {atts}\n\n"
    return head + text, None, []


def zip_text(path):
    with zipfile.ZipFile(path) as z:
        return "ZIP CONTENTS:\n" + "\n".join(f"{i.file_size}\t{i.filename}" for i in z.infolist()[:500]), None, []


def conv_text(path):
    """.doc/.xls/.ppt/.rtf are converted to text by Word/Excel/PowerPoint beforehand (convert_office.ps1)."""
    raise RuntimeError("resolved per record")


HANDLERS = {"pdf": ("text layer", pdf_text), "docx": ("docx", docx_text), "xlsx": ("xlsx", xlsx_text),
            "xlsm": ("xlsx", xlsx_text), "msg": ("email (msg)", msg_text), "eml": ("email (eml)", eml_text),
            "zip": ("zip listing", zip_text), "doc": ("Word conversion", conv_text), "xls": ("Excel conversion", conv_text),
            "ppt": ("PowerPoint conversion", conv_text), "rtf": ("Word conversion", conv_text)}

# collection.json "exclude_paths": text that marks paths not worth reading (chat exports, template libraries);
# matched case-insensitively against "/" + the relative path, so "/Chat exports/" matches the folder at any depth
EXCLUDE = [x.lower() for x in EXCLUDE_PATHS]
MAX_BYTES = 60 * 1024 * 1024

todo, seen = [], set()
for rec in inv["files"]:
    if "key" not in rec:
        continue
    rec["sha1"] = hashlib.sha1(rec["key"].encode("utf-8")).hexdigest()  # id from name+size (no download)
    if rec["sha1"] in seen or not rec.get("canonical", True):
        continue
    if not ALL and not rec.get("new"):
        continue
    if only_folders and rec["folder"].lower() not in only_folders:
        continue
    if any(x in "/" + rec["rel"].lower() for x in EXCLUDE) or rec["size"] > MAX_BYTES or rec["ext"] not in HANDLERS:
        continue
    seen.add(rec["sha1"])
    if rec["sha1"] in manifest and not manifest[rec["sha1"]].get("error"):
        continue
    todo.append(rec)
print("to extract:", len(todo), flush=True)

t0 = time.time()
for i, rec in enumerate(todo):
    path = os.path.join(SRC, rec["rel"])
    entry = {"rel": rec["rel"], "folder": rec["folder"], "ext": rec["ext"], "size": rec["size"]}
    h = HANDLERS.get(rec["ext"])
    if not h:
        entry.update(method="not extracted (type)", chars=0)
    else:
        try:
            if rec["ext"] in ("doc", "xls", "ppt", "rtf"):
                cp = os.path.join(HERE, "conv", rec["sha1"] + ".txt")
                if not os.path.exists(cp):
                    raise FileNotFoundError("not converted (Office conversion failed or skipped)")
                text, pages, scanned = open(cp, encoding="utf-8", errors="replace").read(), None, []
            else:
                text, pages, scanned = h[1](path)
            text = text[:MAX_CHARS]
            with open(os.path.join(OUT, rec["sha1"] + ".txt"), "w", encoding="utf-8") as fh:
                fh.write(f"SOURCE: {rec['rel']}\n\n{text}")
            entry.update(method=h[0] + (" + OCR" if scanned and OCR else ""), pages=pages, scanned_pages=scanned,
                         chars=len(text))
        except Exception as exc:  # noqa: BLE001
            entry.update(method=h[0], error=f"{type(exc).__name__}: {exc}"[:300], chars=0)
    manifest[rec["sha1"]] = entry
    if i % 100 == 0:
        json.dump(manifest, open(man_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print(i, round(time.time() - t0, 1), "s", flush=True)
json.dump(manifest, open(man_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("done", len(todo), round(time.time() - t0, 1), "s")
