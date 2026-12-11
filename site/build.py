#!/usr/bin/env python3
"""Builds the Thistle website from docs/*.md and site/ into site/_build/.

    pip install markdown pygments
    python3 site/build.py            # then open site/_build/index.html

The docs stay plain Markdown in docs/ (they read fine on GitHub too); this only
turns them into pages with a sidebar, a table of contents, search and prev/next.
Everything on the pages uses relative links, so it works at
https://<user>.github.io/thistle/ and when opened from a folder.
"""
import html
import json
import re
import shutil
import sys
from pathlib import Path

try:
    import markdown
    from pygments.formatters import HtmlFormatter
except ImportError:
    sys.exit("site/build.py needs the markdown and pygments packages: pip install markdown pygments")

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DOCS = ROOT / "docs"
OUT = SITE / "_build"
REPO = "https://github.com/StacikM/thistle"
BRANCH = "main"

# The sidebar: groups, in reading order. A doc that isn't listed still gets a page,
# under "More", so adding one to docs/ never breaks the build.
NAV = [
    ("Start here", ["README", "learn-by-example", "cli", "building", "from-gdevelop"]),
    ("2D", ["drawing", "ui-and-scenes", "input-and-audio", "physics"]),
    ("3D", ["3d", "scene3d", "voxels", "animation", "physics3d", "unity-import"]),
    ("Multiplayer and platforms", ["networking", "dedicated-servers", "pak", "platform-and-networking", "iap", "android", "crash-handler"]),
]
SHORT_TITLES = {
    "README": "Overview",
    "learn-by-example": "Learn by example",
    "cli": "The thistle CLI",
    "3d": "3D",
    "scene3d": "3D levels",
    "voxels": "Block worlds",
    "animation": "Skeletal animation",
    "physics3d": "3D physics",
    "unity-import": "Importing from Unity",
    "ui-and-scenes": "UI and scenes",
    "input-and-audio": "Input and audio",
    "platform-and-networking": "Saving, HTTP, platform",
    "networking": "Realtime networking",
    "dedicated-servers": "Dedicated servers",
    "pak": "Pak files",
    "iap": "In-app purchases",
    "crash-handler": "Crash reporting",
    "from-gdevelop": "Coming from GDevelop",
}


def slug_title(md_text: str, fallback: str) -> str:
    m = re.search(r"^#\s+(.+)$", md_text, re.M)
    return re.sub(r"[`*_]", "", m.group(1)).strip() if m else fallback


def github_url(rel: str) -> str:
    """A repo path (relative to the repo root) as a GitHub link: a folder or a file."""
    target = ROOT / rel
    kind = "tree" if target.is_dir() else "blob"
    return f"{REPO}/{kind}/{BRANCH}/{rel}"


def rewrite_links(body: str, page_dir_in_repo: Path, known: set, prefix: str) -> str:
    """Links between docs become links between pages; any other repo-relative link
    (source files, examples, the editor's README) goes to GitHub."""
    def fix(m: re.Match) -> str:
        quote, href = m.group(1), m.group(2)
        if re.match(r"^(https?:|mailto:|#|/)", href):
            return m.group(0)
        path, _, frag = href.partition("#")
        resolved = (page_dir_in_repo / path).resolve()
        try:
            rel = resolved.relative_to(ROOT).as_posix()
        except ValueError:
            return m.group(0)
        frag = "#" + frag if frag else ""
        if rel.startswith("docs/") and rel.endswith(".md") and rel[5:-3] in known:
            return f'href={quote}{prefix}docs/{rel[5:-3]}.html{frag}{quote}'
        if rel == "docs":
            return f'href={quote}{prefix}docs/README.html{frag}{quote}'
        if rel == "README.md":
            return f'href={quote}{prefix}index.html{frag}{quote}'
        return f'href={quote}{github_url(rel)}{frag}{quote}'
    return re.sub(r'href=(["\'])(.*?)\1', fix, body)


def render_markdown(text: str):
    md = markdown.Markdown(
        extensions=["fenced_code", "tables", "toc", "sane_lists", "codehilite", "attr_list"],
        extension_configs={
            "toc": {"permalink": "#", "toc_depth": "2-3"},
            "codehilite": {"css_class": "highlight", "guess_lang": False},
        },
    )
    out = md.convert(text)
    return out, md.toc_tokens


def flat_toc(tokens) -> list:
    out = []
    for t in tokens:
        out.append((t["level"], t["id"], t["name"]))
        out.extend(flat_toc(t["children"]))
    return out


