#!/usr/bin/env python3
"""Builds the recipe pages from the presets the app ships.

    python3 scripts/build-recipes.py render   photos, QR codes and preview images
    python3 scripts/build-recipes.py pages    recipes.html, recipes/*.html, their sitemap entries
    python3 scripts/build-recipes.py check    fails if a page, photo or QR code is out of date

Needs a FilmBo checkout ($FILMBO_REPO, default ~/FilmBo) with its renderer built:

    swift build -c release --package-path ~/FilmBo/Tools/CalibrationHarness

`render` also needs Pillow, cwebp, and the originals in assets/SamplePhotos. If those are
offloaded to iCloud, download them first: the renderer looks frozen while it waits.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILMBO = Path(os.environ.get("FILMBO_REPO", "~/FilmBo")).expanduser()
PRESETS = FILMBO / "Packages/FilmBoCore/Sources/FilmBoCore/Resources/DefaultPresets"
RENDERER = FILMBO / "Tools/CalibrationHarness/.build/release/filmbo-calibrate"
IMAGES = ROOT / "assets/img/recipes"
# The recipe each committed photo and QR code was made from, written by `render`.
RENDERED = ROOT / "scripts/recipes-rendered.json"
SIDE = 1024

# Top edge of each square crop, in pixels of the 1366-tall photo. Park stays at the top:
# a passer-by's face is near the bottom of the full frame.
PHOTOS = {"snow": 290, "rose": 0, "park": 0}


def presets():
    """slug -> preset name, in the app's order."""
    names = json.loads((PRESETS / "manifest.json").read_text())["order"]
    return {name.lower().replace(" ", "-"): name for name in names}


def share_link(name):
    result = subprocess.run([RENDERER, PRESETS / f"{name}.fbp", "--encode-url"],
                            capture_output=True, text=True, check=True, timeout=60)
    return result.stdout.strip()


def share_links():
    return {slug: share_link(name) for slug, name in presets().items()}


def srgb(image):
    """iPhone photos are Display P3; without converting, browsers show them too dull."""
    from PIL import ImageCms, ImageOps
    profile = ImageCms.ImageCmsProfile(io.BytesIO(image.info["icc_profile"]))
    # Upright first: converting drops the rotation tag.
    return ImageCms.profileToProfile(ImageOps.exif_transpose(image), profile, ImageCms.createProfile("sRGB"),
                                     outputMode="RGB")


def square(image, top):
    return image.crop((0, top, image.width, top + image.width))


