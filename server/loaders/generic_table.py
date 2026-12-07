"""Any spreadsheet or CSV as a dataset (no code needed): one sheet or file becomes records.

Source config example:
    {"id": "dept_software", "type": "generic_table", "label": "Department software list",
     "path": "demo/department", "glob": "*.xlsx", "pick": "newest",
     "options": {"sheet": "Sheet1", "header_row": "auto", "as_of": "auto",
                 "date_fields": ["START DATE", "END DATE"], "number_fields": ["ANNUAL SPEND"],
                 "rename": {"TITLE": "title"}, "drop_if_blank": "title"}}

Input
    One .xlsx / .xlsm / .xltx worksheet, or one .csv / .tsv / .txt file (delimiter sniffed among comma, semicolon,
    tab and pipe; the first line is the header). "path" is a file, or a folder combined with "glob" (the newest
    match wins; "pick" may be "newest", "oldest" or an exact file name). In a workbook, the first row that looks
    like a header (three or more short text cells) gives the field names exactly as typed; every later non-blank
    row is one record. Each record also carries _row (the row number in the file) and _source_file.

Options (all optional)
    sheet             worksheet name (default: the first sheet); ignored for CSV
    header_row        1-based row number of the header, or "auto" (default); ignored for CSV
    as_of             "auto" (date in the file name, else modified time; default), "filename", "mtime", or
                      "cell:B2" (a date held in that cell; workbooks only)
    date_fields       header names whose values become ISO dates
    number_fields     header names whose values become numbers
    rename            {"Header in file": "field_name"}, applied before date_fields and number_fields
    drop_if_blank     field name; rows where it is blank are dropped
    normalize_dashes  (default true) em dashes in string values become ', ' and a cell holding only an em dash
                      becomes blank; set false to keep the text verbatim
"""
from __future__ import annotations

import os

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "generic_table"


def load(source: dict, ctx) -> LoadResult:
    opts = source.get("options") or {}
    path, how = C.resolve_path(source)
    if not path:
        raise FileNotFoundError(how)
    warnings: list[str] = []
    ext = os.path.splitext(path)[1].lower()
    cell_value = None
    if ext in (".csv", ".tsv", ".txt"):
        records = C.read_csv_records(path)
        info = {}
    elif ext in (".xlsx", ".xlsm", ".xltx"):
        records, info = C.read_sheet_records(path, opts.get("sheet"), opts.get("header_row"))
        as_of_mode = str(opts.get("as_of") or "auto")
        if as_of_mode.startswith("cell:"):
            # read the cell from the raw rows we already have
            ref = as_of_mode.split(":", 1)[1].strip().upper()
            try:
                from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
                col, row = coordinate_from_string(ref)
                r, c = row - 1, column_index_from_string(col) - 1
                cell_value = info["rows"][r][c]
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"as_of cell {ref} unreadable: {exc}")
        info.pop("rows", None)
    else:
        raise ValueError(f"unsupported file type {ext}; use .xlsx or .csv")

    C.rename(records, opts.get("rename"))
    C.coerce(records, opts.get("date_fields") or (), opts.get("number_fields") or ())
    drop_if_blank = opts.get("drop_if_blank")
    if drop_if_blank:
        before = len(records)
        records = [r for r in records if r.get(drop_if_blank) not in (None, "")]
        if before != len(records):
            warnings.append(f"dropped {before - len(records)} rows with blank {drop_if_blank!r}")
    for i, rec in enumerate(records):
        rec["_source_file"] = os.path.basename(path)
    C.normalize_dashes(records, opts)
    as_of, basis = C.as_of_for(path, opts.get("as_of"), cell_value)
    extra = {k: v for k, v in info.items() if k != "rows"}
    if C.wants_dash_normalization(opts):
        extra = C.normalize_dash_value(extra)  # sheet names shown on Settings
    meta = {"as_of": as_of, "as_of_basis": basis, "paths": [path], "warnings": warnings, "extra": extra}
    return LoadResult({"": records}, meta)
