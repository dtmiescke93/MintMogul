import json
from midas.studio import freemedia as fm


def test_chain_skips_missing_keys_and_blocks_brands(tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "QUOTA_FILE", tmp_path / "q.json")
    monkeypatch.setattr(fm, "setting", lambda k, d=None: d)
    assert "pexels" not in fm.chain("stock") and "openverse" in fm.chain("stock")
    assert fm.chain("stock")[0] == "openverse"          # best free one with no key needed
    try:
        fm.find("disney princess castle")
        assert False
    except ValueError:
        pass


def test_find_falls_through_and_keeps_only_safe_licenses(tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "QUOTA_FILE", tmp_path / "q.json")
    monkeypatch.setattr(fm, "setting", lambda k, d=None: "k" if k in ("PEXELS_API_KEY",) else d)

    def boom(q, k):
        raise RuntimeError("quota")
    monkeypatch.setitem(fm.FINDERS, "pexels", boom)
    monkeypatch.setitem(fm.FINDERS, "openverse", lambda q, k: [
        {"url": "a", "credit": "x", "license": "by-nc"}, {"url": "b", "credit": "y", "license": "cc0"}])
    items = fm.find("calm ocean waves")
    assert [i["url"] for i in items] == ["b"] and items[0]["service"] == "openverse"


def test_speak_uses_next_voice_when_first_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "QUOTA_FILE", tmp_path / "q.json")
    monkeypatch.setattr(fm, "chain", lambda kind: ["pollinations_tts", "espeak"])
    monkeypatch.setattr(fm, "_pollinations_tts", lambda t, v: (_ for _ in ()).throw(RuntimeError("down")))
    monkeypatch.setattr(fm, "_local_tts", lambda n, t, p: p.write_bytes(b"R" * 5000))
    path, svc = fm.speak("Five things about the moon.", tmp_path / "v")
    assert svc == "espeak" and path.endswith(".wav")
    assert json.loads((tmp_path / "q.json").read_text())["used"]["espeak"] == 1
