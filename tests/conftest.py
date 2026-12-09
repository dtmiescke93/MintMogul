import pytest


@pytest.fixture(autouse=True)
def _skillmesh_off(monkeypatch):
    """Prompts in tests stay exactly as written and nothing is logged into data/ (test_skills_voice turns it on)."""
    monkeypatch.setenv("SKILLMESH", "off")
    monkeypatch.setenv("TOKENSAVER", "off")
