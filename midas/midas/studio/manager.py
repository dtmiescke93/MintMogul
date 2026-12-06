"""Connects the studio (book factory, video ads, Open Higgsfield, Lulu) to the engine and dashboard."""
import json
import shutil
import time
from pathlib import Path

from .. import config
from . import factory, fulfillment, higgsfield, video

AI_THEMES_HINT = ("dinosaur", "unicorn", "dragon", "mermaid", "farm", "ocean", "jungle", "puppy", "kitten", "bug", "insect",
                  "zoo", "dog", "horse", "robot", "princess", "monster truck", "construction", "safari", "bird")


def _theme_from(name, niche):
    n = name.lower()
    for t in AI_THEMES_HINT:
        if t in n:
            return t + "s" if not t.endswith("s") else t
    for t in factory.artgen.THEMES:
        if t in n:
            return t
    return "first words"


def _remember_hashes(db, d):
    """Perceptual hashes of every AI/imported page in the book -> no page is ever sold twice across the catalog."""
    try:
        from . import forge
        new = [format(forge.dhash(p), "x") for p in sorted(Path(d).rglob("*.jpg")) if "_c" not in p.stem]
        if new:
            db.set_setting("_forge_hashes", ((db.get_setting("_forge_hashes") or []) + new)[-4000:])
    except Exception as e:
        db.log("warn", "forge", f"hash registry skipped: {e}")


def build_from_pictures(db, sources, theme="my pictures", title=None, age=6, captions=None, product_id=None):
    """Your own pictures (made free in the Gemini app, ZSky, Adobe Express...) -> a finished, audited book."""
    from . import forge
    tmp = factory.OUT / f"_import_{int(time.time())}"
    pages, rep = forge.import_pictures(sources, age, tmp, captions, db=db,
                                       catalog=[int(h, 16) for h in (db.get_setting("_forge_hashes") or [])],
                                       log=lambda m: db.log("info", "forge", m))
    if not pages:
        return {"ok": False, "report": rep, "error": "no picture passed the checks"}
    row = build(db, "story_coloring", theme, title, 30, product_id, age=age, prebuilt_art=pages)
    db.log("win", "forge", f"imported {len(pages)}/{len(rep)} pictures into '{row.get('title') if isinstance(row, dict) else title}'")
    return {"ok": True, "build": row, "report": rep, "used": len(pages)}


def build_row(db, build_id):
    r = db.one("SELECT * FROM builds WHERE build_id=?", (build_id,))
    if r:
        r["listing"] = json.loads(r["listing"] or "{}")
        r["videos"] = json.loads(r["videos"] or "[]")
    return r


