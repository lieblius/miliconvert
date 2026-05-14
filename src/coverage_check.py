#!/usr/bin/env python3
"""Build-time coverage warning.

For each rendered page, compute the byte ratio (rendered / source). If
it's below the threshold (default 5%), emit a warning — that usually
means the renderer is dropping content from the source.

This isn't a perfect signal (some sources have lots of inline-style
chrome that compresses to almost nothing in our output), but it catches
the egregious cases — e.g. ATO going 570 KB → 8 KB or FFIRN 1285 going
1.15 MB → 9.7 KB, both of which were real undercoverage bugs.

Usage: invoked from src/build.py at the end of a build.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _approx_source_signal(text: str) -> int:
    """A rough 'how much real content was in the source' estimate.
    We strip Word's inline-style CSS noise that doesn't translate to
    user-facing content, so the ratio is more meaningful."""
    # Most of Word's bulk is inline style="..." attributes — drop them.
    import re
    text = re.sub(r'style\s*=\s*"[^"]*"', "", text)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    text = re.sub(r"<style[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    return len(text)


def check(
    pairs: list[tuple[Path, Path]],
    label: str,
    threshold: float = 0.05,
    limit: int = 10,
) -> list[str]:
    """`pairs` is a list of (rendered, source) Path tuples. Returns the
    list of warning lines (also printed to stderr). Pages where the
    rendered byte count is < `threshold` × the source content-signal
    bytes get flagged."""
    warnings: list[str] = []
    rows: list[tuple[float, Path, int, int]] = []
    for out, src in pairs:
        try:
            out_bytes = out.stat().st_size
            src_text = src.read_bytes().decode("windows-1252", errors="ignore")
        except Exception:
            continue
        sig = _approx_source_signal(src_text)
        if sig < 2000:
            # Source is tiny — ratio is noise.
            continue
        ratio = out_bytes / sig
        if ratio < threshold:
            rows.append((ratio, out, out_bytes, sig))

    if not rows:
        return warnings

    rows.sort()
    print(
        f"\n[coverage] {label}: {len(rows)} pages below {threshold:.0%} "
        f"output/source ratio",
        file=sys.stderr,
    )
    for ratio, out, ob, sig in rows[:limit]:
        line = f"  {ratio:5.1%}  {out.name:40s}  rendered={ob:>8d}  source≈{sig:>8d}"
        print(line, file=sys.stderr)
        warnings.append(line)
    if len(rows) > limit:
        print(f"  ... and {len(rows) - limit} more", file=sys.stderr)
    return warnings
