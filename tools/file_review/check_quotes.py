"""Check that every cited quote in a review results file appears in the cited document text.

Usage: python check_quotes.py <work folder>/results/batch_NN.json
The document text is read from the "text" folder beside the results folder.
Matching is on normalized text (lower case, letters and digits only, whitespace collapsed), so line
breaks, punctuation, and OCR spacing differences do not cause false failures. A quote passes if its
normalized form, or 90% of its normalized words in order as one window, is found in the document.
Prints failures and writes <file>.quotecheck.json: {"checked": n, "failed": [{section, index, doc_id, quote, why}]}.
"""
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
HERE = os.path.dirname(os.path.abspath(__file__))
TEXT_DIR = os.path.join(HERE, "text")  # main() points this at <work>/text, beside the results folder
SECTIONS = ("instruments", "verifications", "gaps_closed", "additions", "insights")
_cache = {}


def norm(s):
    s = str(s or "").lower().replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')  # curly quotes
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9$.,%/ ]+", " ", s)).strip()


def words(s):
    return re.findall(r"[a-z0-9]+", s.lower())


def doc_text(doc_id):
    if doc_id not in _cache:
        p = os.path.join(TEXT_DIR, f"{doc_id}.txt")
        _cache[doc_id] = open(p, encoding="utf-8").read() if os.path.exists(p) else None
    return _cache[doc_id]


def found(quote, text):
    nq, nt = norm(quote), norm(text)
    if nq and nq in nt:
        return True
    qw, tw = words(quote), words(text)
    if len(qw) < 4:
        return " ".join(qw) in " ".join(tw)
    # fuzzy: a window of the document containing >= 90% of the quote words in order
    first = {w for w in qw[:3]}
    for i, w in enumerate(tw):
        if w not in first:
            continue
        j, hit = i, 0
        for q in qw:
            k = j
            while k < min(len(tw), j + 4) and tw[k] != q:
                k += 1
            if k < len(tw) and tw[k] == q:
                hit += 1
                j = k + 1
        if hit >= 0.9 * len(qw):
            return True
    return False


def main(path):
    global TEXT_DIR
    cand = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(path))), "text")
    if os.path.isdir(cand):
        TEXT_DIR = cand
    data = json.load(open(path, encoding="utf-8"))
    failed, checked = [], 0
    for sec in SECTIONS:
        for i, item in enumerate(data.get(sec) or []):
            doc_id, quote = item.get("doc_id"), item.get("quote")
            if not quote:
                if sec in ("verifications", "gaps_closed", "instruments"):
                    failed.append({"section": sec, "index": i, "doc_id": doc_id, "quote": quote, "why": "no quote"})
                continue
            checked += 1
            text = doc_text(doc_id) if doc_id else None
            if text is None:
                failed.append({"section": sec, "index": i, "doc_id": doc_id, "quote": quote[:120],
                               "why": "doc_id not found in text/"})
            elif not found(quote, text):
                failed.append({"section": sec, "index": i, "doc_id": doc_id, "quote": quote[:120],
                               "why": "quote not found in document"})
    out = {"checked": checked, "failed": failed}
    json.dump(out, open(path + ".quotecheck.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"checked {checked} quotes, {len(failed)} failed")
    for f in failed[:60]:
        print(f"  {f['section']}[{f['index']}] {f['doc_id']}: {f['why']} :: {f['quote']}")


if __name__ == "__main__":
    main(sys.argv[1])
