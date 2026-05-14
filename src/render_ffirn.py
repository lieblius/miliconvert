#!/usr/bin/env python3
"""Render Word-exported MIP FFIRN (Field Identifier Reference Number) pages.

Structure:
  - Big centered identifier number (e.g. "1161")
  - Top label/value MsoTableGrid with: Field identifier (Name), Definition,
    Sponsor, Remarks, Related Documents, Status, Field Version
  - 1..N bordered MsoNormalTable blocks, each representing a FUDN (Field Use
    Designator Number) variant: columns FUDN / Name / Size / Type / Explanation
    / Version / Status / Modified
"""

from __future__ import annotations

import html
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from render_set import (  # noqa: E402
    all_tables,
    cell_text,
    clean,
    collect_br_separated_lines,
    get_class,
    parse,
    row_cells,
    table_rows,
)


@dataclass
class Fudn:
    fudn: str = ""
    name: str = ""
    size: str = ""
    type: str = ""
    explanation: str = ""
    version: str = ""
    status: str = ""
    modified: str = ""


@dataclass
class FudnDetail:
    """One per-FUDN sub-section that follows the summary table. Each is
    introduced by a 'Table <field>/<n> - <NAME> (<size>)' paragraph header
    in the source."""
    title: str = ""              # e.g. "Table 1285/1 - MISSION TYPE DESIGNATOR (2-7)"
    fudn_num: str = ""           # e.g. "1" — used as #fudn-1 anchor
    description: str = ""        # optional descriptive paragraph
    tables: list[list[list[str]]] = field(default_factory=list)  # [table[row[cell]]]
    related_documents: list[str] = field(default_factory=list)
    sponsor: str = ""
    remarks: str = ""


@dataclass
class Ffirn:
    identifier: str = ""
    name: str = ""
    definition: str = ""
    sponsor: str = ""
    remarks: str = ""
    related_documents: list[str] = field(default_factory=list)
    status: str = ""
    version: str = ""
    # Extra metadata that appears on composite FFIRNs.
    field_format_length: str = ""
    modified_date: str = ""
    fudns: list[Fudn] = field(default_factory=list)
    details: list[FudnDetail] = field(default_factory=list)
    structure: list[list[str]] = field(default_factory=list)
    set_applicability: list[dict] = field(default_factory=list)


def _label_match(label: str, *needles: str) -> bool:
    label = label.lower().rstrip(":").strip()
    return any(n in label for n in needles)


def split_id_name(value: str) -> tuple[str, str]:
    m = re.match(r"^([A-Z0-9._/-]+)\s*\((.+)\)\s*$", value)
    if m:
        return m.group(1), m.group(2).strip()
    return value, ""


def parse_ffirn_header(table, ff: Ffirn) -> None:
    for tr in table_rows(table):
        cells = row_cells(tr)
        if len(cells) < 2:
            continue
        label = cell_text(cells[0])
        value_cell = cells[1]
        value = cell_text(value_cell)
        if not label:
            continue
        if _label_match(label, "field identifier"):
            ff.identifier, ff.name = split_id_name(value)
        elif _label_match(label, "definition"):
            ff.definition = value
        elif _label_match(label, "sponsor"):
            ff.sponsor = value
        elif _label_match(label, "remarks"):
            ff.remarks = value
        elif _label_match(label, "related documents"):
            ff.related_documents = collect_br_separated_lines(value_cell)
        elif _label_match(label, "status"):
            ff.status = value
        elif _label_match(label, "field version") or _label_match(label, "version"):
            if not ff.version:
                ff.version = value
        elif _label_match(label, "field format length"):
            ff.field_format_length = value
        elif _label_match(label, "modified date"):
            ff.modified_date = value


def looks_like_fudn_table(table) -> bool:
    rows = table_rows(table)
    if not rows:
        return False
    header = " ".join(cell_text(c).lower() for c in row_cells(rows[0]))
    return "fudn" in header and "name" in header and ("size" in header or "type" in header)


