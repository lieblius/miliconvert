#!/usr/bin/env python3
"""Render Word-exported MIP Message pages (e.g. ATO 1.0, ACO 1.0).

A Message page contains:
  - a top metadata block (Message Reference Number, Version, Message identifier,
    Related Documents, Purpose, Sponsor, Notes, Remarks, Status)
  - a "composition" table listing every set used in the message
    (columns: Seg, Alt, Rpt, Occ, SETID, Seq, Set Format Name, Description)
  - then the wire-format / breakdown of each contained set inline (we link
    to the standalone set page for that detail, since we already render those)

We surface the composition table prominently with links to /sets/<id>.html.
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
    NBSP,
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
class CompositionRow:
    seg: str = ""
    alt: str = ""
    rpt: str = ""
    occ: str = ""
    setid: str = ""
    seq: str = ""
    name: str = ""
    description: str = ""


@dataclass
class Segment:
    path: str = ""            # "4.1.1"
    name: str = ""            # "TASKED UNIT SEGMENT"
    modality: str = ""        # MANDATORY / OPTIONAL / CONDITIONAL / OPERATIONALLY MANDATORY ...
    cardinality: str = ""     # MAY/MUST be repeated, etc.
    sets: list[CompositionRow] = field(default_factory=list)
    children: list["Segment"] = field(default_factory=list)


@dataclass
class Message:
    identifier: str = ""
    name: str = ""
    reference_number: str = ""
    version: str = ""
    related_documents: list[str] = field(default_factory=list)
    purpose: str = ""
    sponsor: str = ""
    notes: str = ""
    remarks: str = ""
    status: str = ""
    composition: list[CompositionRow] = field(default_factory=list)  # outer
    segments: list[Segment] = field(default_factory=list)  # top-level segments


def _label_match(label: str, *needles: str) -> bool:
    label = label.lower().rstrip(":").strip()
    return any(n in label for n in needles)


def split_id_name(value: str) -> tuple[str, str]:
    m = re.match(r"^([A-Z0-9._]+)\s*\((.+)\)\s*$", value)
    if m:
        return m.group(1), m.group(2).strip()
    return value, ""


def parse_message_header(table, msg: Message) -> None:
    """Parses the first two MsoTableGrids in a Message page: the small
    Message Reference Number / Version Number card, and the bigger metadata
    card with identifier, related docs, purpose, sponsor, etc."""
    for tr in table_rows(table):
        cells = row_cells(tr)
        if len(cells) < 2:
            continue
        label = cell_text(cells[0])
        if not label:
            continue
        value_cell = cells[1]
        value = cell_text(value_cell)
        if _label_match(label, "message reference number"):
            msg.reference_number = value
        elif _label_match(label, "version number"):
            msg.version = value
        elif _label_match(label, "message identifier"):
            msg.identifier, msg.name = split_id_name(value)
        elif _label_match(label, "related documents"):
            msg.related_documents = collect_br_separated_lines(value_cell)
        elif _label_match(label, "purpose"):
            msg.purpose = value
        elif _label_match(label, "sponsor"):
            msg.sponsor = value
        elif _label_match(label, "notes"):
            msg.notes = value
        elif _label_match(label, "remarks"):
            msg.remarks = value
        elif _label_match(label, "status"):
            msg.status = value


def looks_like_composition_table(table) -> bool:
    rows = table_rows(table)
    if not rows:
        return False
    header = " ".join(cell_text(c).lower() for c in row_cells(rows[0]))
    return "setid" in header and "seg" in header


def parse_composition(table, msg: Message) -> None:
    rows = table_rows(table)
    if len(rows) < 2:
        return
    header_cells = [cell_text(c).lower() for c in row_cells(rows[0])]

    def col(name_substrings: tuple[str, ...]) -> int:
        for i, h in enumerate(header_cells):
            for s in name_substrings:
                if s in h:
                    return i
        return -1

    col_seg = col(("seg",))
    col_alt = col(("alt",))
    col_rpt = col(("rpt",))
    col_occ = col(("occ",))
    col_setid = col(("setid", "set id"))
    col_seq = col(("seq",))
    col_name = col(("set format name", "format name", "name"))
    col_desc = col(("description", "desc"))

    for tr in rows[1:]:
        cells = [cell_text(c) for c in row_cells(tr)]
        # Some rows are "REPEATABLE" or similar Word artifacts; skip if blank.
        if not any(cells):
            continue
        # Continuation rows that lack a setid → append description to previous row.
        setid = cells[col_setid].strip() if 0 <= col_setid < len(cells) else ""
        if not setid and msg.composition:
            tail = " ".join(c for c in cells if c).strip()
            if tail:
                prev = msg.composition[-1]
                prev.description = clean(f"{prev.description} {tail}")
            continue

        def at(i: int) -> str:
            return cells[i].strip() if 0 <= i < len(cells) else ""

        row = CompositionRow(
            seg=at(col_seg),
            alt=at(col_alt),
            rpt=at(col_rpt),
            occ=at(col_occ),
            setid=setid,
            seq=at(col_seq),
            name=at(col_name),
            description=at(col_desc),
        )
        msg.composition.append(row)


_START_RX = re.compile(
    r"\[([\d.]+)\]\s+Start\s+of\s+(.+?)\s+Segment\s+(.+?)\s+which\s+(MAY|MUST)\s+",
    re.IGNORECASE | re.DOTALL,
)
_END_RX = re.compile(r"\[([\d.]+)\]\s+End\s+of\b", re.IGNORECASE)


def _iter_nodes(node):
    """Document-order iteration of all child nodes (no strings)."""
    for c in node.children:
        if isinstance(c, str):
            continue
        yield c
        yield from _iter_nodes(c)


def _segment_start(text: str):
    """If text matches a segment Start marker, return
    (path, modality, name, cardinality). Otherwise None."""
    m = _START_RX.search(text)
    if not m:
        return None
    path = m.group(1)
    modality_raw = m.group(2)
    name = m.group(3)
    cardinality_word = m.group(4).upper()
    # 'Operationally Mandatory' style — collapse runs of whitespace.
    modality = clean(modality_raw).upper()
    # Trim trailing "(may be repeated...)" cruft from name.
    name = clean(name)
    return path, modality, name, cardinality_word


def _segment_end(text: str) -> str | None:
    m = _END_RX.search(text)
    return m.group(1) if m else None


def _parse_path(path: str) -> tuple[int, ...]:
    return tuple(int(p) for p in path.split("."))


def parse_segments(root, msg: Message) -> None:
    """Walk the document in order; build msg.segments using paragraph
    markers and the composition tables encountered while inside a segment.
    The outermost composition table (before any segment marker) is left in
    msg.composition."""
    seg_by_path: dict[tuple[int, ...], Segment] = {}
    stack: list[Segment] = []

    for node in _iter_nodes(root):
        if node.tag == "p":
            text = clean(node.text())
            start = _segment_start(text)
            if start:
                path, modality, name, card_word = start
                # cardinality phrase: pull the rest of the sentence after MAY/MUST
                m = re.search(
                    r"(MAY|MUST)\s+(.+?)(?:\.|$)", text, re.IGNORECASE | re.DOTALL
                )
                cardinality = (
                    clean(f"{card_word} {m.group(2)}") if m else card_word
                )
                seg = Segment(
                    path=path, name=name, modality=modality, cardinality=cardinality,
                )
                seg_by_path[_parse_path(path)] = seg
                # Attach as child of the nearest ancestor whose path is a
                # prefix of this one. If none, it's a top-level segment.
                parent_path = _parse_path(path)[:-1]
                if parent_path and parent_path in seg_by_path:
                    seg_by_path[parent_path].children.append(seg)
                else:
                    msg.segments.append(seg)
                stack.append(seg)
                continue
            end = _segment_end(text)
            if end is not None:
                # Pop until we close that path (defensive against malformed pairs).
                while stack and stack[-1].path != end:
                    stack.pop()
                if stack:
                    stack.pop()
                continue
        elif node.tag == "table" and looks_like_composition_table(node):
            rows = _extract_composition_rows(node)
            if stack:
                stack[-1].sets.extend(rows)
            else:
                msg.composition.extend(rows)


def _extract_composition_rows(table) -> list[CompositionRow]:
    """Same logic as parse_composition() but returns the rows instead of
    appending to msg.composition. Used by the segment walker so it can
    attach rows to the right segment."""
    out: list[CompositionRow] = []
    rows = table_rows(table)
    if len(rows) < 2:
        return out
    header_cells = [cell_text(c).lower() for c in row_cells(rows[0])]

    def col(name_substrings: tuple[str, ...]) -> int:
        for i, h in enumerate(header_cells):
            for s in name_substrings:
                if s in h:
                    return i
        return -1

    col_seg = col(("seg",))
    col_alt = col(("alt",))
    col_rpt = col(("rpt",))
    col_occ = col(("occ",))
    col_setid = col(("setid", "set id"))
    col_seq = col(("seq",))
    col_name = col(("set format name", "format name", "name"))
    col_desc = col(("description", "desc"))

    for tr in rows[1:]:
        cells = [cell_text(c) for c in row_cells(tr)]
        if not any(cells):
            continue
        setid = cells[col_setid].strip() if 0 <= col_setid < len(cells) else ""
        if not setid and out:
            tail = " ".join(c for c in cells if c).strip()
            if tail:
                out[-1].description = clean(f"{out[-1].description} {tail}")
            continue

        def at(i: int) -> str:
            return cells[i].strip() if 0 <= i < len(cells) else ""

        out.append(CompositionRow(
            seg=at(col_seg), alt=at(col_alt), rpt=at(col_rpt), occ=at(col_occ),
            setid=setid, seq=at(col_seq), name=at(col_name), description=at(col_desc),
        ))
    return out


def parse_message(raw: bytes) -> Message:
    msg = Message()
    root = parse(raw)
    tables = all_tables(root)

    # Walk MsoTableGrid header cards (there are usually two consecutive).
    # Use clean() to flatten internal whitespace so labels that wrap across
    # source lines ('Message\n  identifier') still match.
    for t in tables:
        if "MsoTableGrid" not in get_class(t):
            continue
        text = clean(t.text()).lower()
        if "message reference number" in text or "message identifier" in text:
            parse_message_header(t, msg)

    # Build the segment tree in document order. The outer-most composition
    # tables (before any "Start of Segment" marker) go into msg.composition;
    # everything else goes under msg.segments[*].sets recursively.
    parse_segments(root, msg)

    return msg


# ----------------------------------------------------------------------------
# Render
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
      <span class="kind">Message</span>
      <h1>{identifier}</h1>
      <div class="badges">{version_badge}{status_badge}{refnum_badge}</div>
    </div>
    <p class="subtitle">{subtitle}</p>
  </header>

  {purpose_section}

  <section id="composition">
    <h2>Message header sets</h2>
    <p class="section-lede">{composition_count}</p>
    <table class="composition">
      <thead><tr><th>Seg</th><th>Alt</th><th>Rpt</th><th>Occ</th><th>Set</th><th>Seq</th><th>Set Format Name</th></tr></thead>
      <tbody>
{composition_rows}
      </tbody>
    </table>
  </section>

  {structure_section}

  <section id="details">
    <h2>Details</h2>
    <dl class="meta">
      <dt>Reference number</dt><dd>{refnum}</dd>
      <dt>Related documents</dt><dd>{related_documents}</dd>
      <dt>Sponsor</dt><dd>{sponsor}</dd>
      <dt>Notes</dt><dd>{notes}</dd>
      <dt>Remarks</dt><dd>{remarks}</dd>
      <dt>Status</dt><dd>{status}</dd>
      <dt>Version</dt><dd>{version}</dd>
    </dl>
  </section>

  <footer class="colophon">
    {original_link}
  </footer>
</main>
</body>
</html>
"""