def plain_text(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))).strip()


def sidebar_html(order, titles, current: str, prefix: str) -> str:
    parts = []
    listed = {name for _, names in NAV for name in names}
    groups = list(NAV) + [("More", [n for n in order if n not in listed])]
    for group, names in groups:
        names = [n for n in names if n in titles]
        if not names:
            continue
        parts.append(f'<div class="nav-group"><div class="nav-title">{html.escape(group)}</div>')
        for n in names:
            cls = ' class="active"' if n == current else ""
            parts.append(f'<a{cls} href="{prefix}docs/{n}.html">{html.escape(titles[n])}</a>')
        parts.append("</div>")
    return "\n".join(parts)


def shell(title: str, body: str, prefix: str, sidebar: str = "", toc: str = "", pager: str = "", landing: bool = False) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="Thistle: a small, cross-platform C++ game engine for 2D and 3D games, built on sokol.">
<link rel="icon" href="{prefix}assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="{prefix}assets/style.css">
</head>
<body class="{'landing' if landing else 'docs'}" data-root="{prefix}">
<header class="topbar">
  <button class="menu-button" aria-label="Menu" id="menu-button">&#9776;</button>
  <a class="brand" href="{prefix}index.html"><img src="{prefix}assets/favicon.svg" alt="" width="22" height="22">Thistle</a>
  <nav class="top-links">
    <a href="{prefix}docs/README.html">Docs</a>
    <a href="{prefix}docs/learn-by-example.html">Learn</a>
    <a href="{REPO}">GitHub</a>
  </nav>
  <div class="search">
    <input id="search" type="search" placeholder="Search the docs" autocomplete="off" aria-label="Search the docs">
    <div id="search-results" class="search-results" hidden></div>
  </div>
</header>
{('<div class="layout"><aside class="sidebar" id="sidebar">' + sidebar + '</aside><main class="content"><article class="markdown">' + body + '</article>' + pager + '</main><aside class="toc">' + toc + '</aside></div>') if not landing else body}
<footer class="footer">Thistle is MIT licensed. <a href="{REPO}">Source on GitHub</a> · Almost every line was written by Claude and checked by running it; the docs say where that bar hasn't been cleared yet.</footer>
<script src="{prefix}assets/site.js"></script>
</body>
</html>
"""


ENGINES = ["Thistle", "Unreal Engine 5", "Godot 4", "Cocos2d-x (maintenance paused)", "raylib 6"]
# Cells: True = yes, False = no, a string = the short answer. The last column of each row is a note for Thistle's own gaps.
COMPARE = [
    ("Basics", None),
    ("Engine is written in C++", [True, True, True, True, "C (a C library)"]),
    ("Your game code is C++", [True, True, "Through GDExtension", True, True]),
    ("One header, one CMake target to link", [True, False, False, False, "One library"]),
    ("License", ["MIT", "Royalty above $1M revenue", "MIT", "MIT", "zlib"]),
    ("Tools", None),
    ("Visual level editor", ["3D levels only", True, True, False, False]),
    ("Command-line tool: scaffold, build, run", [True, False, False, True, False]),
    ("Imports a Unity project's scenes and prefabs", [True, False, False, False, False]),
    ("What's built in", None),
    ("3D renderer with PBR and shadows", [True, True, True, "Basic", "Basic"]),
    ("Block (voxel) worlds, no plugin", [True, False, False, False, False]),
    ("Realtime multiplayer layer", [True, True, True, False, False]),
    ("Headless dedicated server", [True, True, True, False, False]),
    ("Where Thistle is behind", None),
    ("Global illumination, ray tracing", [False, True, "Partial", False, False]),
    ("Used to ship big commercial games", [False, True, True, True, "Indie games"]),
    ("3D verified on macOS", [False, True, True, True, True]),
]


def compare_html() -> str:
    def cell(v):
        if v is True:
            return '<td class="yes" aria-label="yes">&#10003;</td>'
        if v is False:
            return '<td class="no" aria-label="no">&#10005;</td>'
        return f'<td class="text">{html.escape(v)}</td>'
    head = "".join(f'<th{" class=\"us\"" if i == 0 else ""}>{html.escape(n)}</th>' for i, n in enumerate(ENGINES))
    rows = []
    for label, values in COMPARE:
        if values is None:
            rows.append(f'<tr class="group"><td colspan="{len(ENGINES) + 1}">{html.escape(label)}</td></tr>')
        else:
            cells = "".join(cell(v).replace("<td ", '<td data-us="1" ', 1) if i == 0 else cell(v) for i, v in enumerate(values))
            rows.append(f'<tr><th scope="row">{html.escape(label)}</th>{cells}</tr>')
    return ('<div class="compare-wrap"><table class="compare"><thead><tr><th></th>' + head + "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>")


LANDING = """
<section class="hero">
  <div class="hero-text">
    <h1>A small C++ game engine that gets out of your way.</h1>
    <p class="lead">Thistle is a cross-platform engine for 2D and 3D games, built on <a href="https://github.com/floooh/sokol">sokol</a>. One header, one CMake target, a command-line tool that scaffolds and builds your game, and a 3D level editor.</p>
    <div class="hero-buttons">
      <a class="button primary" href="docs/learn-by-example.html">Learn by example</a>
      <a class="button" href="docs/README.html">Read the docs</a>
      <a class="button" href="__REPO__">GitHub</a>
    </div>
    <div class="install">
      <div class="install-head">Install and make a game <button class="copy" data-copy-target="install-code">Copy</button></div>