def parse_fudn_table(table, ff: Ffirn) -> None:
    rows = table_rows(table)
    if len(rows) < 2:
        return
    header = [cell_text(c).lower() for c in row_cells(rows[0])]

    def col(*names: str) -> int:
        for i, h in enumerate(header):
            for n in names:
                if n in h:
                    return i
        return -1

    c_fudn = col("fudn")
    c_name = col("name")
    c_size = col("size")
    c_type = col("type")
    c_expl = col("explanation", "explan")
    c_ver = col("version")
    c_status = col("status")
    c_mod = col("modified")

    for tr in rows[1:]:
        cells = [cell_text(c) for c in row_cells(tr)]
        if not any(cells):
            continue

        def at(i: int) -> str:
            return cells[i].strip() if 0 <= i < len(cells) else ""

        fudn = Fudn(
            fudn=at(c_fudn),
            name=at(c_name),
            size=at(c_size),
            type=at(c_type),
            explanation=at(c_expl),
            version=at(c_ver),
            status=at(c_status),
            modified=at(c_mod),
        )
        # Skip rows that have nothing useful (continuation/spacer artifacts).
        if not fudn.fudn and not fudn.name:
            continue
        ff.fudns.append(fudn)


# --- per-FUDN detail block walker --------------------------------------------

_TABLE_HEADER_RX = re.compile(
    r"^\s*Table\s+([\d./]+)\s*-\s*(.+?)\s*$",
    re.IGNORECASE | re.DOTALL,
)


def _table_to_rows(t) -> list[list[dict]]:
    """Extract a table as a 2D grid of cell records. Each cell carries:
        text:    string content
        colspan: int (default 1)
        rowspan: int (default 1)
    Preserving colspan/rowspan is essential — the FFIRN data tables make
    heavy use of merged cells (e.g. 'Range - Integer' spanning min/max
    columns, or 'None' Explanation cells with rowspan over multiple body
    rows). Dropping span info misaligns the rendered grid."""
    out: list[list[dict]] = []
    for tr in table_rows(t):
        row: list[dict] = []
        any_content = False
        for c in row_cells(tr):
            text = cell_text(c)
            if text.strip():
                any_content = True
            try:
                cs = int(c.attrs.get("colspan", "1"))
            except (TypeError, ValueError):
                cs = 1
            try:
                rs = int(c.attrs.get("rowspan", "1"))
            except (TypeError, ValueError):
                rs = 1
            row.append({"text": text, "colspan": cs, "rowspan": rs})
        if any_content or row:
            out.append(row)
    # Trim trailing fully-empty rows.
    while out and not any(c["text"].strip() for c in out[-1]):
        out.pop()
    return out


def _first_cell_text(t) -> str:
    """Text of the very first non-empty cell in the table (often the title
    of a per-FUDN detail block when it lives in a colspan'd thead row)."""
    for tr in table_rows(t):
        for c in row_cells(tr):
            txt = cell_text(c)
            if txt:
                return txt
    return ""


def _is_summary_fudn_table(t) -> bool:
    rows = table_rows(t)
    if not rows:
        return False
    header = " ".join(cell_text(c).lower() for c in row_cells(rows[0]))
    return "fudn" in header and "name" in header and (
        "size" in header or "type" in header
    )


def parse_fudn_details(root, ff: Ffirn) -> None:
    """Each per-FUDN block in the source is a pair of consecutive tables:
       1. A 'header' table whose first cell contains 'Table N/M - <NAME>'
          and whose rows carry Related Documents / Sponsor / Remarks /
          Unit of Measure label-value pairs.
       2. An 'allowable values' table that follows it (the actual
          data — codes, explanations, etc.).
    Some FUDNs have only the header table; some have multiple data tables
    until the next 'Table N/M' header. We walk all top-level tables in
    document order, identify the header tables by content, and group
    subsequent tables into the same detail block."""
    current: FudnDetail | None = None

    def flush() -> None:
        nonlocal current
        if current is not None:
            ff.details.append(current)
            current = None

    for t in all_tables(root):
        # Skip the summary FUDN table — it's handled by parse_fudn_table.
        if _is_summary_fudn_table(t):
            flush()
            continue

        title_text = _first_cell_text(t)
        m = _TABLE_HEADER_RX.match(title_text)
        if m:
            flush()
            ref = m.group(1)  # e.g. "1285/31"
            fudn_num = ref.split("/")[-1] if "/" in ref else ""
            current = FudnDetail(title=title_text, fudn_num=fudn_num)
            _absorb_header_table(t, current)
            continue

        if current is not None:
            # Treat this as an additional content table for the current FUDN.
            rows = _table_to_rows(t)
            if rows:
                current.tables.append(rows)

    flush()


