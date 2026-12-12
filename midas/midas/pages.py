"""Shared shell for MIDAS's few public pages (real-estate desk forms, thank-you pages): the webkit design system with
the Northvale theme. The book store that used to live here was removed (owner, 2026-12-09)."""
import html
import re

from . import config, webkit


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:80]


def _esc(s):
    return html.escape(str(s or ""), quote=True)


def _base():
    return (config.secret("SITE_URL") or config.secret("PUBLIC_URL") or "").rstrip("/")


def _layout(title, desc, body, canonical, extra_head="", theme="northvale"):
    nav, home, foot = [], "/", f"{webkit.THEMES[theme]['brand']} · Wisconsin, USA"
    return webkit.page(title, desc, body, canonical, _base(), theme=theme, nav=nav, footer=foot, extra_head=extra_head, home=home)


def robots():
    return "User-agent: *\nDisallow: /api/\nDisallow: /out/\nDisallow: /files/\nDisallow: /hook/\n"
