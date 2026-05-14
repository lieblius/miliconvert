#!/usr/bin/env python3
"""Crawl all rendered pages, extract every internal href, and report any
that resolve to a file that doesn't exist on disk.

Usage:
    python3 src/validate_links.py            # summary
    python3 src/validate_links.py --all      # print every broken link
    python3 src/validate_links.py --limit N  # print first N broken links
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parent.parent

# Directories the build produces. We don't validate the inputs under
# miliconvert/ — they're untouched originals.
RENDERED_DIRS = ["sets", "messages", "ffirn", "legacy-sets", "legacy-fields", "legacy-messages"]
ROOT_FILES = ["index.html"]

HREF_RE = re.compile(r'href="([^"]+)"', re.IGNORECASE)


def is_external(href: str) -> bool:
    if href.startswith(("http://", "https://", "mailto:", "tel:", "javascript:", "data:")):
        return True
    p = urlparse(href)
    return bool(p.scheme)


def resolve(source: Path, href: str) -> Path | None:
    """Resolve a relative href against the source file's directory.
    Returns None for hrefs that are pure fragments or empty."""
    href = href.split("#", 1)[0]  # Strip fragment
    if not href:
        return None
    if href.startswith("/"):
        target = ROOT / href.lstrip("/")
    else:
        target = (source.parent / href).resolve()
    return target


def collect_targets() -> list[Path]:
    """All rendered pages we should validate."""
    out: list[Path] = []
    for f in ROOT_FILES:
        p = ROOT / f
        if p.exists():
            out.append(p)
    for d in RENDERED_DIRS:
        base = ROOT / d
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and p.suffix.lower() in (".html", ".htm"):
                out.append(p)
    return sorted(out)


def main() -> int:
    args = sys.argv[1:]
    show_all = "--all" in args
    limit_idx = args.index("--limit") if "--limit" in args else -1
    limit = int(args[limit_idx + 1]) if limit_idx >= 0 else 20

    pages = collect_targets()
    print(f"Validating {len(pages):,} rendered pages...", file=sys.stderr)

    broken: list[tuple[Path, str, Path]] = []
    pattern_counts: Counter[str] = Counter()
    broken_per_source: dict[Path, int] = defaultdict(int)

    for page in pages:
        try:
            text = page.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for href in HREF_RE.findall(text):
            href = unquote(href)
            if is_external(href):
                continue
            target = resolve(page, href)
            if target is None:
                continue
            if not target.exists():
                broken.append((page, href, target))
                broken_per_source[page] += 1
                # Categorize by URL pattern for a digestible summary.
                m = re.match(r"^(?:\.\./)+([^/]+)/", href)
                pattern = m.group(1) if m else href.split("/")[0]
                pattern_counts[pattern] += 1

    print(f"\n{len(broken):,} broken links across {len(broken_per_source):,} pages")
    if pattern_counts:
        print("\nBroken links by destination directory:")
        for pat, n in pattern_counts.most_common():
            print(f"  {n:6,d}  {pat}")

    if broken:
        print(f"\nFirst {min(limit, len(broken))} examples:")
        sample = broken if show_all else broken[:limit]
        for src, href, tgt in sample:
            rel_src = src.relative_to(ROOT)
            rel_tgt = tgt.relative_to(ROOT) if ROOT in tgt.parents or tgt == ROOT else tgt
            print(f"  {rel_src}\n      -> {href}\n      (resolved: {rel_tgt})")

    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main())
