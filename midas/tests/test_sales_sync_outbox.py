import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hq import bus
from midas.db import DB
from midas import sales_sync


def test_real_midas_sale_is_persisted_to_goldloop_outbox(monkeypatch):
    published = []
    monkeypatch.setattr(
        bus,
        "announce_sale",
        lambda business, amount, what, event_key=None: published.append(
            (business, amount, what, event_key)
        ),
    )
    db = DB(":memory:", quiet=True)
    try:
        result = sales_sync.record_sale(
            db, title="Test product", amount=19.99, channel="shopify", sale_id="order-123"
        )
        assert result == {"ok": True, "product_id": None, "duplicate": False}
        assert published == [
            ("MIDAS", 19.99, "Test product", "midas:sale:shopify:order-123")
        ]
        duplicate = sales_sync.record_sale(
            db, title="Test product", amount=19.99, channel="shopify", sale_id="order-123"
        )
        assert duplicate["duplicate"] is True
        assert len(published) == 1
    finally:
        db.close()