def _render_segment_block(
    seg: Segment, set_slug_map: dict[str, str], depth: int = 0,
) -> str:
    """Render one segment as a <details> block with its sets table and
    nested children, mirroring the source document's [X.Y.Z] hierarchy."""
    sets_html = ""
    if seg.sets:
        rows: list[str] = []
        for c in seg.sets:
            slug = set_slug_map.get(c.setid)
            if slug:
                set_cell = (
                    f'<a class="set-link" href="../sets/{html.escape(slug, quote=True)}">'
                    f'{html.escape(c.setid)}</a>'
                )
            else:
                set_cell = html.escape(c.setid)
            rows.append(
                "<tr>"
                f'<td>{html.escape(c.seg)}</td>'
                f'<td>{html.escape(c.alt)}</td>'
                f'<td>{html.escape(c.rpt)}</td>'
                f'<td>{html.escape(c.occ)}</td>'
                f'<td class="setid">{set_cell}</td>'
                f'<td>{html.escape(c.seq)}</td>'
                f'<td>{html.escape(c.name)}</td>'
                "</tr>"
            )
        sets_html = (
            '<table class="composition">'
            '<thead><tr><th>Seg</th><th>Alt</th><th>Rpt</th><th>Occ</th>'
            '<th>Set</th><th>Seq</th><th>Set Format Name</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody>'
            '</table>'
        )

    children_html = "".join(
        _render_segment_block(c, set_slug_map, depth + 1) for c in seg.children
    )

    return (
        f'<details class="msg-segment" data-depth="{depth}" open>'
        '<summary>'
        f'<span class="seg-path">[{html.escape(seg.path)}]</span>'
        f'<span class="seg-name">{html.escape(seg.name)}</span>'
        f'<span class="seg-modality">{html.escape(seg.modality)}</span>'
        f'<span class="seg-card">{html.escape(seg.cardinality)}</span>'
        '</summary>'
        f'<div class="msg-segment-body">{sets_html}{children_html}</div>'
        '</details>'
    )


