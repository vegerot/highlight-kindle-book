#!/usr/bin/env python3
"""Convert book.annotated.html to Markdown.

<mark> highlight tags pass through as raw HTML (class preserved).
Annotation note bodies are treated as raw Markdown and rendered as blockquotes.
"""

import sys
import re
from pathlib import Path
from bs4 import BeautifulSoup, NavigableString, Tag


def node_to_md(node):
    """Recursively convert a BeautifulSoup node to Markdown text."""
    if isinstance(node, NavigableString):
        return str(node)

    tag = node.name

    # Skip style/script/head
    if tag in ("style", "script", "head", "meta", "title"):
        return ""

    # Images
    if tag == "img":
        alt = node.get("alt", "")
        src = node.get("src", "")
        return f"![{alt}]({src})"

    # img-description div: skip (it's a caption block we don't need)
    if tag == "div" and "img-description" in node.get("class", []):
        return ""

    # Highlights and annotation notes pass through as raw HTML — rendering must
    # be identical whether viewed as HTML or as rendered Markdown.
    if tag in ("mark", "details", "summary"):
        return str(node)

    # Headings
    if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
        level = int(tag[1])
        inner = "".join(node_to_md(c) for c in node.children).strip()
        if not inner:
            return ""
        return "\n\n" + "#" * level + " " + inner + "\n\n"

    # Paragraphs
    if tag == "p":
        inner = "".join(node_to_md(c) for c in node.children).strip()
        if not inner:
            return ""
        return "\n\n" + inner + "\n\n"

    # Block divs
    if tag == "div":
        inner = "".join(node_to_md(c) for c in node.children)
        return inner

    # Italic
    if tag in ("i", "em"):
        inner = "".join(node_to_md(c) for c in node.children).strip()
        if not inner:
            return ""
        return f"*{inner}*"

    # Bold
    if tag in ("b", "strong"):
        inner = "".join(node_to_md(c) for c in node.children).strip()
        if not inner:
            return ""
        return f"**{inner}**"

    # Underline (often used for links in ToC)
    if tag == "u":
        inner = "".join(node_to_md(c) for c in node.children)
        return inner

    # Links
    if tag == "a":
        href = node.get("href", "")
        inner = "".join(node_to_md(c) for c in node.children).strip()
        if not inner:
            return ""
        # Internal anchor IDs - skip link markup, just emit text
        if href.startswith("#"):
            return inner
        return f"[{inner}]({href})"

    # Anchors (id-only)
    if tag == "a" and node.get("id"):
        return ""

    # Line breaks
    if tag == "br":
        return "\n"

    # Superscript (footnote references)
    if tag == "sup":
        inner = "".join(node_to_md(c) for c in node.children).strip()
        return f"[^{inner}]"

    # Generic spans: just recurse
    if tag == "span":
        return "".join(node_to_md(c) for c in node.children)

    # Lists
    if tag in ("ul", "ol"):
        items = []
        for i, child in enumerate(node.children):
            if isinstance(child, Tag) and child.name == "li":
                prefix = "- " if tag == "ul" else f"{i+1}. "
                items.append(prefix + "".join(node_to_md(c) for c in child.children).strip())
        return "\n" + "\n".join(items) + "\n"

    # Tables - basic
    if tag == "table":
        return "".join(node_to_md(c) for c in node.children)

    # Generic: just recurse
    return "".join(node_to_md(c) for c in node.children)


def clean_markdown(md: str) -> str:
    """Clean up excess whitespace and normalize."""
    # Collapse 3+ consecutive blank lines to 2
    md = re.sub(r'\n{3,}', '\n\n', md)
    # Remove trailing whitespace on lines
    md = "\n".join(line.rstrip() for line in md.splitlines())
    return md.strip() + "\n"


def convert(html_path: Path) -> str:
    html = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(html, "html.parser")

    body = soup.find("body")
    if not body:
        body = soup

    parts = []
    for child in body.children:
        parts.append(node_to_md(child))

    md = "".join(parts)
    return clean_markdown(md)


def main():
    if len(sys.argv) > 1:
        html_path = Path(sys.argv[1])
    else:
        html_path = Path(__file__).parent / "book.annotated.html"

    output_path = html_path.with_suffix(".md")
    if len(sys.argv) > 2:
        output_path = Path(sys.argv[2])

    print(f"Converting {html_path} → {output_path} …")
    md = convert(html_path)
    output_path.write_text(md, encoding="utf-8")
    print(f"Done. {len(md):,} chars written.")


if __name__ == "__main__":
    main()