def _absorb_header_table(t, detail: FudnDetail) -> None:
    """Walk the rows of a per-FUDN header table to extract label/value
    pairs (Related Documents, Sponsor, Remarks, Unit of Measure)."""
    rows = table_rows(t)
    pending: str | None = None
    for tr in rows:
        cells = row_cells(tr)
        if not cells:
            continue
        # Row pattern: [indent, label, value]. Some rows have just a single
        # title cell (colspan=3) we already captured.
        non_empty = [cell_text(c).strip() for c in cells if cell_text(c).strip()]
        if not non_empty:
            continue
        # Try to find a labeled pair: cells where one looks like 'X:' and the
        # next is the value.
        for i, c in enumerate(cells):
            txt = cell_text(c).strip()
            low = txt.lower().rstrip(":").strip()
            if low in ("related documents", "sponsor", "remarks", "unit of measure"):
                # Value is the next non-empty cell after this one in the row.
                val = ""
                for j in range(i + 1, len(cells)):
                    vt = cell_text(cells[j]).strip()
                    if vt and vt.lower() != "none":
                        val = vt
                        break
                if not val:
                    continue
                if low == "related documents":
                    detail.related_documents.append(val)
                elif low == "sponsor":
                    detail.sponsor = val
                elif low == "remarks":
                    detail.remarks = val
                # 'unit of measure' is intentionally ignored for now.
                break


def _looks_like_structure_table(t) -> bool:
    """Composite FFIRNs have a 'Structure' table: a wide table whose first
    cell contains the literal word 'Structure'."""
    rows = table_rows(t)
    if not rows:
        return False
    cells = row_cells(rows[0])
    if not cells:
        return False
    return cell_text(cells[0]).strip().lower() == "structure"


def _looks_like_set_applicability_table(t) -> bool:
    rows = table_rows(t)
    if not rows:
        return False
    header = [cell_text(c).lower() for c in row_cells(rows[0])]
    return "fudn" in " ".join(header) and "set identifier" in " ".join(header)


def parse_structure_table(t, ff: Ffirn) -> None:
    ff.structure = _table_to_rows(t)


def parse_set_applicability(t, ff: Ffirn) -> None:
    rows = table_rows(t)
    if len(rows) < 2:
        return
    header = [cell_text(c).lower() for c in row_cells(rows[0])]

    def col(*names: str) -> int:
        for i, h in enumerate(header):
            for n in names:
                if n in h:
                    return i
        return -1

    c_fudn = col("fudn")
    c_set = col("set identifier", "set id")
    c_ver = col("version")
    c_status = col("status")

    for tr in rows[1:]:
        cells = [cell_text(c) for c in row_cells(tr)]
        if not any(cells):
            continue

        def at(i: int) -> str:
            return cells[i].strip() if 0 <= i < len(cells) else ""

        rec = {
            "fudn": at(c_fudn),
            "set": at(c_set),
            "version": at(c_ver),
            "status": at(c_status),
        }
        if any(rec.values()):
            ff.set_applicability.append(rec)


def parse_ffirn(raw: bytes) -> Ffirn:
    ff = Ffirn()
    root = parse(raw)
    tables = all_tables(root)

    for t in tables:
        if "MsoTableGrid" not in get_class(t):
            continue
        text = clean(t.text()).lower()
        if "field identifier" in text or "definition" in text:
            parse_ffirn_header(t, ff)

    for t in tables:
        if looks_like_fudn_table(t):
            parse_fudn_table(t, ff)
        elif _looks_like_structure_table(t):
            parse_structure_table(t, ff)
        elif _looks_like_set_applicability_table(t):
            parse_set_applicability(t, ff)

    parse_fudn_details(root, ff)
    return ff


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="stylesheet" href="{stylesheet_href}">
</head>
<body>
<main class="page">
  <nav class="crumb">
    <a href="{index_href}">miliconvert · index</a>
    <span class="path">{crumb_path}</span>
  </nav>

  <header>
    <div class="mast">
      <span class="kind">FFIRN</span>
      <h1>{identifier}</h1>
      <div class="badges">{version_badge}{status_badge}</div>
    </div>
    <p class="subtitle">{subtitle}</p>
  </header>

  {definition_section}

  {structure_section}

  <section id="fudns">
    <h2>Field Use Designators ({fudn_count})</h2>
    <table class="fudn-table">
      <thead><tr><th>FUDN</th><th>Name</th><th>Size</th><th>Type</th><th>Explanation</th><th>Version</th><th>Status</th><th>Modified</th></tr></thead>
      <tbody>
{fudn_rows}
      </tbody>
    </table>
  </section>

  {detail_section}

  {set_applicability_section}

  <section id="details">
    <h2>Details</h2>
    <dl class="meta">
      <dt>Related documents</dt><dd>{related_documents}</dd>
      <dt>Sponsor</dt><dd>{sponsor}</dd>
      <dt>Remarks</dt><dd>{remarks}</dd>
      <dt>Status</dt><dd>{status}</dd>
      <dt>Version</dt><dd>{version}</dd>
      {extra_meta_rows}
    </dl>
  </section>

  <footer class="colophon">
    {original_link}
  </footer>
