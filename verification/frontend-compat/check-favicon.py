"""Bounded verification of the root-hosted favicon contract (stdlib only)."""

from argparse import ArgumentParser
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree


class IconLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.icons = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and "icon" in (attrs.get("rel") or "").lower().split():
            self.icons.append((attrs.get("href"), attrs.get("type")))


def verify(html, svg):
    links = IconLinks()
    links.feed(html)
    links.close()
    if links.icons != [("/favicon.svg", "image/svg+xml")]:
        raise ValueError("Expected exactly one root-local SVG favicon link")
    if svg is None:
        raise ValueError("The favicon target does not exist")
    if ElementTree.fromstring(svg).tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("The favicon is not a namespaced SVG")


def run_controls(html, svg):
    external = html.replace('href="/favicon.svg"', 'href="https://example.invalid/favicon.svg"')
    stale = html.replace('href="/favicon.svg"', 'href="/vite.svg"')
    wrong_type = html.replace('type="image/svg+xml"', 'type="image/png"')
    duplicate = html + '<link rel="icon" type="image/svg+xml" href="/favicon.svg">'
    for name, candidate, asset in [
        ("missing asset", html, None),
        ("stale href", stale, svg),
        ("external href", external, svg),
        ("wrong MIME declaration", wrong_type, svg),
        ("duplicate icon", duplicate, svg),
        ("wrong root element", html, "<html/>"),
        ("malformed SVG", html, "<svg"),
    ]:
        try:
            verify(candidate, asset)
        except (ValueError, ElementTree.ParseError):
            continue
        raise AssertionError(f"Negative control accepted: {name}")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, help="Also check the production bundle")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = (root / "index.html").read_text(encoding="utf-8")
    asset = (root / "public" / "favicon.svg").read_bytes()
    verify(source, asset)
    run_controls(source, asset)
    if args.dist:
        verify((args.dist / "index.html").read_text(encoding="utf-8"),
               (args.dist / "favicon.svg").read_bytes())
        if (args.dist / "favicon.svg").read_bytes() != asset:
            raise AssertionError("Build changed the favicon bytes")
    print("Favicon contract verified; all seven negative controls rejected.")
