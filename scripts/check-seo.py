#!/usr/bin/env python3
"""Checks the site's search metadata, crawling rules and internal links.

    python3 scripts/check-seo.py                          the files in this checkout
    python3 scripts/check-seo.py --live https://oqra.app  a deployed copy

Prints one line per problem and exits 1 if there are any.
"""
import json
import re
import struct
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ElementTree
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://oqra.app"
STORE = "https://apps.apple.com/app/oqra-cam/id6797194544"
HOME_TITLE = "Oqra Cam — creative iPhone camera built on film physics"
HOME_DESCRIPTION = ("Oqra Cam is a creative camera for iPhone. Shape color, grain, and halation, "
                    "shoot with your own look, and share it as a link. No account needed.")

RECIPES = ["std", "pocket", "golden", "sunburn", "vapor", "soil", "mild", "faint", "silver", "mono-r", "mono-g"]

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
        self.text, self.data, self.questions, self.copies = "", [], [], []
        self._open = None
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if a.get("id"):
            self.ids.add(a["id"])
        if "data-copy" in a:
            self.copies.append(a["data-copy"])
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
        check("Oqra Cam" in page.title, f"{route} title doesn't say Oqra Cam")
        check("Oqra Cam" in page.meta.get("og:title", ""), f"{route} og:title doesn't say Oqra Cam")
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


def check_crawling(pages):
    robots = (ROOT / "robots.txt").read_text()
    # Shared recipe links are the site's natural backlinks; each one serves the home
    # page, whose canonical credits them to "/".
    check("Disallow" not in robots, "robots.txt blocks something")
    check(f"Sitemap: {SITE}/sitemap.xml" in robots, "robots.txt doesn't name the sitemap")

    names = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9",
             "i": "http://www.google.com/schemas/sitemap-image/1.1"}
    images = {}
    for url in ElementTree.parse(ROOT / "sitemap.xml").getroot().findall("s:url", names):
        route = url.findtext("s:loc", "", names).removeprefix(SITE)
        images[route] = [e.text or "" for e in url.findall("i:image/i:loc", names)]
    check(images.keys() == pages.keys(),
          f"sitemap and pages differ: {sorted(images.keys() ^ pages.keys())}")
    for route, urls in images.items():
        for url in urls:
            check(url.startswith(SITE + "/") and (ROOT / url.removeprefix(SITE + "/")).is_file(),
                  f"sitemap lists a missing image: {url}")
    # gallery.js loads these as they're needed, so the page's HTML alone doesn't show them.
    for n in range(1, 9):
        check(f"{SITE}/assets/img/scenes/scene-{n}.webp" in images.get("/", []), f"sitemap is missing scene-{n}")
    check('"not_found_handling": "404-page"' in (ROOT / "wrangler.jsonc").read_text(),
          "wrangler.jsonc doesn't serve 404.html for missing pages")


def check_links():
    routes = {}
    for path in [*ROOT.glob("*.html"), *ROOT.glob("recipes/*.html")]:
        route = "/" + path.relative_to(ROOT).with_suffix("").as_posix()
        routes["/" if route == "/index" else route] = Page(path.read_text())
    for route, page in routes.items():
        for link in page.links:
            if not link.startswith(("/", "#")):
                continue
            target, _, anchor = link.partition("#")
            check((target or route) in routes, f"{route} links to {link}, which doesn't exist")
            check(not anchor or anchor in routes.get(target or route, page).ids, f"{route} links to a missing anchor: {link}")
            # /support itself points back at the buying questions on the home page.
            check(link != "/#support" or route == "/support", f"{route} links to /#support instead of /support")
        for image in page.images:
            for key in ("src", "data-src"):
                source = image.get(key, "")
                check(not source or (ROOT / source.lstrip("/")).is_file(), f"{route} shows a missing image: {source}")


