"""One design system for every public page (store, deals, sell, thanks, public-site/).

shadcn/ui's look and rules, written as plain CSS so pages stay server-rendered, need no JavaScript and no build step:

  tokens     --bg --fg --muted --card --border --primary --accent --ring --radius, light + dark (prefers-color-scheme)
  themes     "wigglebee" (kids' books, warm) and "northvale" (Northvale Supply Co, calm neutral); pick with theme=
  parts      skip link, header/nav, footer, button (primary/secondary/outline), card, badge, input, grid, hero, box
  a11y       visible focus ring, 44px tap targets, 4.5:1 text contrast in both modes, reduced-motion respected,
             labels on every input, decorative emoji hidden from screen readers

Agents that build pages: use page() and the part helpers instead of new CSS, so every page matches. The shadcn MCP
(.mcp.json) is for bigger React work; tools/site-quality checks every page with Lighthouse, axe and screenshots.
"""
import html

THEMES = {
    "wigglebee": {"brand": "Wigglebee Books", "mark": "🐝",
                  "light": {"bg": "#fffaf2", "fg": "#1f1d33", "muted": "#5b586f", "card": "#ffffff", "border": "#ebe4d6",
                            "primary": "#5235c9", "primary-fg": "#ffffff", "accent": "#ffb000", "accent-fg": "#1f1d33", "ring": "#5235c9"},
                  "dark": {"bg": "#15131f", "fg": "#f4f1ea", "muted": "#b3afc4", "card": "#1e1b2b", "border": "#33304a",
                           "primary": "#a996ff", "primary-fg": "#15131f", "accent": "#ffc23d", "accent-fg": "#15131f", "ring": "#a996ff"}},
    "northvale": {"brand": "Northvale Supply Co", "mark": "",
                  "light": {"bg": "#fafafa", "fg": "#0a0a0a", "muted": "#555b66", "card": "#ffffff", "border": "#e4e4e7",
                            "primary": "#18181b", "primary-fg": "#fafafa", "accent": "#1f6f5c", "accent-fg": "#ffffff", "ring": "#1f6f5c"},
                  "dark": {"bg": "#0a0a0a", "fg": "#fafafa", "muted": "#a1a1aa", "card": "#141416", "border": "#27272a",
                           "primary": "#fafafa", "primary-fg": "#0a0a0a", "accent": "#4fc3a1", "accent-fg": "#0a0a0a", "ring": "#4fc3a1"}},
}

_BASE_CSS = """*,*::before,*::after{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;font:16px/1.6 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
color:var(--fg);background:var(--bg);-webkit-font-smoothing:antialiased}
img{max-width:100%;height:auto;display:block}
a{color:var(--primary);text-underline-offset:3px}
:focus-visible{outline:2px solid var(--ring);outline-offset:3px;border-radius:6px}
.skip{position:absolute;left:-999px;top:8px;background:var(--card);color:var(--fg);padding:10px 14px;border-radius:var(--radius);z-index:9}
.skip:focus{left:8px}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
header.site{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 88%,transparent);
backdrop-filter:saturate(1.4) blur(10px);border-bottom:1px solid var(--border)}
header.site .wrap{display:flex;justify-content:space-between;align-items:center;min-height:60px;gap:16px}
.logo{font-weight:750;font-size:19px;letter-spacing:-.01em;text-decoration:none;color:var(--fg)}
nav a{color:var(--fg);text-decoration:none;font-weight:550;padding:10px 6px}nav a:hover{text-decoration:underline}
main{padding:28px 0 48px}
h1{font-size:clamp(28px,4.4vw,44px);line-height:1.12;letter-spacing:-.02em;margin:6px 0 10px;text-wrap:balance}
h2{font-size:clamp(21px,2.6vw,28px);line-height:1.2;letter-spacing:-.01em;margin:34px 0 12px}
p{margin:0 0 14px}.sub{color:var(--muted);font-size:17px;max-width:62ch}small,.small{color:var(--muted);font-size:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:18px;margin:22px 0}
.card{background:var(--card);border:1px solid var(--border);border-radius:calc(var(--radius) + 4px);padding:12px;
text-decoration:none;color:inherit;display:block;transition:transform .15s ease,box-shadow .15s ease}
a.card:hover{transform:translateY(-2px);box-shadow:0 10px 28px -12px rgb(0 0 0 / .25)}
.card img,.shot img{width:100%;border-radius:var(--radius);border:1px solid var(--border);background:#fff}
.card b{display:block;margin:10px 2px 2px;line-height:1.3}.card small{display:block;margin:0 2px}
.btn,form button{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:0 20px;
border-radius:calc(var(--radius) + 2px);font:600 16px/1 inherit;text-decoration:none;border:1px solid transparent;
cursor:pointer;margin:4px 8px 4px 0;background:var(--primary);color:var(--primary-fg);transition:filter .15s ease}
.btn:hover,form button:hover{filter:brightness(1.08)}.btn.alt{background:var(--accent);color:var(--accent-fg)}
.btn.outline{background:transparent;color:var(--fg);border-color:var(--border)}
.badge{display:inline-block;font-size:13px;font-weight:600;padding:3px 10px;border-radius:999px;
background:color-mix(in srgb,var(--accent) 18%,transparent);color:var(--fg);border:1px solid var(--border)}
.price{font-size:30px;font-weight:750;letter-spacing:-.01em;margin:6px 0 10px}
.hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:32px;align-items:start}
.shots{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:12px}
.box{background:var(--card);border:1px solid var(--border);border-radius:calc(var(--radius) + 6px);padding:22px;margin:28px 0}
ul.facts{padding-left:20px}ul.facts li{margin:4px 0}
form{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-top:10px}
label.check{display:flex;gap:8px;align-items:center;min-height:44px}
input[type=email],input[type=text],input:not([type]),select{min-height:44px;padding:0 14px;border-radius:calc(var(--radius) + 2px);
border:1px solid var(--border);background:var(--card);color:var(--fg);font-size:16px;min-width:240px}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
footer.site{border-top:1px solid var(--border);padding:26px 0 40px}
@media(max-width:720px){.hero{grid-template-columns:1fr;gap:18px}.shots{grid-template-columns:repeat(2,1fr)}}
@media(prefers-reduced-motion:reduce){*{transition:none!important;scroll-behavior:auto!important}}"""


