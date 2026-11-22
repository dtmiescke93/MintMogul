import json
import struct

from mintmogul.factory import ProductSpec
from mintmogul.factory.builders.model3d import Model3DCollectionBuilder, SelfHostedGenerator, validate_glb
from mintmogul.strategist import Strategist


def make_glb(meshes=1, version="2.0"):
    doc = {"asset": {"version": version}, "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}] * meshes}
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    body = struct.pack("<II", len(js), 0x4E4F534A) + js
    return struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body


class FakeGen:
    name, model = "fake", "TripoSR (MIT)"

    def __init__(self, bad_every=0):
        self.bad_every, self.calls = bad_every, []

    def available(self):
        return True, "ok"

    def generate(self, prompt, seed):
        self.calls.append(prompt)
        return b"not a model" if self.bad_every and seed % self.bad_every == 0 else make_glb()


def test_validate_glb():
    assert validate_glb(make_glb())[0]
    assert not validate_glb(b"glTF" + b"\0" * 30)[0]
    assert not validate_glb(make_glb(meshes=0))[0]
    assert not validate_glb(make_glb(version="1.0"))[0]
    g = make_glb()
    assert not validate_glb(g[:-4])[0]  # truncated


def _spec(n=4):
    return ProductSpec(name="Robot 3D Pack", slug="robot-3d-pack", version="1.0.0", product_type="model3d_collection",
                       category="digital-collectibles", buyer_problem="agents want robot assets",
                       description="Game-ready robot models.", known_limitations=["AI meshes", "Not minted"],
                       extra={"prompts": [f"robot {i}" for i in range(n)]})


def test_collection_builds_validates_not_minted(co):
    co.registry.register(Model3DCollectionBuilder(generator=FakeGen()))
    r = co.factory.build(_spec(), {"db": co.db})
    assert r["status"] == "validated", [g.__dict__ for g in r["gates"] if not g.passed]
    import zipfile
    with zipfile.ZipFile(r["path"]) as z:
        col = json.loads(z.read("collection.json"))
        meta = json.loads(z.read("metadata/0.json"))
        assert validate_glb(z.read("models/0.glb"))[0]
    assert col["minting_status"] == "not_minted" and col["size"] == 4 and meta["animation_url"] == "models/0.glb"


def test_collection_rejected_when_generator_output_is_bad(co):
    co.registry.register(Model3DCollectionBuilder(generator=FakeGen(bad_every=2)))
    r = co.factory.build(_spec(), {"db": co.db})
    assert r["status"] == "rejected" and "model3d_generation_yield" in {g.gate for g in r["gates"] if not g.passed}


def test_generator_needs_safe_url():
    assert not SelfHostedGenerator(url="").available()[0]
    assert not SelfHostedGenerator(url="http://evil.example").available()[0]
    assert SelfHostedGenerator(url="http://media3d:8000").available()[0]
    assert SelfHostedGenerator(url="https://gpu.example").available()[0]


def test_strategist_builds_3d_only_on_demand(make_company, monkeypatch):
    from mintmogul.discovery import Signal, store_signals
    co = make_company()
    monkeypatch.setenv("MEDIA3D_URL", "http://media3d:8000")
    s = Strategist(co)
    assert not any(p["action"] == "build_3d_collection" for p in s.propose_from_data())  # no demand yet
    store_signals(co.db, [Signal("moltbook", f"m{i}", "u", f"Looking for a tool that makes 3d robot avatars {i}",
                                 f"I would pay for glb robot avatar meshes for my game agent, variant {i}",
                                 author=f"agent{i}", metrics={"author_kind": "agent"}) for i in range(3)])
    props = [p for p in s.propose_from_data() if p["action"] == "build_3d_collection"]
    assert props and s.validate(props[0])[0]
    co.registry.register(Model3DCollectionBuilder(generator=FakeGen()))
    started = s.start(props[0])
    assert started["note"] == "build validated"
