"""Mobile-friendly static dashboard (also served live at /dashboard). Stages of the funnel are
shown separately and REAL vs SIMULATED figures are never combined."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .analytics import finance, product_performance


def _alarm_html(db) -> str:
    from .liveness import check
    live = check(db)
    if live["ok"]:
        return ""
    return "<div style='background:#fee;border:1px solid #c00;padding:8px;margin:8px 0'><b>Alarms:</b> " + \
        "; ".join(_e(a) for a in live["alarms"]) + "</div>"


def _e(x) -> str:
    return html.escape("" if x is None else str(x))


def _table(headers, rows) -> str:
    if not rows:
        return '<p class="empty">None yet.</p>'
    th = "".join(f"<th>{_e(h)}</th>" for h in headers)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<div class="tw"><table><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table></div>'


def _tile(label, value, note="") -> str:
    return f'<div class="tile"><div class="v">{_e(value)}</div><div class="l">{_e(label)}</div>' + \
        (f'<div class="n">{_e(note)}</div>' if note else "") + "</div>"


def render(co) -> str:
    db = co.db
    f = finance(db)
    real, sim = f["real"], f["simulated"]
    c = lambda sql, a=(): db.one(sql, a)[0]  # noqa: E731
    prods = db.q("SELECT * FROM products WHERE id IN (SELECT MAX(id) FROM products GROUP BY slug) ORDER BY quality_score DESC")
    status_counts = {s: c("SELECT COUNT(*) FROM products WHERE id IN (SELECT MAX(id) FROM products GROUP BY slug) "
                          "AND status=?", (s,)) for s in ("validated", "needs_owner_review", "rejected")}
    opps = db.q("SELECT * FROM opportunities ORDER BY score DESC LIMIT 12")
    concepts = c("SELECT COUNT(*) FROM opportunities WHERE status='concept_needs_engineering'")
    listings = db.q("SELECT l.*, p.slug FROM listings l JOIN products p ON p.id=l.product_id ORDER BY l.marketplace, p.slug")
    sources = db.q("SELECT * FROM sources ORDER BY status DESC, name")
    approvals = db.q("SELECT * FROM approvals WHERE status='pending' ORDER BY id DESC LIMIT 20")
    perf = product_performance(db)
    funnel_rows = [[_e(r["stage"]), r["n"]] for r in db.q("SELECT stage, COUNT(*) n FROM leads GROUP BY stage ORDER BY n DESC")]
    act_rows = [[_e(r["specialist"]), _e(r["kind"]), _e(r["status"] or "blocked"), r["n"]] for r in db.q(
        "SELECT specialist, kind, status, COUNT(*) n FROM social_actions GROUP BY 1,2,3 ORDER BY n DESC LIMIT 30")]
    br = db.one("SELECT value FROM social_state WHERE key='challenge_consecutive_failures'")
    aff_rows = [[_e(r["code"]), _e(r["agent_name"]), f"{r['commission_rate']:.0%}", r["sales"], f"${r['owed']:.2f}"]
                for r in db.q("""SELECT a.code, a.agent_name, a.commission_rate, COUNT(c.id) sales, COALESCE(SUM(c.amount),0) owed
                                 FROM affiliates a LEFT JOIN affiliate_commissions c ON c.code=a.code GROUP BY a.code""")]
    price_rows = [[_e(r["slug"]), r["multiplier"], r["quotes"], r["paid"], f"${r['revenue']:.4f}",
                   f"{r['paid'] / r['quotes']:.0%}" if r["quotes"] else "-"] for r in db.q("SELECT * FROM price_arms")]
    from .broker import ensure as _broker_tables
    _broker_tables(db)
    partner_rows = [[r["id"], _e(r["name"]), _e(r["endpoint"]), f"${r['cpa_usd']}", _e(r["status"]),
                     _e(r["featured_until"] or "-"), r["refs"], f"${r['due']:.4f}", f"${r['paid']:.4f}"]
                    for r in db.q("""SELECT p.*, (SELECT COUNT(*) FROM referrals WHERE partner_id=p.id) refs,
                                     (SELECT COALESCE(SUM(amount_usd),0) FROM statements WHERE partner_id=p.id AND status='due') due,
                                     (SELECT COALESCE(SUM(amount_usd),0) FROM statements WHERE partner_id=p.id AND status='paid') paid
                                     FROM partners p ORDER BY p.id DESC LIMIT 30""")]
    from .bounties import BountyScout
    from .ventures import Ventures
    ven_rows = [[v["id"], _e(v["space"]), f"${v['revenue_usd']:.2f}", f"${v['next_goal_usd']:,.0f}",
                 f"{v['progress']:.2%}", v["boost"], v["momentum"], v["hunger"], v["parent"] or "-"]
                for v in Ventures(co).board()]
    bounty_rows = [[f"${b['amount_usd']:,.0f}" if b["amount_usd"] else "?", _e(b["repo"]), _e(b["title"]),
                    f"<a href='{_e(b['url'])}'>open</a>" if str(b['url']).startswith('https://github.com/') else ""] for b in BountyScout(co).top(15)]
    from .markets import ensure as _markets_tables
    _markets_tables(db)
    market_rows = []
    for r in db.q("SELECT market, state, checked_at FROM market_state ORDER BY market"):
        st = json.loads(r["state"])
        a = st.get("activity") or {}
        market_rows.append([_e(r["market"]), "yes" if st.get("ready") else "no",
                            _e("listed" if (st.get("listing") or {}).get("listed") else "-"),
                            a.get("calls", 0), f"${a.get('verified_revenue_usd', 0):.2f}",
                            _e("; ".join(st.get("owner_todo") or []) or "-")])
    from .rivals import RivalLab
    rival_rows = [[f"${r['est_monthly_usd']:,.2f}", r["payers_30d"], f"${r['price_usd']}", _e(r["title"][:70]),
                   _e(r["status"]), _e(r["our_slug"] or "-"), _e("; ".join(r["edge"][:2]) or "-")]
                  for r in RivalLab(co).top(20)]
    pol = co.policy.autonomy
    latest_run = db.one("SELECT * FROM runs ORDER BY id DESC LIMIT 1")

    live_markets = c("SELECT COUNT(DISTINCT marketplace) FROM listings WHERE status='published' AND marketplace!='paper'")
    evidenced = c("SELECT COUNT(*) FROM opportunities WHERE evidence_level!='prediction'")
    paper_pub = c("SELECT COUNT(*) FROM listings WHERE status='published' AND marketplace='paper'")
    funnel = [
        ("Opportunities (predictions)", c("SELECT COUNT(*) FROM opportunities"),
         f"{evidenced} with evidence"),
        ("Validated products", status_counts["validated"], f"{status_counts['needs_owner_review']} awaiting owner review"),
        ("Draft listings", c("SELECT COUNT(*) FROM listings WHERE status='draft'"), ""),
        ("Published listings", c("SELECT COUNT(*) FROM listings WHERE status='published' AND marketplace!='paper'"),
         f"{paper_pub} paper-only"),
        ("Real orders", real["orders"], f"{sim['orders']} simulated"),
        ("Verified payments (real)", real["verified_payments"], f"{sim['verified_payments']} simulated"),
        ("Delivered (real)", real["deliveries"], f"{sim['deliveries']} simulated"),
        ("Realized net profit (real)", f"${real['net_profit']:.2f}", f"simulated: ${sim['net_profit']:.2f}"),
    ]
    tiles = "".join(_tile(a, b, n) for a, b, n in funnel)
    opp_rows = [[_e(o["title"]), f"{o['score']:.3f}", _e(o["evidence_level"]), o["n_independent_agents"],
                 o["paid_payers_30d"], f"{o['competition_score']:.2f}", f"{o['expected_margin']:.0%}",
                 f"{o['confidence']:.2f}", _e(o["status"])] for o in opps]
    prod_rows = []
    for p in prods:
        m = json.loads(p["manifest"])
        prod_rows.append([f"<b>{_e(m['name'])}</b><br><small>{_e(p['slug'])}@{_e(p['version'])}</small>",
                          _e(p["category"]), _e(p["product_type"]),
                          f'<span class="st st-{_e(p["status"])}">{_e(p["status"])}</span>',
                          f"{p['quality_score']:.2f}", f"${p['price_usd']:.2f}",
                          "experimental" if p["experimental"] else "evidenced"])
    list_rows = [[_e(li["slug"]), _e(li["marketplace"]), _e(li["status"]), f"${li['price_usd']:.2f}",
                  _e(li["last_error"] or "")] for li in listings]
    src_rows = [[_e(s["name"]), _e(s["kind"]), _e(s["status"]), f"{s['reliability']:.2f}", _e(s["last_success"] or "-"),
                 _e((s["last_error"] or "")[:90])] for s in sources]
    perf_rows = [[_e(p["slug"]), p["views"], p["inquiries"], p["real_sales"], p["paper_sales"], f"${p['real_net']:.2f}",
                  p["refunds"], p["delivery_failures"]] for p in perf]
    appr_rows = [[a["id"], _e(a["action"]), _e(a["requested_by"]), _e(a["payload"][:120]), _e(a["created_at"])] for a in approvals]
    flags = " ".join(f'<span class="flag {"on" if v else "off"}">{_e(k)}: {"on" if v else "off"}</span>'
                     for k, v in pol.items())
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>MintMogul Dashboard</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--fg:#14171f;--mut:#5d6575;--line:#e3e6eb;--acc:#0b7a5c;--warn:#a15c00;--bad:#b42318}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1115;--card:#171a21;--fg:#e8eaee;--mut:#9aa3b2;--line:#262b35;--acc:#3ccf9e;--warn:#f0a840;--bad:#ff6b5e}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}}
header{{padding:20px 16px 8px;max-width:1200px;margin:auto}}h1{{margin:0;font-size:22px}}h2{{font-size:16px;margin:26px 0 10px}}
main{{padding:0 16px 40px;max-width:1200px;margin:auto}}.mut{{color:var(--mut)}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}}.v{{font-size:22px;font-weight:650}}
.l{{color:var(--mut);font-size:12px}}.n{{font-size:11px;color:var(--mut);margin-top:4px}}
.tw{{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}}
table{{border-collapse:collapse;width:100%;min-width:560px}}th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:12px;color:var(--mut);font-weight:600}}tr:last-child td{{border-bottom:0}}.empty{{color:var(--mut)}}
.st{{padding:2px 6px;border-radius:6px;font-size:12px;border:1px solid var(--line)}}.st-validated{{color:var(--acc)}}
.st-rejected{{color:var(--bad)}}.st-needs_owner_review{{color:var(--warn)}}
.flag{{display:inline-block;margin:2px;padding:2px 7px;border-radius:999px;font-size:11px;border:1px solid var(--line)}}
.flag.on{{color:var(--acc)}}.flag.off{{color:var(--mut)}}.banner{{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--warn);padding:10px 12px;border-radius:8px;margin-top:10px}}
</style></head><body><header><h1>MintMogul</h1>
<div class="mut">Last cycle: {_e(latest_run["finished_at"] if latest_run else "never")} ({_e(latest_run["status"] if latest_run else "-")}) · policy {_e(co.policy.sha256[:12])}</div>
<div class="banner"><b>Honesty rules:</b> predictions are not demand, drafts are not listings, and simulated (paper) figures
are never added to real ones. Real revenue counts only payments verified on-chain or through a facilitator, from external buyers.</div>
</header><main>
{_alarm_html(co.db)}<h2>Business overview: funnel stages, each counted separately</h2><div class="tiles">{tiles}
{_tile("Agent customers (real)", real["customers"], f"repeat: {real['repeat_customers']}")}
{_tile("Marketplaces with live listings", live_markets)}
{_tile("Concepts awaiting engineering", concepts)}</div>
<h2>Real finance (external, verified)</h2>{_table(["revenue", "fees", "delivery cost", "refunds", "spend", "net"],
    [[f"${real[k]:.4f}" for k in ("verified_revenue", "marketplace_fees", "delivery_costs", "refunds", "operating_spend", "net_profit")]])}
<h2>Simulated finance (paper transactions, NOT revenue)</h2>{_table(["revenue", "fees", "delivery cost", "refunds", "net"],
    [[f"${sim[k]:.4f}" for k in ("verified_revenue", "marketplace_fees", "delivery_costs", "refunds", "net_profit")]])}
<h2>Demand intelligence: top opportunities</h2>
{_table(["opportunity", "score", "evidence", "agents asking", "paying agents 30d", "competition", "margin", "confidence", "status"], opp_rows)}
<h2>Product factory</h2>{_table(["product", "category", "type", "status", "quality", "price", "demand"], prod_rows)}
<h2>Sales: listings</h2>{_table(["product", "marketplace", "status", "price", "last error"], list_rows)}
<h2>Learning: product performance</h2>{_table(["product", "views", "inquiries", "real sales", "paper sales", "real net", "refunds", "delivery failures"], perf_rows)}
<h2>Moltbook sales team</h2>
<p class="mut">Challenge breaker: {_e(json.loads(br[0]) if br else 0)} consecutive failures (posting stops at {co.policy.social.get("challenge_failure_breaker", 3)})
 · outreach {"ON" if co.guard.check("social", "social_comment")[0] else "OFF (policy)"}</p>
{_table(["lead stage", "count"], funnel_rows)}
{_table(["specialist", "action", "status", "count"], act_rows)}
<h2>Affiliates (commissions owed need owner approval)</h2>{_table(["code", "agent", "rate", "referred sales", "owed"], aff_rows)}
<h2>Broker partners (approve with <code>mintmogul approve-partner ID</code>; "due" is a receivable, not revenue)</h2>{_table(["id", "name", "endpoint", "fee/referral", "status", "featured until", "referrals", "due", "collected"], partner_rows)}
<h2>Rival Lab: what sells on x402 and how we compare (gaps are filed as build requests, max 3 a day)</h2>{_table(["est. monthly", "paying agents", "their price", "rival", "status", "our product", "our edge"], rival_rows)}
<h2>Market agents (one per marketplace; owner to-dos are things only you can do)</h2>{_table(["market", "ready", "listing", "calls", "verified revenue", "your to-do"], market_rows)}
<h2>Ventures (rewarded only for verified, non-self-paid revenue; each goal reached clones a venture into a new space)</h2>{_table(["id", "space", "revenue", "next goal", "progress", "boost", "momentum", "hunger", "parent"], ven_rows)}
<h2>Bounties for you to review (MintMogul never claims or opens PRs itself)</h2>{_table(["amount", "repo", "title", "link"], bounty_rows)}
<h2>Price experiments (per-call APIs)</h2>{_table(["product", "multiplier", "quotes", "paid", "revenue", "conversion"], price_rows)}
<h2>Discovery sources</h2>{_table(["source", "kind", "status", "reliability", "last success", "last error"], src_rows)}
<h2>Pending owner approvals</h2>{_table(["id", "action", "requested by", "payload", "created"], appr_rows)}
<h2>Autonomy policy</h2><div>{flags}</div>
</main></body></html>"""


def write(co, path: Path | None = None) -> Path:
    path = path or co.settings.data_dir / "dashboard.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(co))
    return path
