#!/usr/bin/env python3
"""Parse a Word-exported MIP "Set" reference page and re-render it as a clean,
calm static HTML page (matching prototype/amsndat.html in style).

Single-file, stdlib-only. The HTML parser is custom because BeautifulSoup
isn't guaranteed to be installed. We rely on the rigid structure of these
Word "Filtered HTML" exports.

Usage:
    python3 prototype/render_set.py <path-to-source.html> > <output.html>
"""

from __future__ import annotations

import html
import re
import sys
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path


# ----------------------------------------------------------------------------
# Tiny DOM
# ----------------------------------------------------------------------------

VOID = {"meta", "br", "hr", "img", "input", "link"}


@dataclass
class Node:
    tag: str = ""
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    parent: "Node | None" = None

    def text(self) -> str:
        out = []
        for c in self.children:
            if isinstance(c, str):
                out.append(c)
            else:
                out.append(c.text())
        return "".join(out)

    def find_all(self, tag: str):
        for c in self.children:
            if isinstance(c, Node):
                if c.tag == tag:
                    yield c
                yield from c.find_all(tag)


# Tags that auto-close prior siblings of the same/known type. The baseline.css
# HTML files commonly open <TD> without a closing </TD>, which would otherwise
# nest each cell inside the previous one.
AUTOCLOSE_ON_OPEN = {
    "li": {"li"},
    "dt": {"dt", "dd"},
    "dd": {"dt", "dd"},
    "tr": {"tr", "td", "th"},
    "td": {"td", "th"},
    "th": {"td", "th"},
    "option": {"option"},
    "p": {"p"},
    "thead": {"thead", "tbody", "tfoot"},
    "tbody": {"thead", "tbody", "tfoot"},
    "tfoot": {"thead", "tbody", "tfoot"},
}


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self.stack = [self.root]

    def _autoclose_for(self, tag: str) -> None:
        close_set = AUTOCLOSE_ON_OPEN.get(tag)
        if not close_set:
            return
        # Walk the stack from the top; if the topmost element belongs to the
        # close_set, pop it (and only it). Don't pop across structural tags
        # like <table>/<tr> when closing a <td>.
        while len(self.stack) > 1 and self.stack[-1].tag in close_set:
            self.stack.pop()

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        self._autoclose_for(tag)
        node = Node(tag, dict(attrs), [], self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID:
            return
        # Pop until we close the matching tag (tolerate malformed Word HTML).
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_startendtag(self, tag, attrs):
        node = Node(tag.lower(), dict(attrs), [], self.stack[-1])
        self.stack[-1].children.append(node)

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def parse(raw_bytes: bytes) -> Node:
    text = raw_bytes.decode("windows-1252", errors="replace")
    b = _Builder()
    b.feed(text)
    return b.root


# ----------------------------------------------------------------------------
# Helpers for navigating the Word DOM
# ----------------------------------------------------------------------------

NBSP = "\xa0"


def clean(s: str) -> str:
    s = s.replace(NBSP, " ").replace("­", "")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def cell_text(td: Node) -> str:
    return clean(td.text())


def row_cells(tr: Node) -> list[Node]:
    return [c for c in tr.children if isinstance(c, Node) and c.tag == "td"]


def table_rows(table: Node) -> list[Node]:
    out = []
    for c in table.children:
        if not isinstance(c, Node):
            continue
        if c.tag == "tr":
            out.append(c)
        elif c.tag in ("thead", "tbody", "tfoot"):
            for cc in c.children:
                if isinstance(cc, Node) and cc.tag == "tr":
                    out.append(cc)
    return out


def all_tables(root: Node) -> list[Node]:
    return list(root.find_all("table"))


def get_class(node: Node) -> str:
    return node.attrs.get("class", "")


# ----------------------------------------------------------------------------
# Per-section parsers
# ----------------------------------------------------------------------------

@dataclass
class WireField:
    name: str
    use: str = ""
    length: str = ""


@dataclass
class SubField:
    sub_id: str
    name: str
    code: str
    description_html: str  # already-rewritten HTML for the description (links preserved)


@dataclass
class Field:
    num: int
    name: str
    summary: str = ""
    sub_fields: list[SubField] = field(default_factory=list)


@dataclass
class Doc:
    kind: str = "Set"            # default; "Message" if the first label says so
    identifier: str = ""
    name: str = ""
    reference_number: str = ""
    version: str = "1.0"
    status: str = ""
    set_version: str = ""
    wire_fields: list[WireField] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    fields: list[Field] = field(default_factory=list)
    structured_notation: str = ""
    structured_language: str = ""
    related_documents: list[str] = field(default_factory=list)
    sponsor: str = ""
    notes: str = ""
    remarks: str = ""
    message_applicability: list[dict] = field(default_factory=list)


def parse_header_card(table: Node, doc: Doc) -> None:
    """First MsoTableGrid: label-then-value rows like 'Set identifier (Name):' / 'AMSNDAT (AIRCRAFT MISSION DATA)'."""
    for tr in table_rows(table):
        cells = row_cells(tr)
        if len(cells) < 2:
            continue
        label = cell_text(cells[0]).rstrip(":").lower()
        value = cell_text(cells[1])
        if "set identifier" in label or "set name" in label:
            doc.kind = "Set"
            doc.identifier, doc.name = split_id_name(value)
        elif "message identifier" in label or "message name" in label:
            doc.kind = "Message"
            doc.identifier, doc.name = split_id_name(value)
        elif "message reference" in label or "reference number" in label:
            doc.reference_number = value
        elif "version number" in label or label == "version":
            doc.version = value


def split_id_name(value: str) -> tuple[str, str]:
    """'AMSNDAT (AIRCRAFT MISSION DATA)' -> ('AMSNDAT', 'AIRCRAFT MISSION DATA')."""
    m = re.match(r"^([A-Z0-9._]+)\s*\((.+)\)\s*$", value)
    if m:
        return m.group(1), m.group(2).strip()
    return value, ""


def is_wireformat_table(table: Node) -> bool:
    """The wire-format block is an MsoNormalTable whose body contains:
       - bookmark links #RPTBKMK<NAME>
       - cells of just 'M' / 'O' / 'C'
       - a row that starts with the set identifier text, then '/' separators."""
    if "MsoNormalTable" not in get_class(table):
        return False
    txt = table.text()
    return "/" in txt and any(
        f">{m}<" in str(t)  # heuristic only used as a sanity check
        for m in ("M", "O", "C")
        for t in []
    ) or has_bookmark(table)


def has_bookmark(node: Node) -> bool:
    for a in node.find_all("a"):
        href = a.attrs.get("href", "")
        name = a.attrs.get("name", "")
        if href.startswith("#RPTBKMK") or name.startswith("RPTBKMK"):
            return True
    return False


def parse_wire_block(table: Node, doc: Doc) -> None:
    """Pull field names (from bookmark links), then M/O/C row and length row."""
    names: list[str] = []
    seen = set()
    for a in table.find_all("a"):
        href = a.attrs.get("href", "")
        if href.startswith("#RPTBKMK"):
            t = clean(a.text())
            if t and t not in seen:
                seen.add(t)
                names.append(t)

    uses: list[str] = []
    lengths: list[str] = []

    for tr in table_rows(table):
        cells = row_cells(tr)
        contents = [cell_text(c) for c in cells]
        non_empty = [x for x in contents if x and x != ""]
        # M/O/C row: only single-letter M/O/C entries and slashes.
        letter_set = {"M", "O", "C"}
        if non_empty and all(x in letter_set for x in non_empty):
            uses.extend(non_empty)
            continue
        # Length row: starts with the set identifier, then alternates with '/'.
        if non_empty and non_empty[0] == doc.identifier:
            for x in non_empty[1:]:
                if x == "/":
                    continue
                if re.match(r"^\d+-\d+$", x):
                    lengths.append(x)
            continue

    for i, n in enumerate(names):
        u = uses[i] if i < len(uses) else ""
        L = lengths[i] if i < len(lengths) else ""
        doc.wire_fields.append(WireField(name=n, use=u, length=L))


def parse_examples_table(table: Node, doc: Doc) -> None:
    rows = table_rows(table)
    if not rows:
        return
    cells = row_cells(rows[0])
    if len(cells) < 2:
        return
    # The second cell contains the example strings, separated by <br>.
    container = cells[1]
    lines = collect_br_separated_lines(container)
    for line in lines:
        line = clean(line)
        if line:
            doc.examples.append(line)


def collect_br_separated_lines(node: Node) -> list[str]:
    """Walk node, splitting at <br>."""
    lines: list[str] = []
    buf: list[str] = []

    def visit(n):
        nonlocal buf, lines
        if isinstance(n, str):
            buf.append(n)
            return
        if n.tag == "br":
            lines.append("".join(buf))
            buf = []
            return
        for c in n.children:
            visit(c)

    visit(node)
    lines.append("".join(buf))
    return [clean(x) for x in lines if clean(x)]


# ----------------------------------------------------------------------------
# Field breakdown parsing
# ----------------------------------------------------------------------------

SUB_ID_RX = re.compile(r"^\d+[A-Z]$")


def looks_like_breakdown_table(table: Node) -> bool:
    rows = table_rows(table)
    if not rows:
        return False
    headers = [cell_text(c).lower() for c in row_cells(rows[0])]
    text = " ".join(headers)
    return "designator" in text and "field desc" in text


def parse_breakdown_table(table: Node, doc: Doc) -> None:
    rows = table_rows(table)
    if not rows:
        return
    current: Field | None = None
    pending_summary_for: Field | None = None

    for tr in rows[1:]:  # skip header
        cells = row_cells(tr)
        if not cells:
            continue
        col0 = cell_text(cells[0])
        # Top-level field row: col0 is a number; second cell is the bold name (colspan).
        if col0.isdigit():
            if len(cells) < 2:
                continue
            name = cell_text(cells[1])
            current = Field(num=int(col0), name=name)
            doc.fields.append(current)
            # If there's a description in the trailing cells (col 5 / 6), attach as summary.
            tail = " ".join(cell_text(c) for c in cells[2:] if cell_text(c)).strip()
            if tail:
                current.summary = tail
            else:
                pending_summary_for = current
            continue

        # Sub-row or summary row: find the column containing the sub-id and align by columns.
        # Columns we care about: sub-id (NN[A-Z]), sub-name, code, description.
        # In this format, the cells are typically [indent, indent, sub-id, sub-name, code, description].
        # We don't trust column count; search by content.
        sub_id = ""
        sub_id_idx = -1
        for i, c in enumerate(cells):
            t = cell_text(c)
            if SUB_ID_RX.match(t):
                sub_id = t
                sub_id_idx = i
                break

        if sub_id:
            if current is None:
                continue
            sub_name = cell_text(cells[sub_id_idx + 1]) if sub_id_idx + 1 < len(cells) else ""
            code = cell_text(cells[sub_id_idx + 2]) if sub_id_idx + 2 < len(cells) else ""
            desc_idx = sub_id_idx + 3
            desc_html = (
                render_inline_html(cells[desc_idx]) if desc_idx < len(cells) else ""
            )
            current.sub_fields.append(
                SubField(sub_id=sub_id, name=sub_name, code=code, description_html=desc_html)
            )
            pending_summary_for = None
            continue

        # No sub-id and no top-level number: this might be a summary row for the
        # most recent top-level field.
        if pending_summary_for is not None:
            row_text = clean(" ".join(cell_text(c) for c in cells))
            if row_text:
                pending_summary_for.summary = row_text
                pending_summary_for = None


def render_inline_html(td: Node) -> str:
    """Render description cell, preserving inline <a> links and converting quoted
    examples into <code>. Quote-to-code transformation runs on text-node content
    only, never on attribute strings — otherwise href values would get rewritten."""
    return clean(_collect_inline(td, in_link=False))


_QUOTE_RX = re.compile(r'"([^"\n]+)"')


def _escape_text_to_html(text: str) -> str:
    """Escape text content and wrap `"..."` runs in <code>."""
    pieces: list[str] = []
    pos = 0
    for m in _QUOTE_RX.finditer(text):
        if m.start() > pos:
            pieces.append(html.escape(text[pos : m.start()], quote=False))
        inner = html.escape(m.group(1), quote=False)
        pieces.append(f'<code>"{inner}"</code>')
        pos = m.end()
    if pos < len(text):
        pieces.append(html.escape(text[pos:], quote=False))
    return "".join(pieces)


def _collect_inline(node: Node, in_link: bool) -> str:
    """Render inline content. The `in_link` flag is set inside <a> so we don't
    try to wrap quoted runs as code inside link text (it usually looks worse)."""
    out: list[str] = []
    for c in node.children:
        if isinstance(c, str):
            text = c.replace(NBSP, " ")
            if in_link:
                out.append(html.escape(text, quote=False))
            else:
                out.append(_escape_text_to_html(text))
            continue
        if c.tag in ("p", "div", "span"):
            out.append(_collect_inline(c, in_link))
        elif c.tag == "br":
            out.append(" ")
        elif c.tag == "a":
            href = c.attrs.get("href", "")
            inner = _collect_inline(c, in_link=True)
            if href and not href.startswith("#RPTBKMK"):
                out.append(
                    f'<a href="{html.escape(href, quote=True)}">{inner}</a>'
                )
            else:
                out.append(inner)
        elif c.tag in ("b", "strong"):
            out.append(f"<b>{_collect_inline(c, in_link)}</b>")
        elif c.tag in ("i", "em"):
            out.append(f"<i>{_collect_inline(c, in_link)}</i>")
        else:
            out.append(_collect_inline(c, in_link))
    return "".join(out)


# ----------------------------------------------------------------------------
# Trailing metadata block parsers
# ----------------------------------------------------------------------------

def parse_metadata_table(table: Node, doc: Doc) -> None:
    """A label/value MsoTableGrid carrying Structured Notation, Sponsor, etc."""
    for tr in table_rows(table):
        cells = row_cells(tr)
        if len(cells) < 2:
            continue
        label = cell_text(cells[0]).rstrip(":").lower()
        value_cell = cells[1]
        value = cell_text(value_cell)
        if label == "":
            continue
        if "structured notation" in label:
            doc.structured_notation = value
        elif "structured language" in label:
            doc.structured_language = value
        elif "related documents" in label:
            doc.related_documents = collect_br_separated_lines(value_cell)
        elif label == "sponsor":
            doc.sponsor = value
        elif label == "notes":
            doc.notes = value
        elif label == "remarks":
            doc.remarks = value
        elif label == "status":
            doc.status = value
        elif "set version" in label:
            doc.set_version = value


def parse_message_applicability(table: Node, doc: Doc) -> None:
    rows = table_rows(table)
    if not rows:
        return
    header = [cell_text(c).lower() for c in row_cells(rows[0])]
    if "message identifier" not in " ".join(header):
        return
    for tr in rows[1:]:
        vals = [cell_text(c) for c in row_cells(tr)]
        if not any(vals):
            continue
        keys = ["message", "number", "version", "status"]
        rec = {}
        for k, v in zip(keys, vals):
            rec[k] = v
        if rec:
            doc.message_applicability.append(rec)


# ----------------------------------------------------------------------------
# Driver: walk the document, classify each table, dispatch.
# ----------------------------------------------------------------------------

def parse_document(raw: bytes) -> Doc:
    root = parse(raw)
    tables = all_tables(root)

    doc = Doc()

    # 1) Header card (first MsoTableGrid with "Set identifier" / "Message identifier").
    for t in tables:
        if "MsoTableGrid" in get_class(t):
            txt = t.text().lower()
            if "set identifier" in txt or "message identifier" in txt or "message reference" in txt:
                parse_header_card(t, doc)
                break

    # 2) Wire-format blocks. Identify by: MsoNormalTable + contains bookmark links + contains
    # rows of just M/O/C single letters + contains the identifier in a length row.
    for t in tables:
        if "MsoNormalTable" not in get_class(t):
            continue
        if not has_bookmark(t):
            continue
        rows = table_rows(t)
        if not rows:
            continue
        # Skip the field-breakdown table (different shape, has Designator header).
        if looks_like_breakdown_table(t):
            continue
        parse_wire_block(t, doc)

    # 3) Examples table (MsoTableGrid whose first cell text starts with "Examples").
    for t in tables:
        if "MsoTableGrid" not in get_class(t):
            continue
        rows = table_rows(t)
        if not rows:
            continue
        first = row_cells(rows[0])
        if first and cell_text(first[0]).lower().startswith("examples"):
            parse_examples_table(t, doc)
            break

    # 4) Field breakdown.
    for t in tables:
        if looks_like_breakdown_table(t):
            parse_breakdown_table(t, doc)
            break

    # 5) Trailing metadata block (Structured Notation / Sponsor / ...).
    for t in tables:
        if "MsoTableGrid" not in get_class(t):
            continue
        txt = t.text().lower()
        if "structured notation" in txt or "sponsor" in txt or "related documents" in txt:
            parse_metadata_table(t, doc)

    # 6) Message Applicability table.
    for t in tables:
        rows = table_rows(t)
        if not rows:
            continue
        header = " ".join(cell_text(c).lower() for c in row_cells(rows[0]))
        if "message identifier" in header and "message number" in header:
            parse_message_applicability(t, doc)
            break

    return doc


# ----------------------------------------------------------------------------
# Renderer
# ----------------------------------------------------------------------------

CHIP_CLASS = {"M": "chip chip-m", "O": "chip chip-o", "C": "chip chip-c"}


def chip(use: str) -> str:
    if use not in CHIP_CLASS:
        return ""
    return f'<span class="{CHIP_CLASS[use]}">{use}</span>'


def render_html(
    doc: Doc,
    src_path: Path,
    *,
    stylesheet_href: str = "../styles.css",
    original_href: str | None = None,
    index_href: str = "../index.html",
) -> str:
    title = f"{doc.identifier}" + (f" · {doc.name.title()}" if doc.name else "")
    crumb_path = "/".join(src_path.parts[-3:])
    original_link = (
        f'<a class="orig" href="{html.escape(original_href, quote=True)}">View original</a>'
        if original_href
        else ""
    )

    # Wire-format strip with clickable slots.
    slots = []
    for i, _ in enumerate(doc.wire_fields, 1):
        slots.append(
            f'<span class="sep">/</span><a class="slot" href="#field-{i}">{i}</a>'
        )
    wire_strip = (
        f'<span class="set">{html.escape(doc.identifier)}</span>'
        + "".join(slots)
        + '<span class="term">//</span>'
    )

    # Field index table.
    field_rows = []
    for i, wf in enumerate(doc.wire_fields, 1):
        field_rows.append(
            "<tr>"
            f'<td class="num">{i}</td>'
            f'<td class="use">{chip(wf.use)}</td>'
            f'<td class="len">{html.escape(wf.length)}</td>'
            f'<td class="name"><a href="#field-{i}">{html.escape(wf.name)}</a></td>'
            "</tr>"
        )

    # Examples (slashes muted, terminator muted).
    example_rows = []
    for ex in doc.examples:
        example_rows.append('<span class="row">' + style_example(ex) + "</span>")

    # Field cards.
    field_cards = []
    for fld in doc.fields:
        # Match wire-format metadata if positions line up.
        meta = ""
        if 1 <= fld.num <= len(doc.wire_fields):
            wf = doc.wire_fields[fld.num - 1]
            meta = f'<span class="field-meta">{chip(wf.use)} {html.escape(wf.length)}</span>'
        subs = []
        for s in fld.sub_fields:
            code_html = (
                f' <span class="code">{html.escape(s.code)}</span>' if s.code else ""
            )
            subs.append(
                f'<div class="subfield" id="field-{fld.num}{s.sub_id[-1].lower()}">'
                f'<span class="sub-id">{html.escape(s.sub_id)}</span>'
                f'<span class="sub-name">{html.escape(s.name)}{code_html}</span>'
                f'<p class="sub-desc">{s.description_html}</p>'
                "</div>"
            )
        summary = (
            f'<p class="field-summary">{html.escape(fld.summary)}</p>'
            if fld.summary
            else ""
        )
        field_cards.append(
            f'<article class="field" id="field-{fld.num}">'
            "<header>"
            f'<span class="num">{fld.num}</span>'
            f"<h3>{html.escape(fld.name)}</h3>"
            f"{meta}"
            "</header>"
            f"{summary}"
            + "".join(subs)
            + "</article>"
        )

    # Related docs list.
    if doc.related_documents:
        rel_html = "<ul>" + "".join(
            f"<li>{html.escape(d)}</li>" for d in doc.related_documents
        ) + "</ul>"
    else:
        rel_html = '<span class="muted">None</span>'

    notation = (
        f'<div class="notation">{html.escape(doc.structured_notation)}</div>'
        if doc.structured_notation
        else ""
    )

    # Message applicability table.
    msg_rows = []
    for m in doc.message_applicability:
        msg_rows.append(
            "<tr>"
            f'<td>{html.escape(m.get("message", ""))}</td>'
            f'<td class="code">{html.escape(m.get("number", ""))}</td>'
            f'<td class="code">{html.escape(m.get("version", ""))}</td>'
            f'<td>{html.escape(m.get("status", ""))}</td>'
            "</tr>"
        )

    status_badge = (
        f'<span class="badge ok">{html.escape(doc.status)}</span>' if doc.status else ""
    )
    version_badge = (
        f'<span class="badge">v{html.escape(doc.set_version or doc.version)}</span>'
    )

    used_section = (
        f"""
  <section id="usage">
    <h2>Used in messages</h2>
    <table class="usage">
      <thead><tr><th>Message</th><th>Number</th><th>Version</th><th>Status</th></tr></thead>
      <tbody>{"".join(msg_rows)}</tbody>
    </table>
  </section>
"""
        if msg_rows
        else ""
    )

    return TEMPLATE.format(
        title=html.escape(title),
        crumb_path=html.escape(crumb_path),
        kind=html.escape(doc.kind),
        identifier=html.escape(doc.identifier),
        subtitle=html.escape(doc.name),
        version_badge=version_badge,
        status_badge=status_badge,
        wire_strip=wire_strip,
        field_index_rows="\n".join(field_rows),
        example_rows="\n".join(example_rows),
        field_cards="\n".join(field_cards),
        notation_section=(
            f'<section id="notation"><h2>Structured notation</h2>{notation}</section>'
            if notation
            else ""
        ),
        structured_language=html.escape(doc.structured_language or "—"),
        related_documents=rel_html,
        sponsor=html.escape(doc.sponsor or "None"),
        notes=html.escape(doc.notes or "None"),
        remarks=html.escape(doc.remarks or "None"),
        status=html.escape(doc.status or "—"),
        set_version=html.escape(doc.set_version or doc.version or "—"),
        used_section=used_section,
        stylesheet_href=html.escape(stylesheet_href, quote=True),
        index_href=html.escape(index_href, quote=True),
        original_link=original_link,
    )


def style_example(ex: str) -> str:
    """Render an example string with slashes muted and the trailing // muted."""
    # Trailing terminator: one of '//' or '/'.
    term_match = re.search(r"(/?/)$", ex)
    term = ""
    body = ex
    if term_match:
        term = term_match.group(1)
        body = ex[: -len(term)]
    out = []
    for c in body:
        if c == "/":
            out.append('<span class="slash">/</span>')
        else:
            out.append(html.escape(c, quote=False))
    if term:
        out.append(f'<span class="term">{term}</span>')
    return "".join(out)


# ----------------------------------------------------------------------------
# HTML template (mirrors prototype/amsndat.html styles).
# ----------------------------------------------------------------------------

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
      <div class="badges">{version_badge}{status_badge}</div>
    </div>
    <p class="subtitle">{subtitle}</p>
  </header>

  <section id="wire">
    <h2>Wire format</h2>
    <div class="wire">{wire_strip}</div>
    <table class="fieldgrid">
      <thead><tr><th>#</th><th>Use</th><th>Length</th><th>Field</th></tr></thead>
      <tbody>
{field_index_rows}
      </tbody>
    </table>
  </section>

  <section id="examples">
    <h2>Examples</h2>
    <div class="examples">
{example_rows}
    </div>
  </section>

  <section id="fields">
    <h2>Field reference</h2>
{field_cards}
  </section>

  {notation_section}

  <section id="details">
    <h2>Details</h2>
    <dl class="meta">
      <dt>Structured language</dt><dd>{structured_language}</dd>
      <dt>Related documents</dt><dd>{related_documents}</dd>
      <dt>Sponsor</dt><dd>{sponsor}</dd>
      <dt>Notes</dt><dd>{notes}</dd>
      <dt>Remarks</dt><dd>{remarks}</dd>
      <dt>Status</dt><dd>{status}</dd>
      <dt>Set version</dt><dd>{set_version}</dd>
    </dl>
  </section>

  {used_section}

  <footer class="colophon">
    {original_link}
  </footer>
</main>
</body>
</html>
"""


def main():
    if len(sys.argv) != 2:
        print("usage: render_set.py <input.html>", file=sys.stderr)
        sys.exit(2)
    src = Path(sys.argv[1])
    raw = src.read_bytes()
    doc = parse_document(raw)
    sys.stdout.write(render_html(doc, src))


if __name__ == "__main__":
    main()