</main>
</body>
</html>
"""


def render_ffirn(
    ff: Ffirn,
    src_path: Path,
    *,
    stylesheet_href: str = "../styles.css",
    index_href: str = "../index.html",
    original_href: str | None = None,
) -> str:
    title = ff.identifier + (f" · {ff.name.title()}" if ff.name else "")
    crumb_path = "/".join(src_path.parts[-3:])

    definition_section = (
        f'<section id="definition"><h2>Definition</h2><p class="prose">{html.escape(ff.definition)}</p></section>'
        if ff.definition
        else ""
    )

    def _render_data_table(rows: list[list[dict]]) -> str:
        """Render a 2D cell-grid (as produced by _table_to_rows) into a
        table that preserves colspan/rowspan attributes."""
        if not rows:
            return ""

        def _span_attrs(c: dict) -> str:
            parts: list[str] = []
            cs = c.get("colspan") or 1
            rs = c.get("rowspan") or 1
            if cs and cs > 1: parts.append(f' colspan="{cs}"')
            if rs and rs > 1: parts.append(f' rowspan="{rs}"')
            return "".join(parts)

        head = rows[0]
        body = rows[1:]
        head_html = "".join(
            f"<th{_span_attrs(c)}>{html.escape(c['text'])}</th>"
            for c in head
        )
        body_html_rows: list[str] = []
        for r in body:
            if not any(c["text"].strip() for c in r):
                continue
            body_html_rows.append(
                "<tr>" + "".join(
                    f"<td{_span_attrs(c)}>{html.escape(c['text'])}</td>"
                    for c in r
                ) + "</tr>"
            )
        return (
            '<table class="fudn-data-table">'
            f'<thead><tr>{head_html}</tr></thead>'
            f'<tbody>{"".join(body_html_rows)}</tbody>'
            '</table>'
        )

    # Structure (composite FFIRN only).
    if ff.structure:
        structure_section = (
            '<section id="structure"><h2>Structure</h2>'
            '<p class="section-lede">Position-by-position composition of this composite field.</p>'
            f'{_render_data_table(ff.structure)}'
            '</section>'
        )
    else:
        structure_section = ""

    # Set applicability (composite FFIRN only).
    if ff.set_applicability:
        rows_html2 = []
        for rec in ff.set_applicability:
            rows_html2.append(
                "<tr>"
                f'<td class="code">{html.escape(rec.get("fudn",""))}</td>'
                f'<td>{html.escape(rec.get("set",""))}</td>'
                f'<td class="code">{html.escape(rec.get("version",""))}</td>'
                f'<td>{html.escape(rec.get("status",""))}</td>'
                "</tr>"
            )
        set_applicability_section = (
            '<section id="set-applicability"><h2>Set applicability</h2>'
            f'<p class="section-lede">{len(ff.set_applicability):,} sets reference this field.</p>'
            '<table class="fudn-data-table"><thead><tr>'
            '<th>FUDN</th><th>Set</th><th>Version</th><th>Status</th>'
            f'</tr></thead><tbody>{"".join(rows_html2)}</tbody></table></section>'
        )
    else:
        set_applicability_section = ""

    # Per-FUDN detail blocks (allowable-entries tables + per-FUDN metadata).
    detail_blocks: list[str] = []
    for d in ff.details:
        tables_html_parts = [_render_data_table(tbl) for tbl in d.tables if tbl]
        meta_parts: list[str] = []
        if d.related_documents:
            items = "".join(f"<li>{html.escape(x)}</li>" for x in d.related_documents)
            meta_parts.append(f"<dt>Related documents</dt><dd><ul>{items}</ul></dd>")
        if d.sponsor:
            meta_parts.append(f"<dt>Sponsor</dt><dd>{html.escape(d.sponsor)}</dd>")
        if d.remarks:
            meta_parts.append(f"<dt>Remarks</dt><dd>{html.escape(d.remarks)}</dd>")
        meta_html = (
            f'<dl class="meta fudn-meta">{"".join(meta_parts)}</dl>'
            if meta_parts else ""
        )
        desc_html = (
            f'<p class="fudn-desc">{html.escape(d.description)}</p>'
            if d.description else ""
        )
        anchor_id = f"fudn-{d.fudn_num}" if d.fudn_num else ""
        id_attr = f' id="{html.escape(anchor_id, quote=True)}"' if anchor_id else ""
        detail_blocks.append(
            f'<details class="fudn-detail" open{id_attr}>'
            f'<summary><span class="fudn-title">{html.escape(d.title)}</span></summary>'
            f'<div class="fudn-detail-body">{desc_html}{"".join(tables_html_parts)}{meta_html}</div>'
            '</details>'
        )
    detail_section = (
        f'<section id="fudn-details"><h2>Designator detail</h2>{"".join(detail_blocks)}</section>'
        if detail_blocks else ""
    )

    # Set of FUDN numbers that have a matching detail block — only those
    # get jump links in the summary table.
    detail_fudn_nums = {d.fudn_num for d in ff.details if d.fudn_num}

    def _fudn_link(num: str, label: str) -> str:
        if num and num in detail_fudn_nums:
            return (
                f'<a href="#fudn-{html.escape(num, quote=True)}">'
                f'{html.escape(label)}</a>'
            )
        return html.escape(label)

    rows_html: list[str] = []
    for f in ff.fudns:
        rows_html.append(
            "<tr>"
            f'<td class="code">{_fudn_link(f.fudn, f.fudn)}</td>'
            f'<td>{_fudn_link(f.fudn, f.name)}</td>'
            f'<td class="code">{html.escape(f.size)}</td>'
            f'<td>{html.escape(f.type)}</td>'
            f'<td>{html.escape(f.explanation)}</td>'
            f'<td class="code">{html.escape(f.version)}</td>'
            f'<td>{html.escape(f.status)}</td>'
            f'<td class="code">{html.escape(f.modified)}</td>'
            "</tr>"
        )

    related = (
        "<ul>" + "".join(f"<li>{html.escape(d)}</li>" for d in ff.related_documents) + "</ul>"
        if ff.related_documents and ff.related_documents != ["NONE"]
        else '<span class="muted">None</span>'
    )

    version_badge = f'<span class="badge">v{html.escape(ff.version)}</span>' if ff.version else ""
    status_badge = f'<span class="badge ok">{html.escape(ff.status)}</span>' if ff.status else ""

    original_link = (
        f'<a class="orig" href="{html.escape(original_href, quote=True)}">View original</a>'
        if original_href
        else ""
    )

    extra_meta_rows_parts: list[str] = []
    if ff.field_format_length:
        extra_meta_rows_parts.append(
            f"<dt>Field format length</dt><dd>{html.escape(ff.field_format_length)}</dd>"
        )
    if ff.modified_date:
        extra_meta_rows_parts.append(
            f"<dt>Modified</dt><dd>{html.escape(ff.modified_date)}</dd>"
        )
    extra_meta_rows = "".join(extra_meta_rows_parts)

    return TEMPLATE.format(
        title=html.escape(title),
        stylesheet_href=html.escape(stylesheet_href, quote=True),
        index_href=html.escape(index_href, quote=True),
        crumb_path=html.escape(crumb_path),
        identifier=html.escape(ff.identifier),
        subtitle=html.escape(ff.name),
        version_badge=version_badge,
        status_badge=status_badge,
        definition_section=definition_section,
        fudn_count=str(len(ff.fudns)),
        fudn_rows="\n".join(rows_html),
        detail_section=detail_section,
        structure_section=structure_section,
        set_applicability_section=set_applicability_section,
        extra_meta_rows=extra_meta_rows,
        related_documents=related,
        sponsor=html.escape(ff.sponsor or "None"),
        remarks=html.escape(ff.remarks or "None"),
        status=html.escape(ff.status or "—"),
        version=html.escape(ff.version or "—"),
        original_link=original_link,
    )


def main():
    if len(sys.argv) != 2:
        print("usage: render_ffirn.py <input.html>", file=sys.stderr)
        sys.exit(2)
    src = Path(sys.argv[1])
    ff = parse_ffirn(src.read_bytes())
    sys.stdout.write(render_ffirn(ff, src))


if __name__ == "__main__":
    main()