<pre id="install-code"><code>curl -fsSL https://raw.githubusercontent.com/StacikM/thistle/main/install.sh | bash
thistle new mygame &amp;&amp; cd mygame &amp;&amp; thistle run</code></pre>
      <div class="install-note">On Windows, in PowerShell: <code>irm https://raw.githubusercontent.com/StacikM/thistle/main/install.ps1 | iex</code></div>
    </div>
  </div>
  <div class="hero-shot"><img src="assets/editor.png" alt="The Thistle Editor with a level open" width="1440" height="860"></div>
</section>

<section class="section">
  <h2>What's in it</h2>
  <div class="cards">
    <a class="card" href="docs/3d.html"><h3>3D renderer</h3><p>Metallic-roughness PBR, sun shadows, point and spot lights, sky and fog, optional HDR bloom and tonemapping, LOD and CPU occlusion culling. Models from glTF, GLB and OBJ.</p></a>
    <a class="card" href="docs/voxels.html"><h3>Block worlds</h3><p>Minecraft- or Teardown-style blocks, textured or flat, endless or not, with MagicaVoxel import and multiplayer sync.</p></a>
    <a class="card" href="docs/scene3d.html"><h3>Level editor</h3><p>Place models, shapes, lights and triggers with gizmos; paint blocks; save prefabs; Build &amp; run from inside it.</p></a>
    <a class="card" href="docs/physics.html"><h3>Physics</h3><p>Box2D for 2D. Jolt for 3D rigid bodies and voxel destruction, opt-in.</p></a>
    <a class="card" href="docs/networking.html"><h3>Networking</h3><p>Synced fields, Commands and ClientRpcs over TCP, plus headless dedicated servers that build on a bare VPS.</p></a>
    <a class="card" href="docs/unity-import.html"><h3>Unity import</h3><p><code>thistle import-unity</code> brings scenes, prefabs, materials and meshes over from a Unity project.</p></a>
    <a class="card" href="docs/animation.html"><h3>Animation</h3><p>Skeletal animation from glTF, crossfades, and attaching things to joints.</p></a>
    <a class="card" href="docs/drawing.html"><h3>2D drawing</h3><p>Shapes, sprites, text, cameras, blend modes and post-processing, one call each, every frame.</p></a>
    <a class="card" href="docs/cli.html"><h3>The CLI</h3><p><code>thistle new</code>, <code>build</code>, <code>run</code>, with templates for an FPS, third-person, voxel or multiplayer game.</p></a>
  </div>
</section>

<section class="section shots">
  <figure><img src="assets/forest.jpg" alt="A forest of low-poly pines with shadows and fog" loading="lazy"><figcaption>3D: instanced trees, sun shadows, fog</figcaption></figure>
  <figure><img src="assets/voxel.jpg" alt="A block world with water, grass and a hotbar" loading="lazy"><figcaption>Block worlds with a built-in character controller</figcaption></figure>
</section>

<section class="section">
  <h2>How it compares</h2>
  <p class="compare-intro">Thistle is a small engine, not a replacement for Unreal or Godot. This is where it fits next to other engines you can write C++ games in, including where it's behind.</p>
  __COMPARE__
  <p class="compare-note">Checked in December 2026 against the engines' own pages and recent coverage: Unreal's license (royalty on revenue above $1M), Godot's GDExtension for C++, Cocos2d-x's maintenance being paused (its makers point people to Cocos Creator, which is not a C++ engine), and raylib 6.0 (April 2026, a C library). The rest of the cells are from general knowledge of each project and not re-checked, so details may be out of date. "Basic" means it can draw 3D but isn't a full lit renderer with PBR and shadows. "Used to ship big commercial games" is about track record, not quality. If a cell is wrong, open an issue on GitHub.</p>
