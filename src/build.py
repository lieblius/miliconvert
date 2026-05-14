#!/usr/bin/env python3
"""Build the miliconvert documentation site.

Walks the input tree under miliconvert/, renders every reference HTML page
through the appropriate renderer, and emits a top-level index that organizes
them hierarchically by document family.

Layout:

    miliconvert/                input — original Word/baseline HTML pages
    src/                        build code (this file + renderers)
    src/templates/page.css      shared stylesheet source

    sets/                       output: bl13/2_Sets/*.html       (Word)
    messages/                   output: bl13/1_Messages/*.html   (Word)
    ffirn/                      output: bl13/3_FFIRN/*.html      (Word)
    legacy-sets/<version>/      output: sets/html/<version>/*.htm
    legacy-fields/<version>/    output: fields/html/<version>/*.htm
    legacy-messages/<bucket>/   output: one-off baseline.css message pages
    styles.css                  output: shared stylesheet
    index.html                  output: hierarchical collapsible TOC

Run: python3 src/build.py
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from render_set import parse_document as parse_set, render_html as render_set_html  # noqa: E402
from render_message import parse_message, render_message  # noqa: E402
from render_ffirn import parse_ffirn, render_ffirn  # noqa: E402
from render_legacy import parse_legacy, render_legacy  # noqa: E402
from xrefs import rewrite_xrefs  # noqa: E402
from coverage_check import check as coverage_check  # noqa: E402


# ---------------------------------------------------------------------------
# Featured documents on the index.
# ---------------------------------------------------------------------------
FEATURED: list[tuple[str, str, str]] = [
    (
        "ATO 1.0",
        "Air Tasking Order",
        "miliconvert/format-docs/trunk/bl13/1_Messages/ATO 1.0.html",
    ),
    (
        "ACO 1.0",
        "Airspace Control Order",
        "miliconvert/format-docs/trunk/bl13/1_Messages/ACO 1.0.html",
    ),
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def slug(name: str) -> str:
    """Turn 'AMSNDAT 1.0.html' into 'AMSNDAT-1.0'."""
    stem = Path(name).stem
    return re.sub(r"\s+", "-", stem.strip())


def url_for_original(rel_path: str) -> str:
    return quote(rel_path.replace(os.sep, "/"), safe="/")


def all_html_under(root: Path) -> list[Path]:
    return sorted(
        p for p in root.rglob("*")
        if p.is_file() and p.suffix.lower() in (".html", ".htm")
    )


# ---------------------------------------------------------------------------
# Pipeline output records
# ---------------------------------------------------------------------------

@dataclass
class Rendered:
    kind: str           # "Set", "Message", "FFIRN", "Legacy Set", "Legacy Field", "Legacy Message"
    identifier: str
    name: str
    out_rel: str        # 'sets/AMSNDAT-1.0.html'
    source_rel: str     # 'miliconvert/format-docs/.../AMSNDAT 1.0.html'
    bucket: str = ""    # e.g. 'b12' for legacy versioned dirs
    # Optional per-page payload used to build the cascading tree at the top
    # of the index. Sets carry their wire fields plus a deeper field-block
    # breakdown (each field with its sub-fields). Messages carry their
    # composition rows.
    wire_fields: list = field(default_factory=list)
    composition: list = field(default_factory=list)
    field_blocks: list = field(default_factory=list)
    segments: list = field(default_factory=list)  # tree of message segments

    @property
    def search_key(self) -> str:
        return f"{self.identifier} {self.name} {self.source_rel}".lower()


# ---------------------------------------------------------------------------
# Word-format renderers (bl13)
# ---------------------------------------------------------------------------

def render_sets(out_dir: Path, set_slug_map: dict[str, str]) -> list[Rendered]:
    src_dir = ROOT / "miliconvert/format-docs/trunk/bl13/2_Sets"
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[Rendered] = []
    if not src_dir.exists():
        return rendered
    for src in all_html_under(src_dir):
        try:
            doc = parse_set(src.read_bytes())
            if not doc.identifier:
                continue
            out_name = f"{slug(src.name)}.html"
            source_rel = src.relative_to(ROOT).as_posix()
            page = render_set_html(
                doc, src,
                stylesheet_href="../styles.css",
                index_href="../index.html",
                original_href="../" + url_for_original(source_rel),
            )
            page = rewrite_xrefs(page, up="../")
            (out_dir / out_name).write_text(page, encoding="utf-8")
            # Build a deep field breakdown by joining the wire-format row
            # (which carries M/O/C + length) with the field-detail table
            # (which carries the sub-fields like 1A/1B/2A).
            field_blocks = []
            for idx, fld in enumerate(doc.fields, 1):
                wf = doc.wire_fields[idx - 1] if idx - 1 < len(doc.wire_fields) else None
                field_blocks.append({
                    "num": fld.num,
                    "name": fld.name,
                    "summary": fld.summary,
                    "use": (wf.use if wf else ""),
                    "length": (wf.length if wf else ""),
                    "sub_fields": [
                        {
                            "sub_id": s.sub_id,
                            "name": s.name,
                            "code": s.code,
                            "description_html": s.description_html,
                        }
                        for s in fld.sub_fields
                    ],
                })
            rendered.append(Rendered(
                kind="Set",
                identifier=doc.identifier,
                name=doc.name,
                out_rel=f"sets/{out_name}",
                source_rel=source_rel,
                wire_fields=[
                    {"name": w.name, "use": w.use, "length": w.length}
                    for w in doc.wire_fields
                ],
                field_blocks=field_blocks,
            ))
            set_slug_map[doc.identifier] = out_name
        except Exception as e:
            print(f"  ! sets/{src.name}: {e}", file=sys.stderr)
    return rendered


def render_messages(out_dir: Path, set_slug_map: dict[str, str]) -> list[Rendered]:
    src_dir = ROOT / "miliconvert/format-docs/trunk/bl13/1_Messages"
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[Rendered] = []
    if not src_dir.exists():
        return rendered
    for src in all_html_under(src_dir):
        try:
            msg = parse_message(src.read_bytes())
            if not msg.identifier:
                continue
            out_name = f"{slug(src.name)}.html"
            source_rel = src.relative_to(ROOT).as_posix()
            page = render_message(
                msg, src,
                stylesheet_href="../styles.css",
                index_href="../index.html",
                original_href="../" + url_for_original(source_rel),
                set_slug_map=set_slug_map,
            )
            page = rewrite_xrefs(page, up="../")
            (out_dir / out_name).write_text(page, encoding="utf-8")
            def ser_row(c):
                return {
                    "setid": c.setid, "name": c.name,
                    "alt": c.alt, "rpt": c.rpt, "occ": c.occ,
                    "seg": c.seg, "seq": c.seq,
                }

            def ser_seg(seg):
                return {
                    "path": seg.path, "name": seg.name,
                    "modality": seg.modality, "cardinality": seg.cardinality,
                    "sets": [ser_row(x) for x in seg.sets],
                    "children": [ser_seg(c) for c in seg.children],
                }

            rendered.append(Rendered(
                kind="Message",
                identifier=msg.identifier,
                name=msg.name,
                out_rel=f"messages/{out_name}",
                source_rel=source_rel,
                composition=[ser_row(c) for c in msg.composition],
                segments=[ser_seg(s) for s in msg.segments],
            ))
        except Exception as e:
            print(f"  ! messages/{src.name}: {e}", file=sys.stderr)
    return rendered


def render_ffirns(out_dir: Path) -> list[Rendered]:
    src_dir = ROOT / "miliconvert/format-docs/trunk/bl13/3_FFIRN"
    out_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[Rendered] = []
    if not src_dir.exists():
        return rendered
    errors = 0
    for src in all_html_under(src_dir):
        try:
            ff = parse_ffirn(src.read_bytes())
            if not ff.identifier:
                continue
            out_name = f"{slug(src.name)}.html"
            source_rel = src.relative_to(ROOT).as_posix()
            page = render_ffirn(
                ff, src,
                stylesheet_href="../styles.css",
                index_href="../index.html",
                original_href="../" + url_for_original(source_rel),
            )
            page = rewrite_xrefs(page, up="../")
            (out_dir / out_name).write_text(page, encoding="utf-8")
            rendered.append(Rendered(
                kind="FFIRN",
                identifier=ff.identifier,
                name=ff.name,
                out_rel=f"ffirn/{out_name}",
                source_rel=source_rel,
            ))
        except Exception as e:
            errors += 1
            if errors <= 5:
                print(f"  ! ffirn/{src.name}: {type(e).__name__}: {e}", file=sys.stderr)
    if errors:
        print(f"  ! {errors} FFIRN pages failed to render", file=sys.stderr)
    return rendered


# ---------------------------------------------------------------------------
# Legacy baseline.css renderer
# ---------------------------------------------------------------------------

LEGACY_SETS_BASE = ROOT / "miliconvert/format-docs/trunk/sets/html"
LEGACY_FIELDS_BASE = ROOT / "miliconvert/format-docs/trunk/fields/html"
LEGACY_STANDALONE_DIRS = [
    "air_control_order", "air_tasking_order", "eni_sit_rep",
    "intelligence_summary", "locator", "nav_sit_rep", "nav_sit_sum",
    "own_sit_rep",
]


def _render_one_legacy(src: Path, out_root: Path, bucket: str, depth_to_index: int) -> Rendered | None:
    try:
        doc = parse_legacy(src.read_bytes())
        if not doc.identifier:
            doc.identifier = src.stem.upper()
        out_name = f"{slug(src.name)}.html"
        if bucket:
            out_path = out_root / bucket / out_name
            out_rel = f"{out_root.name}/{bucket}/{out_name}"
        else:
            out_path = out_root / out_name
            out_rel = f"{out_root.name}/{out_name}"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        source_rel = src.relative_to(ROOT).as_posix()

        # Build the relative paths for this output's depth.
        up = "../" * depth_to_index
        page = render_legacy(
            doc, src,
            stylesheet_href=f"{up}styles.css",
            index_href=f"{up}index.html",
            original_href=f"{up}" + url_for_original(source_rel),
        )
        page = rewrite_xrefs(page, up=up)
        out_path.write_text(page, encoding="utf-8")
        return Rendered(
            kind=f"Legacy {doc.kind}",
            identifier=doc.identifier,
            name=doc.name,
            out_rel=out_rel,
            source_rel=source_rel,
            bucket=bucket,
        )
    except Exception as e:
        print(f"  ! legacy/{src.name}: {e}", file=sys.stderr)
        return None


def render_legacy_sets() -> list[Rendered]:
    out_root = ROOT / "legacy-sets"
    rendered: list[Rendered] = []
    if not LEGACY_SETS_BASE.exists():
        return rendered
    for version_dir in sorted(p for p in LEGACY_SETS_BASE.iterdir() if p.is_dir()):
        bucket = version_dir.name
        for src in sorted(all_html_under(version_dir)):
            r = _render_one_legacy(src, out_root, bucket, depth_to_index=2)
            if r:
                rendered.append(r)
    return rendered


def render_legacy_fields() -> list[Rendered]:
    out_root = ROOT / "legacy-fields"
    rendered: list[Rendered] = []
    if not LEGACY_FIELDS_BASE.exists():
        return rendered
    for version_dir in sorted(p for p in LEGACY_FIELDS_BASE.iterdir() if p.is_dir()):
        bucket = version_dir.name
        for src in sorted(all_html_under(version_dir)):
            r = _render_one_legacy(src, out_root, bucket, depth_to_index=2)
            if r:
                rendered.append(r)
    return rendered


def render_legacy_standalones() -> list[Rendered]:
    out_root = ROOT / "legacy-messages"
    rendered: list[Rendered] = []
    base = ROOT / "miliconvert/format-docs/trunk"
    for name in LEGACY_STANDALONE_DIRS:
        d = base / name
        if not d.exists():
            continue
        for src in all_html_under(d):
            r = _render_one_legacy(src, out_root, name, depth_to_index=2)
            if r:
                rendered.append(r)
    return rendered


# ---------------------------------------------------------------------------
# Stylesheet
# ---------------------------------------------------------------------------

def write_stylesheet() -> None:
    src = ROOT / "src/templates/page.css"
    out = ROOT / "styles.css"
    out.write_text(src.read_text() + "\n" + INDEX_CSS_EXTRA, encoding="utf-8")


INDEX_CSS_EXTRA = """
/* ---------- index ---------- */
.index-mast { margin-bottom: 2.5rem; }
.index-mast h1 {
  margin: 0;
  font-family: var(--serif);
  font-size: 2rem;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.index-mast h1 a {
  color: inherit;
  text-decoration: none;
  border-bottom: 1px dotted transparent;
}
.index-mast h1 a:hover {
  border-bottom-color: var(--accent);
  color: var(--accent);
}
.index-mast p.lede {
  margin: 0.4rem 0 0;
  color: var(--muted);
}
.section-block { margin-top: 2.75rem; }
.section-block > h2.section-title {
  margin: 0 0 0.8rem;
  font-family: var(--serif);
  font-size: 0.8rem;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
  font-weight: 600;
}
/* ---------- cascade head + mode toggle ---------- */
.cascade-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 1rem;
  flex-wrap: wrap;
  margin-bottom: 0.8rem;
}
.cascade-head h2 { margin: 0; }
.cascade-controls {
  display: inline-flex;
  align-items: center;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.ctrl-btn {
  font-family: var(--serif);
  font-size: 0.82rem;
  padding: 0.32rem 0.7rem;
  background: var(--paper);
  color: var(--muted);
  border: 1px solid var(--rule);
  border-radius: 5px;
  cursor: pointer;
  letter-spacing: 0.02em;
}
.ctrl-btn:hover {
  background: var(--rule-soft);
  color: var(--ink);
  border-color: var(--accent);
}
.mode-toggle {
  display: inline-flex;
  border: 1px solid var(--rule);
  border-radius: 5px;
  overflow: hidden;
}
.mode-toggle .mode-btn {
  font-family: var(--serif);
  font-size: 0.85rem;
  padding: 0.35rem 0.85rem;
  background: var(--paper);
  color: var(--muted);
  border: 0;
  border-right: 1px solid var(--rule);
  cursor: pointer;
  letter-spacing: 0.02em;
}
.mode-toggle .mode-btn:last-child { border-right: 0; }
.mode-toggle .mode-btn[aria-pressed="true"] {
  background: var(--accent-soft);
  color: var(--accent);
  font-weight: 600;
}
.mode-toggle .mode-btn:hover:not([aria-pressed="true"]) {
  background: var(--rule-soft);
  color: var(--ink);
}

/* Visibility — only the active view is rendered. */
.cascade-all-view { display: none; }
.cascade-filtered-view { display: none; }
body.mode-all .cascade-all-view { display: block; }
body.mode-filtered .cascade-filtered-view { display: block; }

/* ---------- cascade ---------- */
.cascade { border-top: 1px solid var(--rule); }
.cascade details { border-bottom: 1px solid var(--rule-soft); }
.cascade details > summary {
  list-style: none;
  cursor: pointer;
  padding: 0.45rem 0;
  display: flex;
  align-items: baseline;
  gap: 0.7rem;
  color: var(--ink);
}
.cascade details > summary::-webkit-details-marker { display: none; }
.cascade details > summary::before {
  content: "›";
  display: inline-block;
  width: 0.8rem;
  color: var(--muted);
  transform: translateY(-1px);
  transition: transform 120ms ease;
  font-family: var(--mono);
}
.cascade details[open] > summary::before {
  transform: rotate(90deg) translateX(-1px);
}
.cascade .cascade-id {
  font-family: var(--mono);
  font-weight: 600;
  font-size: 0.95rem;
  min-width: 7rem;
}
.cascade-msg > summary .cascade-id { font-size: 1.05rem; }
.cascade .cascade-name { flex: 1 1 auto; color: var(--ink); font-size: 0.95rem; }
.cascade .cascade-meta {
  color: var(--muted);
  font-size: 0.82rem;
  letter-spacing: 0.04em;
  font-family: var(--mono);
}
.cascade .cascade-open {
  color: var(--accent);
  text-decoration: none;
  font-size: 0.78rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  padding: 0.1rem 0.4rem;
  border: 1px solid var(--rule);
  border-radius: 3px;
}
.cascade .cascade-open:hover {
  background: var(--accent-soft);
  border-color: var(--accent);
}

.cascade-msg-body { padding: 0.2rem 0 0.6rem 1.2rem; }
.cascade-segment-body { padding: 0.1rem 0 0.4rem 1.2rem; }

/* Set rows are flat clickable links — no inline drill-down. */
.cascade-set {
  display: flex;
  align-items: baseline;
  gap: 0.7rem;
  padding: 0.32rem 0;
  text-decoration: none;
  color: var(--ink);
  border-bottom: 1px solid var(--rule-soft);
}
.cascade-set:last-child { border-bottom: 0; }
.cascade-set:hover { background: var(--accent-soft); color: var(--ink); }
.cascade-set:hover .cascade-id { color: var(--accent); }
.cascade-set.unlinked { color: var(--muted); cursor: default; }
.cascade-set.unlinked:hover { background: transparent; }

/* Segment level (between message and set). */
.cascade-segment > summary {
  padding: 0.4rem 0;
  display: flex;
  align-items: baseline;
  gap: 0.6rem;
}
.cascade-segment > summary .cascade-path {
  font-family: var(--mono);
  color: var(--muted);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
  min-width: 5rem;
}
.cascade-segment > summary .cascade-name {
  font-weight: 600;
  color: var(--ink);
}
.cascade-segment[data-depth="0"] > summary .cascade-name { font-size: 1rem; }
.cascade-segment > summary .cascade-modality {
  font-family: var(--mono);
  font-size: 0.72rem;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  color: var(--muted);
  white-space: nowrap;
}
.cascade-segment > summary .cascade-meta {
  margin-left: auto;
  color: var(--muted);
  font-size: 0.82rem;
  font-family: var(--mono);
}

.cascade-empty {
  margin: 0;
  color: var(--muted);
  font-size: 0.88rem;
  padding: 0.3rem 0;
}

.filter-row {
  margin-top: 2rem;
  display: flex;
  gap: 0.9rem;
  align-items: baseline;
  flex-wrap: wrap;
}
.filter-row input {
  flex: 1 1 18rem;
  font-family: var(--serif);
  font-size: 1rem;
  padding: 0.55rem 0.75rem;
  border: 1px solid var(--rule);
  border-radius: 5px;
  background: var(--paper);
  color: var(--ink);
}
.filter-row input:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.filter-status { margin: 0; color: var(--muted); font-size: 0.9rem; min-height: 1.2em; }

/* Collapsible groups */
details.group {
  border-top: 1px solid var(--rule-soft);
}
details.group[data-depth="0"] { border-top: 1px solid var(--rule); }
details.group > summary {
  list-style: none;
  cursor: pointer;
  padding: 0.55rem 0;
  display: flex;
  align-items: baseline;
  gap: 0.75rem;
  color: var(--ink);
  font-weight: 500;
}
details.group > summary::-webkit-details-marker { display: none; }
details.group > summary::before {
  content: "›";
  display: inline-block;
  width: 0.8rem;
  color: var(--muted);
  transform: translateY(-1px);
  transition: transform 120ms ease;
  font-family: var(--mono);
}
details.group[open] > summary::before {
  transform: rotate(90deg) translateX(-1px);
}
details.group > summary:hover { color: var(--accent); }
details.group .group-name { font-weight: 500; }
details.group[data-depth="0"] > summary .group-name {
  font-size: 1.05rem;
  font-weight: 600;
}
details.group .group-count {
  margin-left: auto;
  color: var(--muted);
  font-size: 0.85rem;
  font-variant-numeric: tabular-nums;
}
details.group .group-body {
  padding: 0.1rem 0 0.6rem 1.2rem;
}

.entry-list { margin: 0; padding: 0; list-style: none; }
.entry-list li {
  padding: 0.25rem 0;
  display: flex;
  align-items: baseline;
  gap: 0.8rem;
}
.entry-list li .name {
  flex: 0 0 auto;
  min-width: 7rem;
  font-family: var(--mono);
  font-size: 0.93rem;
}
.entry-list li .name a { color: var(--ink); text-decoration: none; }
.entry-list li .name a:hover { color: var(--accent); }
.entry-list li .sub-name {
  flex: 1 1 auto;
  color: var(--muted);
  font-size: 0.93rem;
}
.entry-list li.match { background: var(--accent-soft); border-radius: 4px; }

.colophon-index {
  margin-top: 4rem;
  padding-top: 1.5rem;
  border-top: 1px solid var(--rule);
  color: var(--muted);
  font-size: 0.88rem;
}
.colophon-index code {
  font-family: var(--mono);
  font-size: 0.88em;
  background: var(--accent-soft);
  padding: 0.05em 0.3em;
  border-radius: 3px;
  color: var(--ink);
}
.hidden { display: none !important; }
"""


# ---------------------------------------------------------------------------
# Hierarchical index
# ---------------------------------------------------------------------------

MODE_TOGGLE_HTML = """
<div class="mode-toggle" role="tablist" aria-label="Cascade mode">
  <button type="button" class="mode-btn" data-mode="filtered" aria-pressed="true">Filtered</button>
  <button type="button" class="mode-btn" data-mode="all" aria-pressed="false">Show all</button>
</div>
""".strip()


INDEX_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>miliconvert documentation</title>
<link rel="stylesheet" href="styles.css">
</head>
<body class="{default_mode_class}">
<main class="page">

  <header class="index-mast">
    <h1><a href="https://github.com/lieblius/miliconvert">miliconvert</a></h1>
  </header>

  <section class="section-block">
    <div class="cascade-head">
      <h2 class="section-title">Air operations messages</h2>
      <div class="cascade-controls">
        <button type="button" class="ctrl-btn" data-action="expand-all">Expand all</button>
        <button type="button" class="ctrl-btn" data-action="collapse-all">Collapse all</button>
        {mode_toggle}
      </div>
    </div>
    {cascade_filtered_block}
    <div class="cascade cascade-all-view">
{cascade_all}
    </div>
  </section>

  <section class="section-block">
    <h2 class="section-title">Filter</h2>
    <div class="filter-row">
      <input id="q" type="search" placeholder="Filter by identifier or name..." autocomplete="off" spellcheck="false">
      <p id="q-status" class="filter-status" aria-live="polite"></p>
    </div>
  </section>

  <section class="section-block">
    <h2 class="section-title">Library</h2>
{library}
  </section>

</main>

<script>
(function() {{
  // Mode toggle (Filtered / Show all).
  const modeBtns = Array.from(document.querySelectorAll('.mode-btn'));
  function setMode(mode) {{
    document.body.classList.remove('mode-filtered', 'mode-all');
    document.body.classList.add('mode-' + mode);
    modeBtns.forEach(b => {{
      const pressed = b.dataset.mode === mode;
      b.setAttribute('aria-pressed', pressed ? 'true' : 'false');
    }});
  }}
  modeBtns.forEach(b => b.addEventListener('click', () => setMode(b.dataset.mode)));

  // Expand-all / Collapse-all in the cascade section. Operates only on
  // the currently visible cascade view so the hidden view isn't disturbed.
  function activeCascade() {{
    return document.querySelector(
      document.body.classList.contains('mode-filtered')
        ? '.cascade-filtered-view'
        : '.cascade-all-view'
    );
  }}
  document.querySelectorAll('.ctrl-btn').forEach(b => b.addEventListener('click', () => {{
    const root = activeCascade();
    if (!root) return;
    const open = b.dataset.action === 'expand-all';
    root.querySelectorAll('details').forEach(d => {{ d.open = open; }});
  }}));
}})();

(function() {{
  const q = document.getElementById('q');
  const status = document.getElementById('q-status');
  if (!q) return;

  const entries = Array.from(document.querySelectorAll('.entry-list li'));
  const libDetails = Array.from(document.querySelectorAll('details.group'));
  const cascadeItems = Array.from(document.querySelectorAll(
    '.cascade-msg, .cascade-segment, .cascade-set'
  ));
  const cascadeContainers = Array.from(document.querySelectorAll(
    '.cascade-msg, .cascade-segment'
  ));
  const defaultOpenLib = new Set(libDetails.filter(d => d.open));
  const defaultOpenCasc = new Set(cascadeContainers.filter(d => d.open));

  // Stop clicks on the per-item "open" link from toggling its <details>.
  document.querySelectorAll('a.cascade-open').forEach(a => {{
    a.addEventListener('click', e => e.stopPropagation());
  }});

  function reset() {{
    entries.forEach(li => li.classList.remove('hidden'));
    libDetails.forEach(d => {{
      d.classList.remove('hidden');
      d.open = defaultOpenLib.has(d);
    }});
    cascadeItems.forEach(el => el.classList.remove('hidden'));
    cascadeContainers.forEach(d => {{
      if (d.tagName === 'DETAILS') d.open = defaultOpenCasc.has(d);
    }});
    status.textContent = '';
  }}

  function apply(needle) {{
    needle = needle.trim().toLowerCase();
    if (!needle) {{ reset(); return; }}
    let n = 0;

    // Library entries.
    entries.forEach(li => {{
      const hit = li.dataset.search.includes(needle);
      li.classList.toggle('hidden', !hit);
      if (hit) n++;
    }});
    libDetails.forEach(d => {{
      const any = d.querySelector('.entry-list li:not(.hidden)') !== null;
      d.classList.toggle('hidden', !any);
      d.open = any;
    }});

    // Cascade items (messages, segments, sets). Sets are the leaves.
    cascadeItems.forEach(el => {{
      const key = el.dataset.search || '';
      const hit = key.includes(needle);
      el.classList.toggle('hidden', !hit);
      if (hit && el.classList.contains('cascade-set')) n++;
    }});
    // A container stays visible if any descendant survives or the
    // container itself matches. Walk deepest-first.
    [...cascadeContainers].reverse().forEach(d => {{
      const anyChild = d.querySelector(
        '.cascade-segment:not(.hidden), .cascade-set:not(.hidden)'
      );
      const selfHit = (d.dataset.search || '').includes(needle);
      const visible = !!anyChild || selfHit;
      d.classList.toggle('hidden', !visible);
      if (d.tagName === 'DETAILS') d.open = visible;
    }});

    status.textContent = n + ' match' + (n === 1 ? '' : 'es');
  }}

  let t;
  q.addEventListener('input', () => {{
    clearTimeout(t);
    t = setTimeout(() => apply(q.value), 60);
  }});
  q.addEventListener('keydown', e => {{
    if (e.key === 'Escape') {{ q.value = ''; reset(); }}
  }});
}})();
</script>
</body>
</html>
"""


def entry_li(r: Rendered) -> str:
    """One <li> for a single rendered document."""
    return (
        f'<li data-search="{html.escape(r.search_key, quote=True)}">'
        f'<span class="name"><a href="{html.escape(r.out_rel, quote=True)}">{html.escape(r.identifier)}</a></span>'
        f'<span class="sub-name">{html.escape(r.name)}</span>'
        "</li>"
    )


def group(
    name: str,
    items: list[Rendered],
    *,
    depth: int = 0,
    sub_groups: list[tuple[str, list[Rendered]]] | None = None,
) -> str:
    """Render a <details> group. Closed by default."""
    if sub_groups is not None:
        body = "".join(group(sn, sit, depth=depth + 1) for sn, sit in sub_groups if sit)
        count = sum(len(sit) for _, sit in sub_groups)
    else:
        items_sorted = sorted(items, key=lambda r: r.identifier.lower())
        body = '<ul class="entry-list">' + "".join(entry_li(r) for r in items_sorted) + "</ul>"
        count = len(items)
    return (
        f'<details class="group" data-depth="{depth}">'
        '<summary>'
        f'<span class="group-name">{html.escape(name)}</span>'
        f'<span class="group-count">{count:,}</span>'
        '</summary>'
        f'<div class="group-body">{body}</div>'
        "</details>"
    )


def build_library_html(
    messages: list[Rendered],
    sets: list[Rendered],
    ffirns: list[Rendered],
    legacy_sets: list[Rendered],
    legacy_fields: list[Rendered],
    legacy_messages: list[Rendered],
) -> str:
    """One top-level <details> per family; when expanded, the full list of
    that family's entries is rendered inline (no alphabetical sub-buckets)."""
    blocks: list[str] = []

    def add(label: str, items: list[Rendered]) -> None:
        if not items:
            return
        blocks.append(group(label, items, depth=0))

    add("Messages", messages)
    add("Sets", sets)
    add("Field Identifier References (FFIRN)", ffirns)
    add("Legacy Messages", legacy_messages)
    add("Legacy Sets", legacy_sets)
    add("Legacy Fields", legacy_fields)
    return "".join(blocks)


CHIP_CLASS = {"M": "chip chip-m", "O": "chip chip-o", "C": "chip chip-c"}


def _chip(use: str) -> str:
    if not use:
        return ""
    cls = CHIP_CLASS.get(use, "chip chip-o")
    return f'<span class="{cls}">{html.escape(use)}</span>'


def _render_subfield(sub: dict, search_key: str) -> str:
    """A leaf entry: <li> showing the sub-field id, name, code chip, and prose."""
    sub_id = sub.get("sub_id") or ""
    sname = sub.get("name") or ""
    code = sub.get("code") or ""
    desc = sub.get("description_html") or ""
    code_html = (
        f' <span class="cf-code">{html.escape(code)}</span>' if code else ""
    )
    return (
        f'<li class="cascade-sub" data-search="{html.escape(search_key, quote=True)}">'
        f'<span class="cs-id">{html.escape(sub_id)}</span>'
        f'<span class="cs-body">'
        f'<span class="cs-name">{html.escape(sname)}{code_html}</span>'
        f'<span class="cs-desc">{desc}</span>'
        f'</span>'
        f'</li>'
    )


def _render_field_block(fb: dict, set_id: str) -> str:
    """A field is a <details> whose body lists its sub-fields. If a field has
    no sub-fields it's rendered as a leaf row."""
    num = fb.get("num")
    fname = fb.get("name") or ""
    use = fb.get("use") or ""
    length = fb.get("length") or ""
    summary_text = fb.get("summary") or ""
    subs = fb.get("sub_fields") or []
    search_key = f"{set_id} {num} {fname} {summary_text}".lower()

    head = (
        '<summary>'
        f'<span class="cf-num">{num}</span>'
        f'<span class="cf-name">{html.escape(fname)}</span>'
        f'<span class="cf-meta">{_chip(use)} <span class="cf-len">{html.escape(length)}</span></span>'
        '</summary>'
    )
    body_parts: list[str] = []
    if summary_text:
        body_parts.append(f'<p class="cf-summary">{html.escape(summary_text)}</p>')
    if subs:
        body_parts.append(
            '<ul class="cascade-subs">'
            + "".join(_render_subfield(s, search_key + " " + (s.get("name") or "")) for s in subs)
            + '</ul>'
        )
    return (
        f'<details class="cascade-field" data-search="{html.escape(search_key, quote=True)}">'
        f'{head}'
        f'<div class="cf-body">{"".join(body_parts)}</div>'
        f'</details>'
    )


def _render_set_node(row: dict, by_set: dict[str, Rendered]) -> str:
    """A SETID row inside a segment or outer composition. Renders as a flat
    clickable link to the standalone set page — no inline drill-down into
    fields. The set's own page handles fields/sub-fields."""
    setid = row.get("setid") or ""
    set_name = row.get("name") or ""
    alt = row.get("alt") or ""
    occ = row.get("occ") or ""
    rpt = row.get("rpt") or ""
    seg = row.get("seg") or ""
    set_rec = by_set.get(setid)
    meta_bits = " ".join(filter(None, [seg, alt, rpt, occ]))
    search = (setid + " " + set_name).lower()

    inner = (
        f'<span class="cascade-id">{html.escape(setid)}</span>'
        f'<span class="cascade-name">{html.escape(set_name)}</span>'
        f'<span class="cascade-meta">{html.escape(meta_bits)}</span>'
    )

    if set_rec is None:
        # Unlinked entry — we couldn't find a rendered page for this setid.
        return (
            f'<div class="cascade-set unlinked" data-search="{html.escape(search, quote=True)}">'
            f'{inner}'
            '</div>'
        )
    return (
        f'<a class="cascade-set" href="{html.escape(set_rec.out_rel, quote=True)}" '
        f'data-search="{html.escape(search, quote=True)}">'
        f'{inner}'
        '</a>'
    )


def _render_segment_node(seg: dict, by_set: dict[str, Rendered], depth: int) -> str:
    """A message segment: own <details>, contains its sets (each is itself a
    <details>) and its child segments (recursive)."""
    path = seg.get("path") or ""
    name = seg.get("name") or ""
    modality = seg.get("modality") or ""
    cardinality = seg.get("cardinality") or ""
    sets = seg.get("sets") or []
    children = seg.get("children") or []

    inner_parts: list[str] = []
    if sets:
        inner_parts.extend(_render_set_node(s, by_set) for s in sets)
    if children:
        inner_parts.extend(
            _render_segment_node(ch, by_set, depth + 1) for ch in children
        )
    body = "".join(inner_parts) or '<p class="cascade-empty">Empty segment.</p>'

    search = (path + " " + name + " " + modality).lower()

    return (
        '<details class="cascade-segment" data-depth="'
        f'{depth}" data-search="{html.escape(search, quote=True)}">'
        '<summary>'
        f'<span class="cascade-path">[{html.escape(path)}]</span>'
        f'<span class="cascade-name">{html.escape(name)}</span>'
        f'<span class="cascade-modality">{html.escape(modality)}</span>'
        f'<span class="cascade-meta">{html.escape(cardinality)}</span>'
        '</summary>'
        f'<div class="cascade-segment-body">{body}</div>'
        '</details>'
    )


def build_message_cascade(
    featured_ids: list[str],
    messages: list[Rendered],
    sets: list[Rendered],
) -> str:
    """Render each featured message as the full operational hierarchy:
        Message → outer header sets + segment tree (segments → segments → … → sets → fields → sub-fields)
    Every level is its own <details>; all collapsed by default."""
    by_msg = {m.identifier: m for m in messages}
    by_set = {s.identifier: s for s in sets}
    out: list[str] = []

    for ident in featured_ids:
        m = by_msg.get(ident)
        if m is None:
            continue

        body_parts: list[str] = []

        # Outer composition (header-level sets that aren't inside any segment).
        if m.composition:
            header_sets = "".join(_render_set_node(r, by_set) for r in m.composition)
            body_parts.append(
                '<details class="cascade-segment" data-depth="0" '
                'data-search="header outer">'
                '<summary>'
                '<span class="cascade-path">[outer]</span>'
                f'<span class="cascade-name">Message header sets</span>'
                f'<span class="cascade-meta">{len(m.composition)} sets</span>'
                '</summary>'
                f'<div class="cascade-segment-body">{header_sets}</div>'
                '</details>'
            )

        # The segment tree.
        for seg in m.segments:
            body_parts.append(_render_segment_node(seg, by_set, depth=0))

        out.append(
            f'<details class="cascade-msg" data-search="'
            f'{html.escape((m.identifier + " " + m.name).lower(), quote=True)}">'
            '<summary>'
            f'<span class="cascade-id">{html.escape(m.identifier)}</span>'
            f'<span class="cascade-name">{html.escape(m.name)}</span>'
            f' <a class="cascade-open" href="{html.escape(m.out_rel, quote=True)}">open</a>'
            '</summary>'
            f'<div class="cascade-msg-body">{"".join(body_parts)}</div>'
            "</details>"
        )
    return "".join(out)


FEATURED_MESSAGE_IDS: list[str] = ["ATO", "ACO"]


def _normalize_setid(setid: str) -> str:
    """Strip leading digit-version prefixes so '9PKGDAT' matches 'PKGDAT'."""
    return re.sub(r"^\d+", "", setid or "").upper()


def load_filter_data() -> dict | None:
    """Load the parser implemented-set data for the Filtered cascade.

    Returns {
        "by_message": {MESSAGE_ID -> set of allowed normalized SETIDs},
        "tabular": set of normalized SETIDs the parser models as tabular,
    } or None if the data file isn't present."""
    data_file = ROOT / "data/implemented_sets.json"
    if not data_file.exists():
        return None
    try:
        data = json.loads(data_file.read_text())
    except Exception:
        return None
    by_message_raw = data.get("by_message")
    if not isinstance(by_message_raw, dict):
        return None
    by_message: dict[str, set[str]] = {}
    for key, ids in by_message_raw.items():
        bucket: set[str] = set()
        for s in ids or []:
            bucket.add(s.upper())
            bucket.add(_normalize_setid(s))
        by_message[key.upper()] = bucket
    tabular: set[str] = set()
    for s in data.get("tabular") or []:
        tabular.add(s.upper())
        tabular.add(_normalize_setid(s))
    return {"by_message": by_message, "tabular": tabular}


def compute_diverging_setids(
    tabular_parser_ids: set[str],
    sets_dir: Path,
) -> set[str]:
    """Identify parser-tabular setids whose bl13 source page lacks a
    REPEATABLE marker — the rendered page wouldn't reflect the parser's
    tabular model, so we exclude them from the Filtered cascade. Returns
    the normalized SETIDs to exclude."""
    diverging: set[str] = set()
    if not sets_dir.exists():
        return diverging
    # Pre-scan: which normalized SETIDs do have REPEATABLE in bl13?
    has_repeatable: set[str] = set()
    for src in sets_dir.glob("*.html"):
        stem = src.stem  # e.g. "AMSNDAT 1.0"
        ident = stem.split()[0].upper() if stem else ""
        if not ident:
            continue
        try:
            text = src.read_bytes().decode("windows-1252", errors="ignore")
        except Exception:
            continue
        if "REPEATABLE" in text:
            has_repeatable.add(ident)
            has_repeatable.add(_normalize_setid(ident))
    for sid in tabular_parser_ids:
        if sid not in has_repeatable:
            diverging.add(sid)
    return diverging


def allowed_for_message(
    msg_id: str,
    filter_map: dict[str, set[str]],
    diverging: set[str] | None = None,
) -> set[str]:
    """Allowed SETIDs for the message: per-message bucket + the global pool,
    minus any SETIDs the parser would model differently from the bl13 doc
    (the `diverging` set)."""
    out: set[str] = set()
    out.update(filter_map.get(msg_id.upper(), set()))
    out.update(filter_map.get("_GLOBAL_", set()))
    if diverging:
        out -= diverging
    return out


def _setid_allowed(setid: str, allowed: set[str]) -> bool:
    if not setid:
        return False
    upper = setid.upper()
    return upper in allowed or _normalize_setid(setid) in allowed


def _dedupe_by_setid(rows: list[dict]) -> list[dict]:
    """Keep the first occurrence of each SETID. Some sets (notably GENTEXT)
    appear many times in the composition with different role names —
    showing each one separately in the filtered view is just noise since
    they all link to the same set page."""
    seen: set[str] = set()
    out: list[dict] = []
    for r in rows:
        key = (r.get("setid") or "").upper()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _filter_segment(seg: dict, allowed: set[str]) -> dict | None:
    """Recursively filter a segment dict: keep only sets in `allowed` and
    only child segments whose subtree still has at least one survivor.
    Returns None if the whole subtree is empty after filtering."""
    surviving_sets = _dedupe_by_setid([
        r for r in (seg.get("sets") or [])
        if _setid_allowed(r.get("setid") or "", allowed)
    ])
    surviving_children: list[dict] = []
    for child in (seg.get("children") or []):
        sub = _filter_segment(child, allowed)
        if sub is not None:
            surviving_children.append(sub)
    if not surviving_sets and not surviving_children:
        return None
    return {
        "path": seg.get("path") or "",
        "name": seg.get("name") or "",
        "modality": seg.get("modality") or "",
        "cardinality": seg.get("cardinality") or "",
        "sets": surviving_sets,
        "children": surviving_children,
    }


def _render_filtered_segment_node(
    seg: dict, by_set: dict[str, Rendered], depth: int,
) -> str:
    sets = seg.get("sets") or []
    children = seg.get("children") or []
    inner_parts: list[str] = []
    inner_parts.extend(_render_set_node(s, by_set) for s in sets)
    inner_parts.extend(
        _render_filtered_segment_node(c, by_set, depth + 1) for c in children
    )
    body = "".join(inner_parts) or '<p class="cascade-empty">Empty.</p>'

    path = seg.get("path") or ""
    name = seg.get("name") or ""
    modality = seg.get("modality") or ""
    cardinality = seg.get("cardinality") or ""
    search = (path + " " + name + " " + modality).lower()

    return (
        '<details class="cascade-segment" data-depth="'
        f'{depth}" data-search="{html.escape(search, quote=True)}">'
        '<summary>'
        f'<span class="cascade-path">[{html.escape(path)}]</span>'
        f'<span class="cascade-name">{html.escape(name)}</span>'
        f'<span class="cascade-modality">{html.escape(modality)}</span>'
        f'<span class="cascade-meta">{html.escape(cardinality)}</span>'
        '</summary>'
        f'<div class="cascade-segment-body">{body}</div>'
        '</details>'
    )


def _legacy_set_lookup(legacy_sets: list[Rendered]) -> dict[str, Rendered]:
    """Map normalized identifier → best legacy rendered page.
    Preference order: newer bucket (b13 > b12 > b11), then unprefixed filename
    over a leading-digit variant. Used to back-fill parser-implemented sets
    that don't appear in the bl13 composition for a featured message."""
    by_id: dict[str, Rendered] = {}
    rank = {"b13": 3, "b12": 2, "b11": 1}

    def score(r: Rendered) -> tuple[int, int]:
        bucket_score = rank.get(r.bucket, 0)
        # Prefer 'route.html' over '1route.html' when both share the same bucket.
        stem = Path(r.out_rel).stem
        unprefixed = 0 if stem and stem[0].isdigit() else 1
        return (bucket_score, unprefixed)

    for r in legacy_sets:
        key = _normalize_setid(r.identifier)
        if not key:
            continue
        cur = by_id.get(key)
        if cur is None or score(r) > score(cur):
            by_id[key] = r
    return by_id


def _collect_setids_in_message(m: Rendered) -> set[str]:
    """Every SETID used in a message's bl13 composition tree (outer + nested)."""
    out: set[str] = set()
    out.update((r.get("setid") or "").upper() for r in m.composition)

    def walk(seg: dict) -> None:
        out.update((r.get("setid") or "").upper() for r in (seg.get("sets") or []))
        for c in seg.get("children") or []:
            walk(c)

    for s in m.segments:
        walk(s)
    return {s for s in out if s}


def build_filtered_cascade(
    featured_ids: list[str],
    messages: list[Rendered],
    sets: list[Rendered],
    filter_map: dict[str, set[str]],
    diverging: set[str],
) -> str:
    """Filtered cascade: same nested segment tree as 'Show all', but with
    only the sets whose SETID is implemented for THIS message in the
    parser (e.g. CIRCLE shows under ACO but not under ATO).  Recursively
    pruned so empty segments disappear."""
    by_msg = {m.identifier: m for m in messages}
    by_set = {s.identifier: s for s in sets}
    out: list[str] = []

    for ident in featured_ids:
        m = by_msg.get(ident)
        if m is None:
            continue

        allowed_ids = allowed_for_message(m.identifier, filter_map, diverging)

        body_parts: list[str] = []

        # Outer header pseudo-segment (the message-level composition rows).
        header_sets = _dedupe_by_setid([
            r for r in m.composition
            if _setid_allowed(r.get("setid") or "", allowed_ids)
        ])
        if header_sets:
            header_html = "".join(_render_set_node(r, by_set) for r in header_sets)
            body_parts.append(
                '<details class="cascade-segment" data-depth="0" '
                'data-search="header outer">'
                '<summary>'
                '<span class="cascade-path">[outer]</span>'
                '<span class="cascade-name">Message header sets</span>'
                f'<span class="cascade-meta">{len(header_sets)} sets</span>'
                '</summary>'
                f'<div class="cascade-segment-body">{header_html}</div>'
                '</details>'
            )

        # Numbered segment tree, recursively filtered.
        filtered_segs: list[dict] = []
        for seg in m.segments:
            sub = _filter_segment(seg, allowed_ids)
            if sub is not None:
                filtered_segs.append(sub)
        for seg in filtered_segs:
            body_parts.append(_render_filtered_segment_node(seg, by_set, depth=0))

        body = "".join(body_parts) or (
            '<p class="cascade-empty">No implemented sets in this message.</p>'
        )

        out.append(
            f'<details class="cascade-msg" data-search="'
            f'{html.escape((m.identifier + " " + m.name).lower(), quote=True)}">'
            '<summary>'
            f'<span class="cascade-id">{html.escape(m.identifier)}</span>'
            f'<span class="cascade-name">{html.escape(m.name)}</span>'
            f' <a class="cascade-open" href="{html.escape(m.out_rel, quote=True)}">open</a>'
            '</summary>'
            f'<div class="cascade-msg-body">{body}</div>'
            "</details>"
        )
    return "".join(out)


def build_index(
    messages: list[Rendered],
    sets: list[Rendered],
    ffirns: list[Rendered],
    legacy_sets: list[Rendered],
    legacy_fields: list[Rendered],
    legacy_messages: list[Rendered],
) -> None:
    cascade_all = build_message_cascade(FEATURED_MESSAGE_IDS, messages, sets)
    filter_data = load_filter_data()
    if filter_data:
        diverging = compute_diverging_setids(
            filter_data["tabular"],
            ROOT / "miliconvert/format-docs/trunk/bl13/2_Sets",
        )
        cascade_filtered = build_filtered_cascade(
            FEATURED_MESSAGE_IDS, messages, sets,
            filter_data["by_message"], diverging,
        )
    else:
        cascade_filtered = ""

    library = build_library_html(
        messages, sets, ffirns, legacy_sets, legacy_fields, legacy_messages,
    )

    filtered_block_html = (
        f'<div class="cascade cascade-filtered-view">{cascade_filtered}</div>'
        if cascade_filtered else ""
    )
    page = INDEX_TEMPLATE.format(
        cascade_all=cascade_all,
        cascade_filtered_block=filtered_block_html,
        mode_toggle=(MODE_TOGGLE_HTML if cascade_filtered else ""),
        default_mode_class=("mode-filtered" if cascade_filtered else "mode-all"),
        library=library,
    )
    # The cascade embeds sub-field description HTML lifted from set pages.
    # That HTML still carries the original `../3_FFIRN/...` hrefs. Rewrite
    # them for the index's depth (root, no `..`).
    page = rewrite_xrefs(page, up="")
    (ROOT / "index.html").write_text(page, encoding="utf-8")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    set_slug_map: dict[str, str] = {}

    print("rendering sets...", file=sys.stderr)
    sets = render_sets(ROOT / "sets", set_slug_map)
    print(f"  rendered {len(sets):,} sets", file=sys.stderr)

    print("rendering messages...", file=sys.stderr)
    messages = render_messages(ROOT / "messages", set_slug_map)
    print(f"  rendered {len(messages):,} messages", file=sys.stderr)

    print("rendering FFIRN...", file=sys.stderr)
    ffirns = render_ffirns(ROOT / "ffirn")
    print(f"  rendered {len(ffirns):,} FFIRN entries", file=sys.stderr)

    print("rendering legacy sets...", file=sys.stderr)
    legacy_sets = render_legacy_sets()
    print(f"  rendered {len(legacy_sets):,} legacy sets", file=sys.stderr)

    print("rendering legacy fields...", file=sys.stderr)
    legacy_fields = render_legacy_fields()
    print(f"  rendered {len(legacy_fields):,} legacy fields", file=sys.stderr)

    print("rendering legacy standalone messages...", file=sys.stderr)
    legacy_messages = render_legacy_standalones()
    print(f"  rendered {len(legacy_messages):,} legacy standalones", file=sys.stderr)

    print("writing styles.css...", file=sys.stderr)
    write_stylesheet()

    print("building index.html...", file=sys.stderr)
    build_index(messages, sets, ffirns, legacy_sets, legacy_fields, legacy_messages)

    total = (
        len(messages) + len(sets) + len(ffirns)
        + len(legacy_sets) + len(legacy_fields) + len(legacy_messages)
    )
    print(f"done — {total:,} rendered pages total.", file=sys.stderr)

    # Coverage check: warn on pages whose rendered byte count is far smaller
    # than the source content. Catches the "data extracted but template
    # never used it" class of bug.
    def pairs(records: list[Rendered]) -> list[tuple[Path, Path]]:
        return [(ROOT / r.out_rel, ROOT / r.source_rel) for r in records]

    coverage_check(pairs(sets), "Sets")
    coverage_check(pairs(messages), "Messages")
    coverage_check(pairs(ffirns), "FFIRN")
    coverage_check(pairs(legacy_sets), "Legacy Sets")
    coverage_check(pairs(legacy_fields), "Legacy Fields")
    coverage_check(pairs(legacy_messages), "Legacy Messages")


if __name__ == "__main__":
    main()
