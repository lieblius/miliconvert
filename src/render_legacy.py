#!/usr/bin/env python3
"""Render the baseline.css-flavor legacy MIP HTML pages.

These are hand-built pages with uppercase tags and CLASS attributes. They
come in three sub-flavors:

  - Legacy SET: has 'SET FORMAT IDENTIFIER' header and a 'FF-SEQ / FIELD USE
    DESIGNATOR / FLD DESC / ALT / CLASSNAME / FFIRN/FUDN / STRUCTURE'
    field-list table.
  - Legacy FIELD: has 'INDEX REFERENCE NUMBER' header and 'FIELD FORMAT
    NAME', 'FIELD FORMAT LENGTH', 'DEFINITION', etc. as separate tables.
  - Legacy MESSAGE: has 'MTF IDENTIFIER' or 'MESSAGE TEXT FORMAT NAME' header.

A single best-effort renderer covers all three by extracting label/value
pairs from each <table> in document order and a structured 'fields' table
when the page has one.
"""

from __future__ import annotations

import html
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from render_set import (  # noqa: E402
    cell_text,
    clean,
    parse,
    row_cells,
    table_rows,
)


@dataclass
class LegacyDoc:
    kind: str = "Legacy"  # Set | Field | Message
    identifier: str = ""
    name: str = ""
    status: str = ""
    date: str = ""
    classname: str = ""
    meta: dict = field(default_factory=dict)  # arbitrary other label -> value
    field_columns: list[str] = field(default_factory=list)
    field_rows: list[list[str]] = field(default_factory=list)


def _classes(node) -> set[str]:
    return {c.strip().lower() for c in node.attrs.get("class", "").split() if c.strip()}


def find_all_tables(root):
    out = []
    for c in root.find_all("table"):
        out.append(c)
    return out


def is_nato_header_strip(table) -> bool:
    rows = table_rows(table)
    if not rows:
        return False
    text = clean(table.text()).upper()
    return "NATO UNCLASSIFIED" in text or "RELEASABLE FOR INTERNET" in text


def row_has_heading_class(tr) -> bool:
    return "heading" in _classes(tr)


def parse_metadata_strip(table, doc: LegacyDoc) -> None:
    """A metadata strip table is a single-row table with alternating
    BOLDUNDERLINE label, ':', value cells.

    Example layout per row:
      (NU) | INDEX REFERENCE NUMBER | : | F011 | STATUS | : | AGREED | DATE | : | 10-DEC-1991
    """
    rows = table_rows(table)
    if not rows:
        return
    for tr in rows:
        cells = row_cells(tr)
        pairs = _collect_label_value_pairs(cells)
        for label, value in pairs:
            _absorb_pair(label, value, doc)


def _collect_label_value_pairs(cells) -> list[tuple[str, str]]:
    """Pair labels with values using ':' separator cells as anchors.

    The baseline.css layout puts the security marker (NU) in its own cell,
    styled boldunderline, which we must NOT treat as a label. Pattern is:

        [(NU)] [LABEL] [:] [VALUE] [LABEL] [:] [VALUE] ...

    For each ':' cell at index k we take the previous non-empty cell as the
    label and the next non-empty cell as the value, skipping cells that are
    only whitespace or the '(NU)' marker.
    """
    pairs: list[tuple[str, str]] = []
    # Find all ":" anchor indices.
    colon_indices = [
        i for i, c in enumerate(cells)
        if cell_text(c).strip() == ":"
    ]
    if not colon_indices:
        return pairs

    def is_skippable(text: str) -> bool:
        t = text.strip()
        return t == "" or t == "(NU)"

    for idx, k in enumerate(colon_indices):
        # Walk backwards from k-1 to find the label.
        label = ""
        for j in range(k - 1, -1, -1):
            if j in colon_indices:
                break  # Don't cross a previous colon.
            t = cell_text(cells[j])
            if is_skippable(t):
                continue
            label = t
            break
        # Walk forward from k+1 to find the value.
        value = ""
        # Stop at the next colon or its preceding label.
        next_k = colon_indices[idx + 1] if idx + 1 < len(colon_indices) else len(cells)
        for j in range(k + 1, next_k):
            t = cell_text(cells[j])
            if is_skippable(t):
                continue
            value = t
            break
        if label:
            pairs.append((label, value))
    return pairs


def _bold_underline_text(cell) -> str:
    """If the cell contains a DIV with class='boldunderline', return its text."""
    for d in cell.find_all("div"):
        classes = _classes(d)
        if "boldunderline" in classes or "bold" in classes:
            return cell_text(d)
    return ""


def _absorb_pair(label: str, value: str, doc: LegacyDoc) -> None:
    label = label.strip().rstrip(":").lower()
    value = value.strip()
    if not label:
        return
    if label == "set format identifier":
        doc.identifier = _strip_nu(value)
        doc.kind = "Set"
    elif label == "mtf identifier":
        # MTF IDENTIFIER wins over a previously-set IRN — it's the human-
        # readable code (e.g. "ACO" instead of "F011").
        doc.identifier = _strip_nu(value)
        doc.kind = "Message"
        if doc.meta.get("index reference number") is None and value:
            # Keep the IRN around as supplementary metadata if it was set.
            pass
    elif label == "index reference number":
        if not doc.identifier:
            doc.identifier = _strip_nu(value)
        else:
            doc.meta["index reference number"] = value
        if doc.kind == "Legacy":
            doc.kind = "Field"
    elif label == "status":
        doc.status = value
    elif label == "date":
        doc.date = value
    elif label == "classname":
        doc.classname = value
    elif label in (
        "message text format name",
        "set format name",
        "field format name",
        "mtf name",
    ):
        if not doc.name:
            doc.name = _strip_nu(value)
        if "message text format name" in label:
            doc.kind = "Message"
        elif "set format name" in label:
            doc.kind = "Set"
        elif "field format name" in label:
            doc.kind = "Field"
    else:
        # Keep arbitrary metadata for the Details section.
        if value:
            doc.meta[label] = value


