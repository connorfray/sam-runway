"""Inventory a shared collection (collection.json "root") and find what is new versus the compare_roots folders.

A synced share can be mostly cloud-only placeholders, so nothing is opened or downloaded here: duplicates are
found by metadata only, as (normalized file name, exact size) matches against the compare_roots folders (the
folders the dashboard already reads) and within the collection itself. A same-name, same-size file is treated as
the same document (a strong signal for contract PDFs and Office files).

Usage: python inventory.py --work <work folder>

Writes inventory.json into the work folder:
  files: rel, folder, sub, name, ext, size, key (name|size), dup_of (paths in the compare folders),
         dup_in_collection (other paths in the collection with the same key), new (not in the compare folders),
         canonical (True for the first copy of each key in the collection)
  folders: counts per top-level folder and the matching folder under "vendor_root" (by name)
"""
import json
import os
import re
import sys
import time
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import WORK as HERE, COMPARE_ROOTS, VENDOR_ROOT, SKIP_DIRS, INVENTORY_FILE, require_root  # noqa: E402

SRC = require_root()


def norm(name):
    """File name key: lower case, copy suffixes like ' (1)' and ' - Copy' removed, whitespace collapsed."""
    base, ext = os.path.splitext(name.lower())
    base = re.sub(r"\s*\(\d+\)$", "", base)
    base = re.sub(r"\s*-\s*copy$", "", base)
    base = re.sub(r"\s+", " ", base).strip()
    return base + ext


def walk(root, skip=()):
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in skip]
        for fn in fns:
            if fn.startswith("~$") or fn.lower().endswith((".db", ".lnk", ".tmp")) or fn.lower() in ("desktop.ini", "thumbs.db"):
                continue
            yield os.path.join(dp, fn)


t0 = time.time()
mine = defaultdict(list)
mine_by_size = defaultdict(list)
for root in COMPARE_ROOTS:
    if not os.path.isdir(root):
        print("compare root not found, skipped:", root)
        continue
    for p in walk(root, SKIP_DIRS):
        try:
            size = os.path.getsize(p)  # metadata only, no download
        except OSError:
            continue
        mine[(norm(os.path.basename(p)), size)].append(p)
        mine_by_size[size].append(p)

files = []
keys = defaultdict(list)
for p in walk(SRC, SKIP_DIRS):
    try:
        size = os.path.getsize(p)
    except OSError as exc:
        files.append({"rel": os.path.relpath(p, SRC).replace(os.sep, "/"), "error": str(exc)})
        continue
    rel = os.path.relpath(p, SRC).replace(os.sep, "/")
    parts = rel.split("/")
    key = (norm(os.path.basename(p)), size)
    rec = {
        "rel": rel,
        "folder": parts[0] if len(parts) > 1 else "(root)",
        "sub": parts[1] if len(parts) > 2 else "",
        "name": os.path.basename(p),
        "ext": os.path.splitext(p)[1].lower().lstrip("."),
        "size": size,
        "key": f"{key[0]}|{key[1]}",
        "dup_of": mine.get(key, []),
        # same size but a different name in the compare folders: possibly a renamed copy
        "same_size_elsewhere": len(mine_by_size.get(size, [])) if size > 20000 else 0,
    }
    files.append(rec)
    keys[rec["key"]].append(rel)

for rec in files:
    if "key" not in rec:
        continue
    others = keys[rec["key"]]
    rec["dup_in_collection"] = [r for r in others if r != rec["rel"]]
    rec["canonical"] = others[0] == rec["rel"]
    rec["new"] = not rec["dup_of"]

# "vendor_root" (optional): the folder that holds one sub-folder per vendor, used to pair folders by name
vroot = VENDOR_ROOT if VENDOR_ROOT and os.path.isdir(VENDOR_ROOT) else None
vendor_folders = {d.lower(): d for d in os.listdir(vroot) if os.path.isdir(os.path.join(vroot, d))} if vroot else {}
agg = defaultdict(lambda: {"files": 0, "new": 0, "new_unique": 0, "dup_known": 0, "bytes": 0, "new_bytes": 0,
                           "exts": defaultdict(int)})
for rec in files:
    if "key" not in rec:
        continue
    f = agg[rec["folder"]]
    f["files"] += 1
    f["bytes"] += rec["size"]
    f["exts"][rec["ext"]] += 1
    if rec["new"]:
        f["new"] += 1
        f["new_bytes"] += rec["size"]
        if rec["canonical"]:
            f["new_unique"] += 1
    else:
        f["dup_known"] += 1
folders = [{"folder": k, **{kk: (dict(vv) if kk == "exts" else vv) for kk, vv in v.items()},
            "vendors_match": vendor_folders.get(k.lower())} for k, v in sorted(agg.items())]

new_unique = [r for r in files if r.get("new") and r.get("canonical")]
json.dump({"generated": time.strftime("%Y-%m-%d %H:%M"), "root": SRC, "method": "name+size (no download)",
           "files": files, "folders": folders, "new_unique_count": len(new_unique),
           "new_unique_bytes": sum(r["size"] for r in new_unique)},
          open(os.path.join(HERE, INVENTORY_FILE), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print("files", len(files), "| already in the compare folders", sum(1 for r in files if not r.get("new")),
      "| new", sum(1 for r in files if r.get("new")), "| new unique", len(new_unique),
      f"({round(sum(r['size'] for r in new_unique) / 1e6)} MB)", "|", round(time.time() - t0, 1), "s")
