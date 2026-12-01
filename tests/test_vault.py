import json

from hq import vault


def test_vault_seeds_from_repo_and_keeps_server_learning(tmp_path, monkeypatch):
    monkeypatch.setenv("GOLDLOOP_KNOWLEDGE", "x")
    monkeypatch.delenv("GOLDLOOP_KNOWLEDGE")
    seed = tmp_path / "seed"
    (seed / "videos").mkdir(parents=True)
    (seed / "videos" / "a.md").write_text("seed")
    (seed / "lessons.jsonl").write_text(json.dumps({"id": "a", "v": 1}) + "\n" + json.dumps({"id": "b", "v": 1}) + "\n")
    monkeypatch.setattr(vault, "SEED", seed)
    v = vault.ensure(tmp_path / "data")
    assert v == tmp_path / "data" / "vault" and (v / "videos" / "a.md").read_text() == "seed"
    (v / "videos" / "a.md").write_text("server edit")                      # server's own work is never overwritten
    (v / "lessons.jsonl").write_text(json.dumps({"id": "b", "v": 2}) + "\n" + json.dumps({"id": "c", "v": 1}) + "\n")
    vault.ensure(tmp_path / "data")
    rows = {
        json.loads(line)["id"]: json.loads(line)["v"]
        for line in (v / "lessons.jsonl").read_text().splitlines()
    }
    assert rows == {"a": 1, "b": 2, "c": 1} and (v / "videos" / "a.md").read_text() == "server edit"
