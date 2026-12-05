"""Skill library (marketingskills, Remotion, Apple design) + the humanizer gate on public text."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.append(str(ROOT))


def test_every_job_skill_exists():
    from hq import playbooks
    missing = {j: [n for n in names if not playbooks.by_name(n)] for j, names in playbooks.JOBS.items()}
    missing = {j: m for j, m in missing.items() if m and not all(n.startswith(("remotion", "apple")) for n in m)}
    assert not missing


def test_for_job_mixes_core_skills():
    from hq import playbooks
    txt = playbooks.for_job("listing", "kids coloring book")
    assert "copywriting" in txt and len(txt) <= 2400
    assert playbooks.inventory()["marketingskills"]


def test_voice_gate(monkeypatch):
    from midas import voice  # noqa: F401

    class H:
        @staticmethod
        def ai_score(t):
            return (40, ["tells"]) if "delve" in t else (5, [])

        @staticmethod
        def humanize(t, purpose, keep):
            return t.replace("delve into", "look at"), 40, 10

    monkeypatch.setattr(voice, "_humanizer", lambda: H)
    monkeypatch.setattr(voice, "_CACHE", {})
    t = "Let us delve into this coloring book made for kids who love dinosaurs."
    assert voice.public(t, "listing") == t.replace("delve into", "look at")
    human = "Fifty dinosaur pages, thick paper, and a few blank ones for their own drawings."
    assert voice.public(human, "listing") == human                    # already human: unchanged
    assert voice.public(t, "ad", limit=10) == t                        # too long for the channel: original kept
    d = voice.listing({"title": "Dino Book", "description": t, "tags": ["dino"]})
    assert d["title"] == "Dino Book" and "look at" in d["description"]
    monkeypatch.setenv("HUMANIZE", "off")
    monkeypatch.setattr(voice, "_CACHE", {})


def test_remotion_render_command(tmp_path):
    from hq import remotion
    calls = []
    props = remotion.scenes([tmp_path / "a.png"], "Dino Book", ["Meet the dinos"])
    assert props["scenes"][0]["image"].startswith("file://") and props["scenes"][0]["caption"] == "Meet the dinos"
    assert remotion.render(props, tmp_path / "o.mp4", tmp_path / "proj", runner=lambda c, **k: calls.append(c)) is None
    assert calls and calls[0][:5] == ["npx", "remotion", "render", "src/index.ts", "Promo"]
    assert (tmp_path / "proj" / "src" / "Promo.tsx").read_text().count("useCurrentFrame") >= 2


def test_hallmark_design_check(tmp_path):
    from hq import playbooks
    from midas import design_check
    from midas.db import DB
    assert playbooks.by_name("hallmark") and "hallmark" in playbooks.JOBS["design"]
    db = DB(str(tmp_path / "m.db"))
    seen = []

    def ask(p):
        seen.append(p)
        return {"score": 42, "issues": [{"gate": "hero", "problem": "generic", "fix": "pick a macrostructure",
                                         "severity": "high"}]}
    r = design_check.run(db, ask=ask, force=True)
    assert r["audited"] and all(x["score"] == 42 for x in r["audited"])
    assert seen[0].startswith("hallmark audit")
    assert design_check.latest(db)
    assert any(t["kind"] == "design_fix" for t in db.get_setting("_human_tasks"))
    assert design_check.run(db, ask=ask) == {"skipped": "ran this week"}