def render():
    from PIL import Image

    def save(image, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        png = work / "square.png"
        image.convert("RGB").resize((SIDE, SIDE), Image.LANCZOS).save(png)
        subprocess.run(["cwebp", "-quiet", "-q", "80", png, "-o", path], check=True)

    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        for photo, top in PHOTOS.items():
            source = ROOT / f"assets/SamplePhotos/{photo.capitalize()}_OG"
            if photo == "snow":   # the one "before" photo the pages show
                original = work / "original.jpg"
                subprocess.run(["sips", "-s", "format", "jpeg", "-Z", "1366", f"{source}.heic", "--out", original],
                               check=True, capture_output=True)
                save(square(srgb(Image.open(original)), top), IMAGES / "original/snow.webp")
            for slug, name in presets().items():
                developed = work / "developed.png"
                subprocess.run([RENDERER, PRESETS / f"{name}.fbp", "--dng", f"{source}.dng", "--develop", developed],
                               env={**os.environ, "FILMBO_DEVELOP_LONGEDGE": "1366"},
                               check=True, capture_output=True, timeout=300)
                image = Image.open(developed).convert("RGB")
                save(square(image, top), IMAGES / slug / f"{photo}.webp")
                if photo == "snow":
                    # Link previews are 1200 x 630: the balloon and the hills under it.
                    wide = image.resize((1200, round(image.height * 1200 / image.width)), Image.LANCZOS)
                    wide.crop((0, 420, 1200, 1050)).save(IMAGES / slug / "preview.jpg", quality=86, optimize=True)
                print(slug, photo, flush=True)
    links = share_links()
    for slug, link in links.items():
        subprocess.run(["swift", ROOT / "scripts/make-qr.swift", link, IMAGES / slug / "qr.png"], check=True)
        print(slug, "qr", flush=True)
    RENDERED.write_text(json.dumps(links, indent=2) + "\n")


STORE = "https://apps.apple.com/app/oqra-cam/id6797194544"
SCENES = {
    "snow": "A hot-air balloon over a snowy valley with cabins and red willow branches",
    "rose": "Red roses climbing a bamboo fence in hard sunlight",
    "park": "Painted pinwheels and balloons in front of dark trees",
}
BRAND = ('<img class="nav__logo" src="/assets/img/oqra-logo.png" alt="" width="240" height="146" />'
         '<img class="nav__wordmark" src="/assets/img/hero/oqra-wordmark.svg" alt="" width="392" height="88" />')


def shell(route, title, description, preview, main, head="", scripts=""):
    title, description = escape(title), escape(description)
    return f"""<!DOCTYPE html>
<html lang="en">
<!-- Generated by scripts/build-recipes.py; the copy is in scripts/recipes.json. -->
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{title}</title>
  <meta name="description" content="{description}" />
  <link rel="canonical" href="https://oqra.app{route}" />
{head}  <meta name="theme-color" content="#000000" />
  <meta name="format-detection" content="telephone=no" />

  <meta property="og:type" content="website" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:url" content="https://oqra.app{route}" />
  <meta property="og:image" content="https://oqra.app{preview}" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:image" content="https://oqra.app{preview}" />

  <link rel="stylesheet" href="/styles.css" />
  <link rel="icon" type="image/png" href="/assets/img/oqra-mark.png" />
  <link rel="apple-touch-icon" type="image/png" href="/assets/img/oqra-apple-touch.png" />
  <link rel="manifest" href="/manifest.json" />
</head>
<body>

<nav class="nav">
  <a class="nav__brand" href="/" aria-label="Oqra — home">{BRAND}</a>
  <div class="nav__links">
    <a class="is-secondary" href="/#features">Features</a>
    <a href="/recipes">Recipes</a>
    <a href="/support">Support</a>
  </div>
</nav>

<main>
{main}
</main>

<footer class="site-footer">
  <div class="site-footer__inner">
    <a class="nav__brand" href="/" aria-label="Oqra — home">{BRAND}</a>
    <nav class="site-footer__links">
      <a href="/recipes">Recipes</a>
      <a href="/support">Support</a>
      <a href="/privacy">Privacy Policy</a>
      <a href="mailto:support@oqra.app">Contact</a>
    </nav>
    <div class="site-footer__tagline">Orchestra of Aura</div>
    <div class="site-footer__legal">© 2026 Oqra Cam</div>
  </div>
</footer>
{scripts}
</body>
</html>
"""


def photo(folder, scene, label, alt, lazy=True):
    loading = ' loading="lazy" decoding="async"' if lazy else ""
    return f"""      <figure class="recipe__photo">
        <img src="/assets/img/recipes/{folder}/{scene}.webp" alt="{escape(alt)}" width="{SIDE}" height="{SIDE}"{loading} />
        <figcaption>{escape(label)}</figcaption>
      </figure>"""


def bullets(items):
    return "\n".join(f"          <li>{escape(item)}</li>" for item in items)


def recipe_page(recipe, link, previous, following):
    slug, name = recipe["slug"], recipe["name"]
    developed = [photo(slug, scene, name, f"{alt}, developed with {name}", scene != "snow") for scene, alt in SCENES.items()]
    main = f"""<section class="recipe">
  <div class="container--wide">
    <p class="tag">Recipe</p>
    <h1>{escape(name)}</h1>
    <p class="lead">{escape(recipe["line"])}</p>

    <div class="recipe__photos">
{photo("original", "snow", "Original", SCENES["snow"] + ", before developing", False)}
{developed[0]}
    </div>

    <div class="recipe__text">
      <p>{escape(recipe["about"])}</p>
      <div>
        <h2 class="recipe__label">What it does</h2>
        <ul>
{bullets(recipe["traits"])}
        </ul>
      </div>
      <div>
        <h2 class="recipe__label">Good for</h2>
        <ul>
{bullets(recipe["goodFor"])}
        </ul>
      </div>
    </div>

    <div class="recipe__photos">
{developed[1]}
{developed[2]}
    </div>

    <div class="recipe__open">
      <img src="/assets/img/recipes/{slug}/qr.png" alt="QR code that opens {escape(name)} in Oqra Cam" width="720" height="720" loading="lazy" decoding="async" />
      <div>
        <h2>Shoot with {escape(name)}</h2>
        <p>{escape(name)} comes with Oqra Cam. Want a fresh copy to take apart and
          change? Scan the code with your iPhone. Or copy the link, tap + in your
          collection, choose Import Recipe, and paste it. In Safari on iPhone, you
          can also tap Open at the top of this page.</p>
        <div class="btn-row">
          <a class="btn btn--primary" href="{STORE}">Get Oqra Cam</a>
          <button class="btn" type="button" data-copy="{link}">Copy recipe link</button>
        </div>
        <p class="recipe__note">Needs the latest version of Oqra Cam.</p>
      </div>
    </div>

    <nav class="recipe__nav" aria-label="More recipes">
      <a href="/recipes/{previous["slug"]}">‹ {escape(previous["name"])}</a>
      <a href="/recipes">All recipes</a>
      <a href="/recipes/{following["slug"]}">{escape(following["name"])} ›</a>
    </nav>
  </div>
</section>"""
    banner = f'  <meta name="apple-itunes-app" content="app-id=6797194544, app-argument={link}" />\n'
    return shell(f"/recipes/{slug}", recipe.get("title", f"{name} — an iPhone camera recipe | Oqra Cam"), recipe["description"],
                 f"/assets/img/recipes/{slug}/preview.jpg", main, banner, '\n<script src="/copy-link.js" defer></script>\n')


def index_page(recipes):
    tiles = "\n".join(f"""      <a class="recipe-tile" href="/recipes/{r["slug"]}">
        <img src="/assets/img/recipes/{r["slug"]}/rose.webp" alt="{escape(SCENES["rose"])}, developed with {escape(r["name"])}" width="{SIDE}" height="{SIDE}"{' loading="lazy" decoding="async"' if i > 2 else ""} />
        <span class="recipe-tile__name">{escape(r["name"])}</span>
        <span class="recipe-tile__line">{escape(r["line"])}</span>
      </a>""" for i, r in enumerate(recipes))
    main = f"""<section class="recipe">
  <div class="container--wide">
    <p class="tag">Recipes</p>
    <h1>One photo, eleven ways.</h1>
    <p class="lead">These are the presets that come with Oqra Cam. Each one is a recipe:
      open it, see how it treats color, grain, and light, then change it into your own.</p>
    <div class="recipe-grid">
{tiles}
    </div>
  </div>
</section>"""
    return shell("/recipes", "iPhone camera recipes | Oqra Cam",
                 "The eleven presets that come with Oqra Cam, on the same photo. See how each treats color, grain, and light, "
                 "then open one and make it yours.", "/assets/img/recipes/golden/preview.jpg", main)


def build():
    """Path -> contents, for every file `pages` writes."""
    recipes = json.loads((ROOT / "scripts/recipes.json").read_text())
    shipped = presets()
    if [(r["slug"], r["name"]) for r in recipes] != list(shipped.items()):
        sys.exit(f"scripts/recipes.json doesn't match the app's presets: {list(shipped.values())}")
    files = {ROOT / "recipes.html": index_page(recipes)}
    for i, recipe in enumerate(recipes):
        files[ROOT / f"recipes/{recipe['slug']}.html"] = recipe_page(
            recipe, share_link(recipe["name"]), recipes[i - 1], recipes[(i + 1) % len(recipes)])

    image = "    <image:image><image:loc>https://oqra.app/assets/img/recipes/{}</image:loc></image:image>\n"
    entries = "  <url><loc>https://oqra.app/recipes</loc></url>\n" + "".join(
        f"  <url>\n    <loc>https://oqra.app/recipes/{r['slug']}</loc>\n"
        + "".join(image.format(f"{r['slug']}/{scene}.webp") for scene in SCENES) + "  </url>\n" for r in recipes)
    sitemap = ROOT / "sitemap.xml"
    start, end = "  <!-- recipes:start -->\n", "  <!-- recipes:end -->\n"
    before, rest = sitemap.read_text().split(start)
    files[sitemap] = before + start + entries + end + rest.split(end)[1]
    return files


def pages():
    (ROOT / "recipes").mkdir(exist_ok=True)
    for path, contents in build().items():
        path.write_text(contents)


def check():
    stale = [str(path.relative_to(ROOT)) for path, contents in build().items()
             if not path.is_file() or path.read_text() != contents]
    if stale:
        sys.exit("Out of date, run `build-recipes.py pages` (and `render` if a preset changed): " + ", ".join(stale))
    rendered = json.loads(RENDERED.read_text())
    old = [slug for slug, link in share_links().items() if rendered.get(slug) != link]
    if old:
        sys.exit("Photos and QR codes are from an older recipe, run `build-recipes.py render`: " + ", ".join(old))
    print("Recipe pages match the app's presets")


def main():
    commands = {"render": render, "pages": pages, "check": check}
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        sys.exit(__doc__)
    commands[sys.argv[1]]()


if __name__ == "__main__":
    main()