def build(db, kind, theme="first words", title=None, pages=30, product_id=None, author=None, allow_ai=True, wallet=None, seed=None, age=None,
          prebuilt_art=None):
    s = config.all_settings(db)
    author = author or s.get("pen_name") or "Wigglebee Books"
    ai_imgs = []
    needs_ai = kind in ("toddler_coloring", "kids_coloring") and theme.lower() not in factory.artgen.THEMES   # story books never need AI
    if needs_ai and allow_ai and s.get("ai_art") and higgsfield.available():
        n_ai = min(12, pages // 2)
        price = higgsfield.cost("image") * n_ai
        if wallet is None or wallet >= price:
            tmp = factory.OUT / f"_ai_{int(time.time())}"
            tmp.mkdir(parents=True, exist_ok=True)
            for i in range(n_ai):
                try:
                    ai_imgs.append(higgsfield.line_art(f"{theme[:-1] if theme.endswith('s') else theme} #{i + 1}", tmp / f"ai_{i}.jpg"))
                except Exception as e:
                    db.log("warn", "studio", f"Open Higgsfield line art failed: {e}")
                    break
            if ai_imgs:
                db.book(product_id or 0, "fee", -higgsfield.cost("image") * len(ai_imgs), config.get(db, "mode") != "live",
                        note=f"Open Higgsfield line art x{len(ai_imgs)}")
    eng = config.get(db, "art_engine") if kind == "story_coloring" else "procedural"
    reg_key = f"_page_fps:{kind}:{theme.lower().strip()}"
    avoid = [int(h, 16) for h in (db.get_setting(reg_key) or [])][-400:]   # pages already in our other books
    from . import aiart
    aiart.FORGE_CTX.update(db=db, catalog=[int(h, 16) for h in (db.get_setting("_forge_hashes") or [])][-2000:])
    res = factory.build_book(kind, theme, title, None, author, pages, age=age, seed=seed, ai_images=[str(p) for p in ai_imgs] or None,
                             avoid_fps=avoid, prebuilt_art=prebuilt_art,
                             art_engine=eng or "procedural",
                             ai_ratio=float(config.get(db, "ai_pages_ratio") or 1.0),
                             log=lambda m: db.log("info", "studio", m))
    aiart.FORGE_CTX.clear()
    _remember_hashes(db, res["dir"])
    token = fulfillment.new_token()
    fps_new = (res.get("listing") or {}).get("fingerprints") or []
    if fps_new:
        db.set_setting(reg_key, ((db.get_setting(reg_key) or []) + fps_new)[-600:])
    try:                       # rewrite keywords/tags from real buyer searches
        from .. import demand, seo
        lp = Path(res["dir"]) / "listing.json"
        lst_ = json.loads(lp.read_text())
        phrases = demand.keywords_for(db, f"{res['title']} {theme}")
        if phrases:
            seo.optimize(lst_, phrases)
            lp.write_text(json.dumps(lst_, indent=2))
            res["listing"] = lst_
    except Exception as e:
        db.log("warn", "studio", f"listing SEO skipped: {e}")
    db.insert("builds", build_id=res["build_id"], product_id=product_id, token=token, kind=kind, title=res["title"],
              pages=res["pages"], dir=res["dir"], status="ready", listing=json.dumps(res["listing"]), videos="[]")
    if config.get(db, "mode") == "live":
        from .. import notify
        from .. import n8n
        n8n.emit("book_ready", {"title": res["title"], "pages": res["pages"], "build_id": res["build_id"]})
        notify.send("Book ready: " + res["title"][:60], f"{res['pages']} pages, covers and listings are done. Open MIDAS -> Studio.",
                    3, ("books",))
    db.log("win", "studio", f"built '{res['title']}' ({res['pages']} pages, {kind}) - interior + KDP/Lulu covers + listings"
           + (f" with {len(ai_imgs)} Open Higgsfield pages" if ai_imgs else ""))
    if config.get(db, "multiplier_enabled") is not False:
        try:
            from . import multiply
            n = multiply.derive(db, res["dir"], product_id)
            if n:
                db.log("win", "multiplier", f"'{res['title']}' -> {n} extra products (printables, classroom pack, merch, bundle) + Pinterest pins")
        except Exception as e:
            db.log("warn", "multiplier", f"multiplier skipped: {e}")
    return build_row(db, res["build_id"])


def make_video(db, build_id, hooks=None, ratios=("9:16",), product_id=None, wallet=None):
    b = build_row(db, build_id)
    if not b:
        raise ValueError("unknown build")
    s = config.all_settings(db)
    clip = None
    from . import gpu_kaggle                         # free first: real cover, AI scene, camera push (Kaggle free GPU)
    free = gpu_kaggle.ready(db, f"cover:{build_id}", ext=".mp4")
    if free:
        clip = free
    elif gpu_kaggle.configured() and (Path(b["dir"]) / "cover_front.png").exists():
        try:
            gpu_kaggle.queue(db, "product_clip", "a cozy kids' craft table with crayons and paper, warm playful morning light",
                             product_image=Path(b["dir"]) / "cover_front.png", key=f"cover:{build_id}",
                             aspect=ratios[0] if ratios else "9:16")
        except Exception as e:
            db.log("warn", "studio", f"free GPU clip not queued: {e}")
    if not clip and s.get("ai_video_clips") and higgsfield.available() and (wallet is None or wallet >= higgsfield.cost("video")):
        try:
            clip = higgsfield.animate(Path(b["dir"]) / "cover_front.png",
                                      "the coloring book gently opens, crayons roll in, warm playful light, camera slowly pushes in",
                                      Path(b["dir"]) / "ai_clip.mp4")
            db.book(product_id or b["product_id"] or 0, "fee", -higgsfield.cost("video"), config.get(db, "mode") != "live",
                    note="Open Higgsfield video clip")
        except Exception as e:
            db.log("warn", "studio", f"Open Higgsfield clip failed (continuing without it): {e}")
    prod = db.one("SELECT avenue FROM products WHERE id=?", (product_id or b["product_id"] or 0,))
    where = "TODAY" if prod and prod["avenue"] == "digital_products" else "ON AMAZON"
    out = video.make_ads(b["dir"], hooks, ratios, seed=int(time.time()) % 1000, ai_clip=str(clip) if clip else None, cta_where=where)
    vids = b["videos"] + out
    db.x("UPDATE builds SET videos=? WHERE build_id=?", (json.dumps(vids), build_id))
    ready = [v for v in out if v["status"] == "ready"]
    pid = product_id or b["product_id"]
    if pid:
        for v in ready:   # register as ad creatives so the bandit can test them
            db.insert("creatives", product_id=pid, platform="tiktok" if v["ratio"] == "9:16" else "meta", angle="video",
                      headline=v["hook"][:60], body=f"{b['title']} - {v['seconds']}s video ad", cta="Shop Now",
                      image_prompt="", image_url=f"/files/{build_id}/cover_front.png", video=f"/files/{build_id}/{v['file']}",
                      status="live")
    db.log("win" if ready else "warn", "studio", f"video ads for '{b['title']}': {len(ready)} ready"
           + ("" if ready or video.ffmpeg_path() else " (install ffmpeg to render MP4s)"))
    return out


def fulfill(db, build_id, order_ref, address, email, shipping="MAIL"):
    b = build_row(db, build_id)
    if not b:
        raise ValueError("unknown build")
    if db.one("SELECT id FROM fulfillments WHERE order_ref=?", (order_ref,)):
        return {"ok": False, "error": "order already sent to the printer"}
    if not fulfillment.configured():
        return {"ok": False, "error": "connect Lulu (LULU_CLIENT_KEY/SECRET) and PUBLIC_BASE_URL in Settings first"}
    job = fulfillment.create_print_job({**b, "listing": b["listing"]}, order_ref, address, email, shipping)
    db.insert("fulfillments", order_ref=order_ref, build_id=build_id, job_id=str(job.get("id")), status=str(job.get("status", {}).get("name", "CREATED")),
              note=json.dumps({"sandbox": fulfillment.base().find("sandbox") > 0}))
    db.log("win", "fulfillment", f"order {order_ref}: '{b['title']}' sent to Lulu for printing (job {job.get('id')})")
    return {"ok": True, "job": job}


def route_shopify_orders(db):
    """Paid Shopify orders containing a book we built -> Lulu print jobs (never twice)."""
    from .. import connectors
    shop = connectors.get("shopify")
    if not (shop and shop.configured() and fulfillment.configured()):
        return 0
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7 * 86400))
    q = """query($q:String){ orders(first:50, query:$q){ nodes{ id name email displayFinancialStatus
           shippingAddress{ name address1 address2 city provinceCode countryCodeV2 zip phone }
           lineItems(first:10){ nodes{ title quantity } } } } }"""
    data = shop._gql(q, {"q": f"created_at:>{since} financial_status:paid fulfillment_status:unfulfilled"})
    sent = 0
    builds = {r["title"].lower(): r["build_id"] for r in db.q("SELECT title, build_id FROM builds")}
    for o in data.get("data", {}).get("orders", {}).get("nodes", []):
        for li in o["lineItems"]["nodes"]:
            bid = builds.get(li["title"].lower())
            if not bid or db.one("SELECT id FROM fulfillments WHERE order_ref=?", (o["name"],)):
                continue
            a = o.get("shippingAddress") or {}
            addr = {"name": a.get("name"), "street1": a.get("address1"), "street2": a.get("address2"), "city": a.get("city"),
                    "state_code": a.get("provinceCode"), "country_code": a.get("countryCodeV2"), "postcode": a.get("zip"),
                    "phone_number": a.get("phone") or "0000000000"}
            try:
                fulfill(db, bid, o["name"], addr, o.get("email") or config.secret("FROM_EMAIL") or "")
                sent += 1
            except Exception as e:
                db.log("error", "fulfillment", f"order {o['name']} could not be sent to Lulu: {e}")
    return sent


def files(db, build_id):
    b = build_row(db, build_id)
    if not b:
        return []
    d = Path(b["dir"])
    return sorted(f.name for f in d.iterdir() if f.is_file() and f.suffix in (".pdf", ".png", ".mp4", ".json") and f.name != "art_ops.json")


def delete(db, build_id):
    b = build_row(db, build_id)
    if b:
        shutil.rmtree(b["dir"], ignore_errors=True)
        db.x("DELETE FROM builds WHERE build_id=?", (build_id,))