</section>

<section class="section about">
  <h2>Built by AI, on purpose</h2>
  <p>Almost every line was written by Claude, directed and checked by a human who ran things on real hardware and pushed back when something was hand-wavy. The rule the project holds itself to: <strong>"compiles" and "works" are different words.</strong> Every doc says which of its claims were run on real hardware and which are only built, and CI builds and tests on macOS, Windows and Linux.</p>
  <p>Where things stand today: the 3D side has been run on Windows with a real GPU (Direct3D 11) on a Mac with Metal (the templates and the editor), and on Linux's software renderer. Android builds into an APK, but rendering there isn't verified. The docs are blunt about both.</p>
</section>
"""


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "docs").mkdir(parents=True)
    shutil.copytree(SITE / "assets", OUT / "assets")
    (OUT / ".nojekyll").write_text("")
    css = (SITE / "assets" / "style.css").read_text(encoding="utf-8")
    css += "\n/* code colors, from pygments */\n" + HtmlFormatter(style="one-dark" if "one-dark" in __import__("pygments.styles", fromlist=["x"]).get_all_styles() else "monokai").get_style_defs(".highlight")
    (OUT / "assets" / "style.css").write_text(css, encoding="utf-8")

    pages = {p.stem: p for p in sorted(DOCS.glob("*.md"))}
    texts = {n: p.read_text(encoding="utf-8") for n, p in pages.items()}
    titles = {n: SHORT_TITLES.get(n) or slug_title(t, n) for n, t in texts.items()}
    listed = [n for _, names in NAV for n in names if n in pages]
    order = listed + [n for n in pages if n not in listed]
    known = set(pages)
    search_index = []

    for i, name in enumerate(order):
        body, tokens = render_markdown(texts[name])
        body = rewrite_links(body, DOCS, known, "../")
        toc_items = flat_toc(tokens)
        toc_html = ""
        if len(toc_items) > 1:
            toc_html = '<div class="toc-title">On this page</div>' + "".join(
                f'<a class="toc-l{lvl}" href="#{hid}">{html.escape(re.sub(chr(35) + "$", "", name_).strip())}</a>' for lvl, hid, name_ in toc_items
            )
        prev_n = order[i - 1] if i > 0 else None
        next_n = order[i + 1] if i + 1 < len(order) else None
        pager = '<nav class="pager">'
        pager += f'<a class="prev" href="{prev_n}.html"><span>Previous</span>{html.escape(titles[prev_n])}</a>' if prev_n else "<span></span>"
        pager += f'<a class="next" href="{next_n}.html"><span>Next</span>{html.escape(titles[next_n])}</a>' if next_n else "<span></span>"
        pager += "</nav>"
        edit = f'<div class="edit"><a href="{REPO}/edit/{BRANCH}/docs/{name}.md">Edit this page on GitHub</a></div>'
        page = shell(f"{titles[name]} · Thistle", body, "../", sidebar_html(order, titles, name, "../"), toc_html, edit + pager)
        (OUT / "docs" / f"{name}.html").write_text(page, encoding="utf-8")

        # search: one record per section (text up to the next heading)
        sections = re.split(r'(?=<h[23] id=)', body)
        for sec in sections:
            m = re.match(r'<h([23]) id="([^"]+)">(.*?)</h\1>', sec, re.S)
            heading = plain_text(m.group(3)).rstrip("#").strip() if m else titles[name]
            anchor = "#" + m.group(2) if m else ""
            text = plain_text(sec)
            if text:
                search_index.append({"page": name, "title": titles[name], "heading": heading, "anchor": anchor, "text": text[:260], "body": text[:1500].lower()})

    landing = LANDING.replace("__REPO__", REPO).replace("__COMPARE__", compare_html())
    (OUT / "index.html").write_text(shell("Thistle: a small C++ game engine for 2D and 3D", landing, "", landing=True), encoding="utf-8")
    (OUT / "search.json").write_text(json.dumps(search_index, separators=(",", ":")), encoding="utf-8")
    print(f"built {len(order)} doc pages and the landing page into {OUT} ({len(search_index)} search entries)")


if __name__ == "__main__":
    main()
