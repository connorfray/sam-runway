"""Low-level helpers for the demo generator: dates, fiscal years, tiny placeholder documents, file times.

Standard library plus openpyxl only. Nothing here knows about the demo company.
"""
from __future__ import annotations

import calendar
import datetime as dt
import io
import os
import re
import zipfile

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- dates
def add_months(d: dt.date, months: int) -> dt.date:
    """Calendar month addition with the day clamped to the month's length."""
    total = d.month - 1 + months
    year, month = d.year + total // 12, total % 12 + 1
    return dt.date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def fy_of(d: dt.date, start_month: int) -> int:
    """Fiscal year number, named for the calendar year it ends in."""
    return d.year + 1 if (start_month > 1 and d.month >= start_month) else d.year


def fy_label(fy: int) -> str:
    return f"FY{fy % 100:02d}"


def fy_bounds(fy: int, start_month: int) -> tuple[dt.date, dt.date]:
    """First and last day of a fiscal year."""
    first = dt.date(fy - 1 if start_month > 1 else fy, start_month, 1)
    return first, add_months(first, 12) - dt.timedelta(days=1)


def fy_split(start: dt.date, end: dt.date, cost: float, start_month: int) -> dict[int, float]:
    """A term's cost spread over the fiscal years it covers, by days (both dates count)."""
    if not cost or end < start:
        return {}
    days = (end - start).days + 1
    out: dict[int, float] = {}
    d, counted, shared = start, 0, 0.0
    while d <= end:
        fy = fy_of(d, start_month)
        last = min(end, fy_bounds(fy, start_month)[1])
        counted += (last - d).days + 1
        upto = round(cost * counted / days, 2)
        out[fy] = round(upto - shared, 2)
        shared = upto
        d = last + dt.timedelta(days=1)
    return out


def mdy(d: dt.date) -> str:
    """12/5/26"""
    return f"{d.month}/{d.day}/{d.year % 100:02d}"


def long_date(d: dt.date) -> str:
    """Dec 5, 2026"""
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def day_mon_year(d: dt.date) -> str:
    """05Dec2026 (the form used in executed file names)"""
    return f"{d.day:02d}{MONTHS[d.month - 1]}{d.year}"


def money(v: float) -> str:
    """$12,345.00"""
    return "${:,.2f}".format(v)


def money0(v: float) -> str:
    """$12,345"""
    return "${:,.0f}".format(v)


def at(d: dt.date, hour: int = 12, minute: int = 0) -> dt.datetime:
    return dt.datetime(d.year, d.month, d.day, hour, minute)


# ---------------------------------------------------------------- files
def ensure_parent(path: str) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)


def set_mtime(path: str, when: dt.datetime) -> None:
    ts = when.timestamp()
    os.utime(path, (ts, ts))


def write_text(path: str, text: str, when: dt.datetime | None = None) -> None:
    ensure_parent(path)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    if when is not None:
        set_mtime(path, when)


def write_bytes(path: str, data: bytes, when: dt.datetime | None = None) -> None:
    ensure_parent(path)
    with open(path, "wb") as fh:
        fh.write(data)
    if when is not None:
        set_mtime(path, when)


def _ascii(text: str) -> str:
    return text.encode("ascii", "replace").decode("ascii")


def pdf_bytes(lines: list[str]) -> bytes:
    """A minimal valid one-page PDF showing the given lines (plain ASCII text, Helvetica)."""
    def esc(s: str) -> str:
        return _ascii(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    body = ["BT", "/F1 11 Tf", "72 720 Td", "15 TL"]
    for ln in lines:
        body.append(f"({esc(ln)}) Tj T*")
    body.append("ET")
    stream = "\n".join(body).encode("ascii")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(str(i).encode("ascii") + b" 0 obj\n" + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 " + str(len(objs) + 1).encode("ascii") + b"\n0000000000 65535 f \n")
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(b"trailer\n<< /Size " + str(len(objs) + 1).encode("ascii") + b" /Root 1 0 R >>\nstartxref\n"
              + str(xref).encode("ascii") + b"\n%%EOF\n")
    return out.getvalue()


_DOCX_TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
               '<Default Extension="xml" ContentType="application/xml"/>'
               '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.'
               'wordprocessingml.document.main+xml"/></Types>')
_DOCX_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
              'officeDocument" Target="word/document.xml"/></Relationships>')


def _xml(s: str) -> str:
    return _ascii(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def docx_bytes(lines: list[str], when: dt.datetime | None = None) -> bytes:
    """A minimal valid .docx (one paragraph per line)."""
    paras = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{_xml(ln)}</w:t></w:r></w:p>" for ln in lines)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + paras + "</w:body></w:document>")
    stamp = (when or dt.datetime(2020, 1, 1)).timetuple()[:6]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in (("[Content_Types].xml", _DOCX_TYPES), ("_rels/.rels", _DOCX_RELS), ("word/document.xml", doc)):
            zf.writestr(zipfile.ZipInfo(name, date_time=stamp), data, compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()


def placeholder(path: str, lines: list[str], when: dt.datetime) -> None:
    """Write a small placeholder document whose format follows the file extension (.pdf, .docx, else plain text).

    Saved email is written as plain text too, never as .eml: Windows adds a property stream to an .eml file when it
    indexes it, which changes the file's modified time and so the demo's "newest file" dates."""
    ext = os.path.splitext(path)[1].lower()
    head = ["Placeholder document for the SAM Runway demo (invented content)."]
    if ext == ".pdf":
        write_bytes(path, pdf_bytes(head + lines), when)
    elif ext == ".docx":
        write_bytes(path, docx_bytes(head + lines, when), when)
    else:
        write_text(path, "\n".join(head + [""] + lines) + "\n", when)


_CORE_DATE_RX = re.compile(r"(<dcterms:(created|modified)[^>]*>)[^<]*(</dcterms:\2>)")


def save_workbook(wb, path: str, when: dt.datetime) -> None:
    """Save an openpyxl workbook, then set its "last saved" property and file time to `when` (local time).

    openpyxl always writes the present moment as the last-saved time. The renewals loader reads that property to
    date a tracker, so a demo workbook made for another day (an archived version, a test with a fixed day) carries
    the day it stands for. Entry times inside the archive are fixed too.
    """
    ensure_parent(path)
    buf = io.BytesIO()
    wb.save(buf)
    utc = when.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = when.timetuple()[:6]
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(buf.getvalue())) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "docProps/core.xml":
                data = _CORE_DATE_RX.sub(lambda m: m.group(1) + utc + m.group(3), data.decode("utf-8")).encode("utf-8")
            dst.writestr(zipfile.ZipInfo(info.filename, date_time=stamp), data, compress_type=zipfile.ZIP_DEFLATED)
    write_bytes(path, out.getvalue(), when)
