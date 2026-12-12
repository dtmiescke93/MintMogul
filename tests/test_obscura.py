"""hq.obscura: the agents' web scanner wraps the Obscura binary with house rules."""
import json
import stat
import subprocess

import pytest

from hq import obscura


@pytest.fixture
def fake_bin(tmp_path, monkeypatch):
    exe = tmp_path / "obscura"
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("OBSCURA_BIN", str(exe))
    monkeypatch.setattr(obscura, "_polite", lambda url: None)
    obscura._cache.clear()
    obscura._day.update(date="", pages=0)
    return str(exe)


class Run:
    def __init__(self, stdout="", code=0):
        self.stdout, self.code, self.argv = stdout, code, []

    def __call__(self, argv, **kw):
        self.argv.append(argv)
        return subprocess.CompletedProcess(argv, self.code, self.stdout, "")


def test_missing_binary_returns_empty(monkeypatch, tmp_path):
    monkeypatch.setenv("OBSCURA_BIN", str(tmp_path / "nope"))
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(obscura, "ROOT", tmp_path)
    assert not obscura.available()
    assert obscura.fetch("https://example.com", run=Run("x")) == ""


def test_fetch_obeys_robots_and_never_uses_stealth(fake_bin):
    run = Run("# Hello\nworld")
    assert obscura.fetch("https://example.com/a", run=run) == "# Hello\nworld"
    argv = run.argv[0]
    assert argv[0] == fake_bin and "--obey-robots" in argv[:4]
    assert "--stealth" not in argv and "--allow-private-network" not in argv
    assert argv[argv.index("--dump") + 1] == "markdown"


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://localhost:8000", "http://10.0.0.5/", "file:///etc/passwd",
                                 "http://printer.local/", "ftp://example.com"])
def test_private_and_non_web_addresses_are_refused(fake_bin, url):
    run = Run("secret")
    assert obscura.fetch(url, run=run) == "" and run.argv == []


def test_a_page_is_cached_and_the_daily_budget_holds(fake_bin, monkeypatch):
    run = Run("page")
    obscura.fetch("https://example.com/c", run=run)
    obscura.fetch("https://example.com/c", run=run)
    assert len(run.argv) == 1
    monkeypatch.setenv("OBSCURA_DAILY_PAGES", "1")
    assert obscura.fetch("https://example.com/other", run=run) == ""


def test_a_failed_fetch_is_empty(fake_bin):
    assert obscura.fetch("https://example.com/f", run=Run("err", code=2)) == ""


def test_links_are_absolute_and_unique(fake_bin):
    run = Run("https://example.com/a\tA\n/b\nhttps://example.com/a\nmailto:x@example.com")
    assert obscura.links("https://example.com/", run=run) == ["https://example.com/a", "https://example.com/b"]


def test_scan_reads_many_pages_from_scrape_json(fake_bin):
    out = {"total_urls": 3, "results": [
        {"url": "https://a.example.com", "title": "A", "eval": "alpha text"},
        {"url": "https://b.example.com", "error": "timeout"},
        {"url": "https://c.example.com", "eval": "gamma"}]}
    run = Run(json.dumps(out))
    got = obscura.scan(["https://a.example.com", "https://b.example.com", "https://c.example.com",
                        "http://127.0.0.1/"], run=run)
    assert got == {"https://a.example.com": "alpha text", "https://c.example.com": "gamma"}
    argv = run.argv[0]
    assert argv[argv.index("scrape") + 1:].count("http://127.0.0.1/") == 0 and "--obey-robots" in argv


def test_browser_read_uses_obscura_first(fake_bin, monkeypatch):
    from hq import browser
    monkeypatch.setattr(obscura, "fetch", lambda url, **kw: "obscura page " * 40)
    monkeypatch.setattr(browser, "chrome_dom", lambda url: pytest.fail("chrome should not run"))
    monkeypatch.setattr(browser.robots, "allowed", lambda url: True)
    assert browser.read("https://example.com/r").startswith("obscura page")
