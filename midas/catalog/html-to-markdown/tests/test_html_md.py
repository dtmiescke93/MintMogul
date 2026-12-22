from html_to_markdown import convert, handle

PAGE = """<html><head><title>Agent Tools &amp; Prices</title><meta name="description" content="Tools for agents">
<script>alert('x')</script><style>p{}</style></head><body><nav><a href="/home">Home</a></nav>
<main><h1>Pay per call</h1><p>Agents <b>pay</b> per <em>call</em> with <code>x402</code>.
See <a href="/docs">the docs</a> or <a href="javascript:alert(1)">this</a>.</p>
<ul><li>Fast</li><li>Cheap<ol><li>one</li><li>two</li></ol></li></ul>
<pre>def f():
    return 1</pre><img src="/a.png" alt="chart"></main><footer>(c) 2026</footer></body></html>"""


def test_convert():
    r = convert(PAGE, "https://site.example/")
    md = r["markdown"]
    assert r["title"] == "Agent Tools & Prices" and r["description"] == "Tools for agents"
    assert md.startswith("# Pay per call") and "**pay**" in md and "*call*" in md and "`x402`" in md
    assert "[the docs](https://site.example/docs)" in md and "javascript" not in md
    assert "- Fast" in md and "1. one" in md and "2. two" in md
    assert "```\ndef f():\n    return 1\n```" in md and "![chart](https://site.example/a.png)" in md
    assert "alert" not in md and "Home" not in md and "2026" not in md  # scripts, nav, footer dropped
    assert r["links"] == ["https://site.example/docs"]


def test_api():
    assert handle({"url": "https://x"})["ok"] is False
    assert "Home" in handle({"html": PAGE, "keep_chrome": True})["markdown"]