def check_support(pages):
    email = "mailto:support@oqra.app"
    home, support = pages["/"], pages.get("/support")
    # The shipped app opens oqra.app/#support, so home keeps a section that answers it.
    check("support" in home.ids and any(link.startswith(email) for link in home.links), "/ lost #support or its email")
    # Redirects win over files, so this rule would hide the page.
    check(not any(line.startswith("/support") for line in (ROOT / "_redirects").read_text().splitlines()),
          "_redirects still redirects /support")
    check(support is not None, "support.html is missing")
    if support:
        check(any(link.startswith(email) for link in support.links), "/support has no email address")
        shared = {q.strip() for q in home.questions} & {q.strip() for q in support.questions}
        check(not shared, f"/ and /support both answer {sorted(shared)}")
        check(len(home.questions) == 5 and len(support.questions) == 4,
              f"expected 5 questions on / and 4 on /support, found {len(home.questions)} and {len(support.questions)}")


def check_recipes(pages):
    index = pages.get("/recipes")
    check(index is not None, "recipes.html is missing")
    if index:
        listed = [link for link in index.links if link.startswith("/recipes/")]
        check(listed == [f"/recipes/{slug}" for slug in RECIPES], f"/recipes lists {listed}")
    check("/recipes" in pages["/"].links, "/ doesn't link to /recipes")
    folder = "/assets/img/recipes/"
    shared = set()
    for slug in RECIPES:
        route = f"/recipes/{slug}"
        page = pages.get(route)
        if not page:
            check(False, f"{route} is missing")
            continue
        photos = [image for image in page.images if image["src"].startswith(folder)]
        wanted = [f"{folder}{name}" for name in
                  ("original/snow.webp", f"{slug}/snow.webp", f"{slug}/rose.webp", f"{slug}/park.webp", f"{slug}/qr.png")]
        check([image["src"] for image in photos] == wanted, f"{route} shows {[image['src'] for image in photos]}")
        check(all(image.get("alt") and image.get("width") and image.get("height") for image in photos),
              f"{route} has a photo without alt text or dimensions")
        banner = re.fullmatch(r"app-id=6797194544, app-argument=(https://oqra\.app/p/[\w-]+)",
                              page.meta.get("apple-itunes-app", ""))
        check(banner is not None, f"{route} has no app banner that opens its recipe")
        if banner:
            check(page.copies == [banner[1]], f"{route} Copy link and app banner disagree")
            shared.add(banner[1])
        # Safari keeps a tapped same-domain link in the browser, so this would only load the home page.
        check(not any("/p/" in link for link in page.links), f"{route} has a link that can't open the app")
        words = len(page.text.split())
        # The photos do the talking. Nav and footer count too, about 25 words.
        check(words <= 90, f"{route} has {words} words, keep it under 90")
    check(len(shared) in (0, len(RECIPES)), "two recipe pages share the same recipe link")


def check_source():
    pages = local_pages()
    check_metadata(pages)
    check_structured_data(pages)
    check_crawling(pages)
    check_support(pages)
    check_recipes(pages)
    check_links()


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "oqra-site-check"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")


def check_live(origin):
    routes = list(local_pages())
    with ThreadPoolExecutor(8) as pool:
        *pages, shared, missing = pool.map(fetch, [origin + r for r in [*routes, "/p/abc", "/no-such-page"]])
    for route, (status, body) in zip(routes, pages):
        check(status == 200, f"{route} returned {status}")
        check(Page(body).canonical == SITE + route, f"{route} serves a different page's canonical")
    status, body = shared
    check(status == 200 and Page(body).canonical == SITE + "/", f"/p/abc returned {status}, or isn't the home page")
    status, body = missing
    check(status == 404 and "Not found" in body, f"/no-such-page returned {status} with {len(body)} characters")


def main():
    arguments = sys.argv[1:]
    if arguments and (len(arguments) != 2 or arguments[0] != "--live"):
        sys.exit(__doc__)
    check_live(arguments[1].rstrip("/")) if arguments else check_source()
    for problem in problems:
        print("FAIL", problem)
    print(f"{len(problems)} problem(s)" if problems else "All checks passed")
    sys.exit(bool(problems))


if __name__ == "__main__":
    main()
