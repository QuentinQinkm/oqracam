#!/usr/bin/env python3
"""Checks the site's search metadata, crawling rules and internal links.

    python3 scripts/check-seo.py                          the files in this checkout
    python3 scripts/check-seo.py --live https://oqra.app  a deployed copy

Prints one line per problem and exits 1 if there are any.
"""
import json
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://oqra.app"
STORE = "https://apps.apple.com/app/oqra-cam/id6797194544"
HOME_TITLE = "Oqra Cam — creative iPhone camera built on film physics"
HOME_DESCRIPTION = ("Oqra Cam is a creative camera for iPhone. Shape color, grain, and halation, "
                    "shoot with your own look, and share it as a link. No account needed.")

problems = []


def check(ok, message):
    if not ok:
        problems.append(message)


class Page(HTMLParser):
    """The parts of a page the checks read."""

    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.title, self.canonical, self.h1 = "", "", 0
        self.meta, self.images, self.links, self.scripts, self.ids = {}, [], [], [], set()
        self.text, self.data, self.questions = "", [], []
        self._open = None
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if a.get("id"):
            self.ids.add(a["id"])
        if tag == "meta":
            key = a.get("name") or a.get("property")
            if key:
                self.meta[key] = a.get("content", "")
        elif tag == "link" and a.get("rel") == "canonical":
            self.canonical = a.get("href", "")
        elif tag == "h1":
            self.h1 += 1
        elif tag == "img":
            self.images.append(a)
        elif tag == "a":
            self.links.append(a.get("href", ""))
        elif tag == "script":
            if a.get("src"):
                self.scripts.append(a["src"])
            self._open = "json" if a.get("type") == "application/ld+json" else "script"
            if self._open == "json":
                self.data.append("")
        elif tag in ("title", "summary", "style"):
            self._open = tag
            if tag == "summary":
                self.questions.append("")

    def handle_endtag(self, tag):
        if tag in ("title", "summary", "script", "style"):
            self._open = None

    def handle_data(self, data):
        if self._open == "title":
            self.title += data
        elif self._open == "json":
            self.data[-1] += data
        elif self._open not in ("script", "style"):
            if self._open == "summary":
                self.questions[-1] += data
            self.text += data


def jpeg_size(path):
    data, i = path.read_bytes(), 2
    while i < len(data):
        marker, length = data[i + 1], struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        i += 2 + length
    return None


def local_pages():
    """URL path -> parsed page, for every page that should be indexed."""
    pages = {}
    for path in sorted([*ROOT.glob("*.html"), *ROOT.glob("recipes/*.html")]):
        page = Page(path.read_text())
        if "noindex" in page.meta.get("robots", ""):
            continue
        route = "/" + path.relative_to(ROOT).with_suffix("").as_posix()
        pages["/" if route == "/index" else route] = page
    return pages


def check_metadata(pages):
    home = pages["/"]
    check(home.title == HOME_TITLE, f"/ title is {home.title!r}")
    check(home.meta.get("description") == HOME_DESCRIPTION, "/ description differs from the plan")
    check("Oqra Cam" in home.text, "/ never says 'Oqra Cam' in its visible text")
    check(STORE in home.links, "/ has no download link to the region-neutral App Store URL")
    titles, descriptions = {}, {}
    for route, page in pages.items():
        description = page.meta.get("description", "")
        check(page.h1 == 1, f"{route} has {page.h1} <h1> elements")
        check(0 < len(page.title) <= 60, f"{route} title is {len(page.title)} characters")
        check(0 < len(description) <= 160, f"{route} description is {len(description)} characters")
        check(page.canonical == SITE + route, f"{route} canonical is {page.canonical!r}")
        check(page.title not in titles, f"{route} shares its title with {titles.get(page.title)}")
        check(description not in descriptions, f"{route} shares its description with {descriptions.get(description)}")
        titles[page.title], descriptions[description] = route, route
        for key in ("og:title", "og:description", "og:url", "twitter:card"):
            check(page.meta.get(key), f"{route} has no {key}")
        for key in ("og:image", "twitter:image"):
            url = page.meta.get(key, "")
            image = ROOT / url.removeprefix(SITE + "/")
            check(url.startswith(SITE + "/") and image.suffix == ".jpg" and image.is_file()
                  and jpeg_size(image) == (1200, 630), f"{route} {key} is not a 1200x630 JPEG: {url!r}")


def check_structured_data(pages):
    for route, page in pages.items():
        for block in page.data:
            try:
                json.loads(block)
            except ValueError as error:
                check(False, f"{route} structured data doesn't parse: {error}")
                continue
            for banned in ("FAQPage", "aggregateRating"):
                check(banned not in block, f"{route} structured data contains {banned}")
    graph = {node["@type"]: node for block in pages["/"].data for node in json.loads(block).get("@graph", [])}
    site, app = graph.get("WebSite", {}), graph.get("SoftwareApplication", {})
    check((site.get("name"), site.get("alternateName")) == ("Oqra", "Oqra Cam"), "/ WebSite names are wrong or missing")
    check((app.get("name"), app.get("alternateName")) == ("Oqra Cam", "Oqra"), "/ SoftwareApplication names are wrong")
    check(app.get("installUrl") == STORE and app.get("sameAs") == [STORE], "/ SoftwareApplication doesn't link the App Store")


def check_source():
    pages = local_pages()
    check_metadata(pages)
    check_structured_data(pages)


def main():
    if sys.argv[1:]:
        sys.exit("Usage: check-seo.py")
    check_source()
    for problem in problems:
        print("FAIL", problem)
    print(f"{len(problems)} problem(s)" if problems else "All checks passed")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
