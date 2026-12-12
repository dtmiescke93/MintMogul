"""HTML to Markdown: turns raw HTML that an agent already fetched into clean Markdown plus title, description,
links and the main-content text, dropping scripts, styles, navigation and footers. Pure stdlib parser; it never
fetches URLs itself (so no SSRF and no scraping on our side)."""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urljoin

DROP = {"script", "style", "noscript", "template", "svg", "iframe", "canvas", "form", "button", "select"}
CHROME = {"nav", "footer", "aside", "header"}
BLOCK = {"p", "div", "section", "article", "main", "ul", "ol", "table", "tr", "blockquote", "pre", "figure", "br", "hr"}


class _P(HTMLParser):
    def __init__(self, base: str, keep_chrome: bool):
        super().__init__(convert_charrefs=True)
        self.base, self.keep_chrome = base, keep_chrome
        self.out, self.stack, self.links, self.meta = [], [], [], {}
        self.skip, self.title, self.in_title, self.href, self.list_stack, self.in_pre = 0, "", False, None, [], False

    def _w(self, s):
        if not self.skip:
            self.out.append(s)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in DROP or (tag in CHROME and not self.keep_chrome) or a.get("aria-hidden") == "true":
            self.skip += 1
            self.stack.append(("skip", tag))
            return
        self.stack.append(("tag", tag))
        if tag == "title":
            self.in_title = True
        elif tag == "meta" and a.get("content"):
            key = (a.get("name") or a.get("property") or "").lower()
            if key in ("description", "og:description", "og:title", "author", "og:image"):
                self.meta[key] = a["content"][:500]
        elif re.fullmatch(r"h[1-6]", tag):
            self._w("\n\n" + "#" * int(tag[1]) + " ")
        elif tag in ("strong", "b"):
            self._w("**")
        elif tag in ("em", "i"):
            self._w("*")
        elif tag == "code" and not self.in_pre:
            self._w("`")
        elif tag == "pre":
            self.in_pre = True
            self._w("\n\n```\n")
        elif tag in ("ul", "ol"):
            self.list_stack.append([tag, 0])
        elif tag == "li":
            depth = max(len(self.list_stack) - 1, 0)
            if self.list_stack and self.list_stack[-1][0] == "ol":
                self.list_stack[-1][1] += 1
                self._w("\n" + "  " * depth + f"{self.list_stack[-1][1]}. ")
            else:
                self._w("\n" + "  " * depth + "- ")
        elif tag == "a":
            href = a.get("href") or ""
            if href and not self.skip and not href.lower().startswith(("javascript:", "data:", "vbscript:")):
                self.href = urljoin(self.base, href) if self.base else href
                self._w("[")
        elif tag == "img" and a.get("alt"):
            src = a.get("src") or ""
            if not src.lower().startswith(("javascript:", "data:")):
                self._w(f"![{a['alt']}]({urljoin(self.base, src) if self.base else src})")
        elif tag == "blockquote":
            self._w("\n\n> ")
        elif tag in ("td", "th"):
            self._w(" | ")
        elif tag in BLOCK:
            self._w("\n\n")

    def handle_endtag(self, tag):
        while self.stack:
            kind, t = self.stack.pop()
            if kind == "skip":
                self.skip -= 1
            elif t == "title":
                self.in_title = False
            elif t in ("strong", "b"):
                self._w("**")
            elif t in ("em", "i"):
                self._w("*")
            elif t == "code" and not self.in_pre:
                self._w("`")
            elif t == "pre":
                self.in_pre = False
                self._w("\n```\n\n")
            elif t in ("ul", "ol") and self.list_stack:
                self.list_stack.pop()
                self._w("\n")
            elif t == "a" and self.href:
                self._w(f"]({self.href})")
                self.links.append(self.href)
                self.href = None
            elif re.fullmatch(r"h[1-6]", t) or t in BLOCK:
                self._w("\n\n")
            if t == tag:
                break

    def handle_data(self, data):
        if self.in_title:
            self.title += data
            return
        if self.in_pre:
            self._w(data)
        else:
            self._w(re.sub(r"\s+", " ", data))


def convert(raw: str, base_url: str = "", keep_chrome: bool = False) -> dict:
    if not isinstance(raw, str):
        raise ValueError("html must be a string")
    p = _P(base_url, keep_chrome)
    p.feed(raw)
    p.close()
    md = "".join(p.out)
    md = re.sub(r"[ \t]+\n", "\n", md)
    md = re.sub(r"\n{3,}", "\n\n", md).strip()
    md = re.sub(r"\[\s*\]\([^)]*\)", "", md)
    text = re.sub(r"[*`#>\[\]]|\([^)]*\)", "", md)
    words = len(text.split())
    return {"title": html.unescape(p.title.strip())[:300], "description": p.meta.get("description") or
            p.meta.get("og:description", ""), "markdown": md, "links": list(dict.fromkeys(p.links))[:500],
            "words": words, "reading_minutes": round(words / 230, 1)}


def handle(request: dict) -> dict:
    """{"html": str, "base_url"?: str, "keep_chrome"?: bool}"""
    h = request.get("html")
    if not isinstance(h, str):
        return {"ok": False, "error": "field 'html' (string) is required; Northvale Supply Co does not fetch URLs"}
    if len(h) > 3_000_000:
        return {"ok": False, "error": "html too large (max 3 MB)"}
    return {"ok": True, **convert(h, str(request.get("base_url", ""))[:500], bool(request.get("keep_chrome")))}
