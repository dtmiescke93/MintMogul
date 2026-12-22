---
name: website-kit
description: How every public page of this project is built and checked (Northvale Supply Co and Wigglebee Books). Use for any website, store page, landing page or page fix.
---

# Website kit

Build pages with `midas/midas/webkit.py`, never with new one-off CSS:

- `webkit.page(title, desc, body, canonical, base, theme="northvale"|"wigglebee", nav=[(name, href)], footer=...)`
- parts: `button(text, href, kind="" | "alt" | "outline")`, `badge(text)`, `email_form(action, hidden, button_text, consent)`,
  classes `grid`, `card`, `hero`, `box`, `shots`, `price`, `sub`, `small`.
- Store pages: `midas/midas/site.py` (`_layout`). Public home: `public-site/index.html`.

Rules (shadcn/ui look, Apple clarity, Hallmark anti-slop):
1. One clear job per page and one `<h1>`. Lead with what it is and who it is for, in plain words.
2. One primary button per screen; everything else `outline`.
3. Real facts only: no fake reviews, counters, "only 2 left", stock photos of people, or claims we can't prove.
4. Every image has real alt text; every input has a label; tap targets at least 44px; works with no JavaScript.
5. Light and dark mode both readable (the tokens handle it; don't hard-code colors).
6. Title under 60 characters, meta description under 155, canonical URL, schema.org data for products.
7. Copy goes through `midas/voice.py` (humanizer) before it is public.

Checks: `python3 tools/site-quality/render.py out` (offline lint) runs locally; the `site-quality` workflow runs
Lighthouse (accessibility 95+, SEO 90+, best practices 90+), axe and phone/desktop screenshots on every change, and
`midas/design_check.py` scores live pages weekly with Hallmark.

For React work (a future app or dashboard), the shadcn MCP in `.mcp.json` installs real shadcn/ui components and blocks.