def render_message(
    msg: Message,
    src_path: Path,
    *,
    stylesheet_href: str = "../styles.css",
    index_href: str = "../index.html",
    original_href: str | None = None,
    set_slug_map: dict[str, str] | None = None,
) -> str:
    title = msg.identifier + (f" · {msg.name.title()}" if msg.name else "")
    crumb_path = "/".join(src_path.parts[-3:])

    purpose_section = (
        f'<section id="purpose"><h2>Purpose</h2><p class="prose">{html.escape(msg.purpose)}</p></section>'
        if msg.purpose
        else ""
    )

    set_slug_map = set_slug_map or {}

    if msg.segments:
        blocks = "".join(
            _render_segment_block(s, set_slug_map) for s in msg.segments
        )
        structure_section = (
            '<section id="structure">'
            '<h2>Structure</h2>'
            '<p class="section-lede">Nested message segments, in source order.</p>'
            f'{blocks}'
            '</section>'
        )
    else:
        structure_section = ""

    rows_html: list[str] = []
    for c in msg.composition:
        setid = c.setid.strip()
        slug = set_slug_map.get(setid)
        if slug:
            set_cell = f'<a class="set-link" href="../sets/{html.escape(slug, quote=True)}">{html.escape(setid)}</a>'
        else:
            set_cell = html.escape(setid)
        rows_html.append(
            "<tr>"
            f'<td>{html.escape(c.seg)}</td>'
            f'<td>{html.escape(c.alt)}</td>'
            f'<td>{html.escape(c.rpt)}</td>'
            f'<td>{html.escape(c.occ)}</td>'
            f'<td class="setid">{set_cell}</td>'
            f'<td>{html.escape(c.seq)}</td>'
            f'<td>{html.escape(c.name)}</td>'
            "</tr>"
        )

    related = (
        "<ul>" + "".join(f"<li>{html.escape(d)}</li>" for d in msg.related_documents) + "</ul>"
        if msg.related_documents
        else '<span class="muted">None</span>'
    )

    version_badge = (
        f'<span class="badge">v{html.escape(msg.version)}</span>' if msg.version else ""
    )
    status_badge = (
        f'<span class="badge ok">{html.escape(msg.status)}</span>' if msg.status else ""
    )
    refnum_badge = (
        f'<span class="badge mono">{html.escape(msg.reference_number)}</span>' if msg.reference_number else ""
    )

    original_link = (
        f'<a class="orig" href="{html.escape(original_href, quote=True)}">View original</a>'
        if original_href
        else ""
    )

    return TEMPLATE.format(
        title=html.escape(title),
        stylesheet_href=html.escape(stylesheet_href, quote=True),
        index_href=html.escape(index_href, quote=True),
        crumb_path=html.escape(crumb_path),
        identifier=html.escape(msg.identifier),
        subtitle=html.escape(msg.name),
        version_badge=version_badge,
        status_badge=status_badge,
        refnum_badge=refnum_badge,
        purpose_section=purpose_section,
        structure_section=structure_section,
        composition_count=html.escape(f"{len(msg.composition)} sets") if msg.composition else "No composition table found",
        composition_rows="\n".join(rows_html),
        refnum=html.escape(msg.reference_number or "—"),
        related_documents=related,
        sponsor=html.escape(msg.sponsor or "None"),
        notes=html.escape(msg.notes or "None"),
        remarks=html.escape(msg.remarks or "None"),
        status=html.escape(msg.status or "—"),
        version=html.escape(msg.version or "—"),
        original_link=original_link,
    )


def main():
    if len(sys.argv) != 2:
        print("usage: render_message.py <input.html>", file=sys.stderr)
        sys.exit(2)
    src = Path(sys.argv[1])
    msg = parse_message(src.read_bytes())
    sys.stdout.write(render_message(msg, src))


if __name__ == "__main__":
    main()