def _strip_nu(value: str) -> str:
    """Strip leading '(NU) ' prefix common in baseline.css pages."""
    return value.replace("(NU)", "").strip()


def parse_field_table(table, doc: LegacyDoc) -> None:
    rows = table_rows(table)
    if not rows:
        return
    header_row = rows[0]
    header_cells = row_cells(header_row)
    doc.field_columns = [cell_text(c) for c in header_cells if cell_text(c)]
    for tr in rows[1:]:
        cells = [cell_text(c) for c in row_cells(tr)]
        if not any(c.strip() for c in cells):
            continue
        doc.field_rows.append(cells)


def parse_legacy(raw: bytes) -> LegacyDoc:
    doc = LegacyDoc()
    root = parse(raw)
    tables = find_all_tables(root)

    for t in tables:
        if is_nato_header_strip(t):
            continue
        rows = table_rows(t)
        if not rows:
            continue
        # Is this the field-list table? Its first row has class=heading.
        if any(row_has_heading_class(tr) for tr in rows[:1]) and not doc.field_columns:
            parse_field_table(t, doc)
            continue
        # Otherwise treat as metadata strip.
        parse_metadata_strip(t, doc)

    # If we have no clear identifier yet but found header-ish text, leave it
    # blank — caller can decide whether to keep this page.
    return doc


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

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
      <span class="kind">{kind}</span>
      <h1>{identifier}</h1>
      <div class="badges">{badges}</div>
    </div>
    <p class="subtitle">{subtitle}</p>
  </header>

  {field_table_section}

  <section id="details">
    <h2>Details</h2>
    <dl class="meta">
{detail_rows}
    </dl>
  </section>

  <footer class="colophon">
    {original_link}
  </footer>
</main>
</body>
</html>
"""


def render_legacy(
    doc: LegacyDoc,
    src_path: Path,
    *,
    stylesheet_href: str = "../styles.css",
    index_href: str = "../index.html",
    original_href: str | None = None,
) -> str:
    title = doc.identifier + (f" · {doc.name.title()}" if doc.name else "")
    crumb_path = "/".join(src_path.parts[-4:])

    badges_parts: list[str] = []
    if doc.status:
        badges_parts.append(f'<span class="badge ok">{html.escape(doc.status)}</span>')
    if doc.classname:
        badges_parts.append(f'<span class="badge mono">{html.escape(doc.classname)}</span>')
    if doc.date:
        badges_parts.append(f'<span class="badge mono">{html.escape(doc.date)}</span>')

    field_table_section = ""
    if doc.field_columns:
        header_cells = "".join(f"<th>{html.escape(c)}</th>" for c in doc.field_columns)
        body_rows = []
        for row in doc.field_rows:
            cells_html = "".join(f"<td>{html.escape(c)}</td>" for c in row)
            body_rows.append(f"<tr>{cells_html}</tr>")
        field_table_section = (
            '<section id="fields"><h2>Fields</h2>'
            f'<table class="legacy-fields"><thead><tr>{header_cells}</tr></thead>'
            f'<tbody>{"".join(body_rows)}</tbody></table></section>'
        )

    detail_rows = []
    if doc.status:
        detail_rows.append(f"<dt>Status</dt><dd>{html.escape(doc.status)}</dd>")
    if doc.classname:
        detail_rows.append(f"<dt>Classname</dt><dd>{html.escape(doc.classname)}</dd>")
    if doc.date:
        detail_rows.append(f"<dt>Date</dt><dd>{html.escape(doc.date)}</dd>")
    for k, v in sorted(doc.meta.items()):
        detail_rows.append(
            f"<dt>{html.escape(k.title())}</dt><dd>{html.escape(v)}</dd>"
        )

    original_link = (
        f'<a class="orig" href="{html.escape(original_href, quote=True)}">View original</a>'
        if original_href
        else ""
    )

    return TEMPLATE.format(
        title=html.escape(title or src_path.stem),
        stylesheet_href=html.escape(stylesheet_href, quote=True),
        index_href=html.escape(index_href, quote=True),
        crumb_path=html.escape(crumb_path),
        kind=html.escape(f"Legacy {doc.kind}"),
        identifier=html.escape(doc.identifier or src_path.stem),
        subtitle=html.escape(doc.name),
        badges="".join(badges_parts),
        field_table_section=field_table_section,
        detail_rows="\n".join(detail_rows) if detail_rows else "<dt>—</dt><dd></dd>",
        original_link=original_link,
    )


def main():
    if len(sys.argv) != 2:
        print("usage: render_legacy.py <input.html>", file=sys.stderr)
        sys.exit(2)
    src = Path(sys.argv[1])
    doc = parse_legacy(src.read_bytes())
    sys.stdout.write(render_legacy(doc, src))


if __name__ == "__main__":
    main()
