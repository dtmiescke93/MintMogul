import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pytest
from hq import events


def test_publish_event_accepts_canonical_event_and_persists_payload(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(
        events.outbox,
        "publish",
        lambda event_type, source, payload, event_key: calls.append(
            (event_type, source, payload, event_key)
        ) or 17,
    )
    event_id = events.publish_event(
        "commerce.payment.verified",
        "mintmogul",
        {"order_id": "ord-42", "amount": 12.5, "currency": "USD"},
        "mintmogul:payment:ord-42",
    )
    assert event_id == 17
    assert calls == [(
        "commerce.payment.verified",
        "mintmogul",
        {"order_id": "ord-42", "amount": 12.5, "currency": "USD"},
        "mintmogul:payment:ord-42",
    )]


def test_publish_event_rejects_unknown_event_type():
    with pytest.raises(ValueError, match="unsupported Goldloop event type"):
        events.publish_event("commerce.magic.happened", "test", {}, "test:1")


def test_publish_event_requires_object_payload():
    with pytest.raises(TypeError, match="payload must be a dictionary"):
        events.publish_event("commerce.order.created", "test", [], "test:2")
