"""Every sheet of a workbook as its own dataset (<source id>.<sheet slug>), no code needed.

Source config example:
    {"id": "card", "type": "generic_workbook", "label": "Purchasing card expense matrix",
     "path": "demo/receipts/Card_Expense_Matrix.xlsx",
     "options": {"sheets": ["Charges", "Line Items"], "header_row": "auto", "as_of": "mtime",
                 "date_fields": ["Txn Date", "Service Start", "Service End", "Next Renewal (est.)"]}}

Input
    One .xlsx workbook ("path" is a file, or a folder with "glob" and "pick" as for generic_table). Every
    worksheet with at least one row becomes a dataset named by the lower-case slug of the sheet name
    ("Line Items" gives "<source id>.line_items"). On each sheet the first row that looks like a header (three or
    more short text cells) gives the field names exactly as typed; every later non-blank row is one record. Each
    record also carries _row, _sheet and _source_file.

Options (all optional)
    sheets            list of sheet names to load (default: all)
    header_row        1-based header row for every sheet, or "auto" (default)
    as_of             "auto" (date in the file name, else modified time; default), "filename" or "mtime"
    date_fields       header names whose values become ISO dates (on every sheet that has them)
    number_fields     header names whose values become numbers
    rename            {"Sheet name": {"Header in file": "field_name"}}
    normalize_dashes  (default true) em dashes in string values (including the _sheet name) become ', ' and a
                      cell holding only an em dash becomes blank; set false to keep the text verbatim
"""
from __future__ import annotations

import os
import re

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "generic_workbook"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "sheet"


def load(source: dict, ctx) -> LoadResult:
    opts = source.get("options") or {}
    path, how = C.resolve_path(source)
    if not path:
        raise FileNotFoundError(how)
    wanted = opts.get("sheets")
    wb = util.open_workbook(path)
    datasets: dict[str, list[dict]] = {}
    warnings: list[str] = []
    try:
        for ws in wb.worksheets:
            if wanted and ws.title not in wanted:
                continue
            rows = util.sheet_rows(ws)
            if not rows:
                continue
            hr = opts.get("header_row")
            hidx = C.detect_header_row(rows) if hr in (None, "auto") else max(0, int(hr) - 1)
            try:
                records = util.rows_to_records(rows, hidx)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"sheet {ws.title}: {exc}")
                continue
            for i, rec in enumerate(records):
                rec["_row"] = hidx + 2 + i
                rec["_sheet"] = ws.title
                rec["_source_file"] = os.path.basename(path)
            C.rename(records, (opts.get("rename") or {}).get(ws.title) if isinstance(opts.get("rename"), dict) and ws.title in (opts.get("rename") or {}) else None)
            C.coerce(records, opts.get("date_fields") or (), opts.get("number_fields") or ())
            C.normalize_dashes(records, opts)
            datasets[_slug(ws.title)] = records
    finally:
        wb.close()
    if not datasets:
        raise ValueError("no readable sheets" + (f" among {wanted}" if wanted else ""))
    as_of, basis = C.as_of_for(path, opts.get("as_of"))
    return LoadResult(datasets, {"as_of": as_of, "as_of_basis": basis, "paths": [path], "warnings": warnings})
