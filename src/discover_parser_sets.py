#!/usr/bin/env python3
"""One-time utility to harvest implemented SETIDs from an external parser
source tree, grouped by message type, and write them to
data/implemented_sets.json. The docs build reads that JSON file — the docs
themselves never reference the parser. Re-run this whenever the parser
adds new sets.

We look for `<root>/.../<msg>/sets/*.py` directories. The parent directory
name (uppercased) becomes the message key (e.g. `ato/sets/` → key `ATO`).
Sets discovered outside any per-message `sets/` directory are recorded
under the `_global_` key and are merged into every message's allowed list.

Usage:
    python3 src/discover_parser_sets.py <path-to-parser-repo>
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SET_ID_RX = re.compile(r'set_id\s*:\s*ClassVar\s*\[\s*str\s*\]\s*=\s*"([^"]+)"')


def _scan_file(path: Path) -> tuple[list[str], bool]:
    """Return (set_ids in file, whether any of them subclass USMTFTabularSet)."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return [], False
    ids = SET_ID_RX.findall(text)
    tabular = "USMTFTabularSet" in text
    return ids, tabular


def discover(parser_root: Path) -> tuple[dict[str, list[str]], list[str]]:
    """Return (by_message → sorted list of set_ids, tabular → sorted set_ids that
    are declared as USMTFTabularSet anywhere in the parser)."""
    by_message: dict[str, set[str]] = {}
    tabular: set[str] = set()

    for py_path in parser_root.rglob("*.py"):
        parts = {p.lower() for p in py_path.parts}
        if "__pycache__" in parts or "tests" in parts:
            continue
        ids, is_tab = _scan_file(py_path)
        if not ids:
            continue

        rel = py_path.relative_to(parser_root)
        rel_parts = rel.parts
        key = "_global_"
        for i, part in enumerate(rel_parts):
            if part == "sets" and i >= 1:
                key = rel_parts[i - 1].upper()
                break

        bucket = by_message.setdefault(key, set())
        bucket.update(ids)
        if is_tab:
            tabular.update(ids)

    by_message_sorted = {k: sorted(v) for k, v in sorted(by_message.items())}
    return by_message_sorted, sorted(tabular)


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: discover_parser_sets.py <path-to-parser-repo>", file=sys.stderr)
        sys.exit(2)
    parser_root = Path(sys.argv[1]).resolve()
    if not parser_root.exists():
        print(f"path does not exist: {parser_root}", file=sys.stderr)
        sys.exit(1)

    by_message, tabular = discover(parser_root)
    out_dir = ROOT / "data"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "implemented_sets.json"
    out_path.write_text(
        json.dumps({"by_message": by_message, "tabular": tabular}, indent=2) + "\n",
        encoding="utf-8",
    )

    summary = ", ".join(f"{k}={len(v)}" for k, v in by_message.items())
    print(
        f"wrote {out_path} ({summary}; {len(tabular)} tabular)",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