def esc(s):
    return html.escape(str(s or ""), quote=True)


def _vars(colors):
    return ";".join(f"--{k}:{v}" for k, v in colors.items())


def css(theme="wigglebee"):
    t = THEMES.get(theme) or THEMES["wigglebee"]
    return (f":root{{{_vars(t['light'])};--radius:10px;color-scheme:light dark}}"
            f"@media(prefers-color-scheme:dark){{:root{{{_vars(t['dark'])}}}}}" + _BASE_CSS)


def button(text, href, kind="", rel=""):
    cls = "btn" + (f" {kind}" if kind else "")
    r = f' rel="{esc(rel)}"' if rel else ""
    return f'<a class="{cls}" href="{esc(href)}"{r}>{esc(text)}</a>'


def badge(text):
    return f'<span class="badge">{esc(text)}</span>'


def email_form(action, hidden=None, button_text="Sign up", consent="", placeholder="Email address"):
    """Labelled email form (screen readers hear the label; the consent box is required when given)."""
    h = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in (hidden or {}).items())
    c = (f'<label class="check"><input type="checkbox" name="consent" value="1" required><small>{esc(consent)}</small></label>'
         if consent else "")
    return (f'<form method="post" action="{esc(action)}">{h}<label class="sr" for="em-{esc(action)}">{esc(placeholder)}</label>'
            f'<input id="em-{esc(action)}" type="email" name="email" required autocomplete="email" placeholder="{esc(placeholder)}">'
            f'{c}<button class="btn alt" type="submit">{esc(button_text)}</button></form>')


def page(title, desc, body, canonical="", base="", theme="wigglebee", nav=None, footer="", extra_head="", home="/"):
    """Full HTML page in the shared design system."""
    t = THEMES.get(theme) or THEMES["wigglebee"]
    mark = f'<span aria-hidden="true">{t["mark"]}</span> ' if t["mark"] else ""
    links = "".join(f'<a href="{esc(h)}">{esc(n)}</a>' for n, h in (nav or []))
    canon = f'<link rel="canonical" href="{esc(base + canonical)}">' if canonical else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title><meta name="description" content="{esc(desc)}">{canon}<meta name="theme-color" content="{t['light']['bg']}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(desc)}"><meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(t['brand'])}"><style>{css(theme)}</style>{extra_head}</head><body>
<a class="skip" href="#main">Skip to content</a>
<header class="site"><div class="wrap"><a class="logo" href="{esc(home)}">{mark}{esc(t['brand'])}</a><nav aria-label="Main">{links}</nav></div></header>
<main id="main" class="wrap">{body}</main>
<footer class="site"><div class="wrap"><small>{footer}</small></div></footer></body></html>"""


def lint(html_text):
    """Quick offline checks (no browser needed): -> list of problems. The full Lighthouse/axe run is tools/site-quality."""
    import re
    out = []
    low = html_text.lower()
    if '<html lang="' not in low:
        out.append("missing <html lang>")
    if 'name="viewport"' not in low:
        out.append("missing viewport meta")
    if "<title>" not in low or "<title></title>" in low:
        out.append("missing title")
    if 'name="description" content=""' in low:
        out.append("empty meta description")
    for img in re.findall(r"<img\b[^>]*>", html_text, flags=re.I):
        if not re.search(r"""\balt=("[^"]+"|'[^']+')""", img):
            out.append("image without alt text")
            break
    for inp in re.findall(r"<input\b[^>]*>", html_text, flags=re.I):
        if 'type="hidden"' in inp or 'type="checkbox"' in inp:
            continue
        m = re.search(r'\bid="([^"]+)"', inp)
        if not m or f'for="{m.group(1)}"' not in html_text:
            out.append("input without a label")
            break
    if low.count("<h1") != 1:
        out.append("page should have exactly one <h1>")
    return out
