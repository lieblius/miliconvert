"""Rewrite legacy cross-reference URLs to point at our rendered output.

Word-exported pages contain links like `../3_FFIRN/1021%201.0.html#RPTBKMK...`
that were valid in the original directory layout but resolve to 404s under
the new tree. This module rewrites them in-place.
"""

from __future__ import annotations

import re
from urllib.parse import quote, unquote

# Match an href whose path ends in <Bl13Kind>/<name>.html(#...).
# We accept any number of leading "../" segments before the kind directory.
XREF_PATTERN = re.compile(
    r'href="(?:[^"]*?/)?(1_Messages|2_Sets|3_FFIRN)/([^"#?]+?)\.html?(\#[^"]*)?"',
    re.IGNORECASE,
)

_KIND_TO_DIR = {
    "1_messages": "messages",
    "2_sets": "sets",
    "3_ffirn": "ffirn",
}

# Word bookmark anchors that reference a specific FUDN inside an FFIRN page
# look like #RPTBKMK<FFIRN>/<FUDN>10 where the trailing "10" is the version
# marker (1.0). For FFIRN cross-references we want to keep this so the link
# scrolls to the FUDN detail (#fudn-<N>) on our rendered page.
_FFIRN_BOOKMARK_RX = re.compile(
    r"^#RPTBKMK\d+/(\d+)\d{2}$", re.IGNORECASE
)


def slugify(name: str) -> str:
    """Match the slug() function in build.py: spaces → '-'."""
    decoded = unquote(name)
    return re.sub(r"\s+", "-", decoded.strip())


def rewrite_xrefs(html_text: str, up: str) -> str:
    """Rewrite every `href="…1_Messages|2_Sets|3_FFIRN/Foo%20Bar.html#anchor"`
    to `href="<up><dir>/Foo-Bar.html"`. Fragments are dropped because the
    Word bookmark anchors (#RPTBKMK*) do not exist on our pages.

    Hrefs that point at the preserved source tree under `miliconvert/`
    (e.g. the footer "View original" link) are left alone — they are not
    cross-references between rendered pages, they're escape hatches back
    to the unchanged Word files."""

    def repl(m: re.Match) -> str:
        # Skip rewriting if the matched href targets the preserved
        # original source tree.
        whole = m.group(0)
        href = re.search(r'href="([^"]*)"', whole).group(1)
        if "miliconvert/" in href:
            return whole
        kind = m.group(1).lower()
        name = m.group(2)
        fragment = m.group(3) or ""
        dest_dir = _KIND_TO_DIR[kind]
        new_slug = slugify(name)
        new_href = f"{up}{dest_dir}/{quote(new_slug)}.html"

        # For FFIRN cross-references, preserve the FUDN bookmark as a
        # #fudn-<n> anchor so the link scrolls to the matching detail
        # block rather than the top of the page.
        if kind == "3_ffirn" and fragment:
            fm = _FFIRN_BOOKMARK_RX.match(fragment)
            if fm:
                new_href += f"#fudn-{fm.group(1)}"

        return f'href="{new_href}"'

    return XREF_PATTERN.sub(repl, html_text)
